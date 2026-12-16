"""Image search (UC-05.3): Image Search Service, image encoders and the Index Builder's encoder.

The server receives the customer's photo, checks it, and encodes it with the SAME encoder and
model_version that built image_embedding (Chapter 5, 5.3.3). Three encoders can be compared:

  color-hist-v2    64-bin colour histogram (4x4x4 RGB) of the centre of the photo. No AI, ~0 MB.
                   Finds "something red", not "this model".
  dinov2-small     facebook/dinov2-small, self-supervised vision transformer (22 M parameters,
                   ~90 MB). Strong at visual similarity: shape, texture, details.
  clip-vit-b32     openai/clip-vit-base-patch32, image tower (88 M parameters, ~350 MB). Trained on
                   image-text pairs: similar images AND text such as "red high-top shoe".

All three run on CPU; on a Mac with Apple silicon torch can use the GPU ('mps'). Each loads once
and stays in memory; the whole AI part of the shop (text model + tagger + image model) needs
about 2-3 GB of RAM.
"""
import io
import math
import os
import threading
import time
from pathlib import Path

MAX_BYTES = 5 * 1024 * 1024          # file size limit (Table 5.7: byte and pixel limits)
MAX_PIXELS = 20_000_000             # NAI-03: at most 20 megapixels
MIN_SIDE = 32
ALLOWED = {'JPEG', 'PNG', 'WEBP'}

ENCODERS = {
    'color-hist-v2': {'dim': 64, 'params': 0, 'hf': None},
    'dinov2-small': {'dim': 384, 'params': 22, 'hf': 'facebook/dinov2-small'},
    'clip-vit-b32': {'dim': 512, 'params': 88, 'hf': 'openai/clip-vit-base-patch32'},
    # DINOv2-small frozen + projection head trained on the shop's photos (tests/search_eval/finetune_dino.py)
    'dinov2-small-ft': {'dim': 384, 'params': 22, 'hf': 'facebook/dinov2-small',
                        'head': 'tests/search_eval/data/models/dino-head-photo.pt'},
    # shape + colour: [sqrt(w) * dino_ft, sqrt(1 - w) * histogram]; its dot product with another such
    # vector is exactly w * cos(shape) + (1 - w) * cos(colour). w = 0.5 from the angle-2 calibration
    # (tests/search_eval/eval_image_fusion.py). Best on real other-angle photos.
    'dino-ft+hist': {'dim': 384 + 64, 'params': 22, 'hf': 'facebook/dinov2-small', 'fusion': ('dinov2-small-ft', 0.5)},
}
DEFAULT_ENCODER = os.environ.get('CLUTCH_IMAGE_MODEL', 'dino-ft+hist')
# below this cosine the best match is reported as LOW_RELEVANCE ("only similar products")
LOW_RELEVANCE = {'color-hist-v2': 0.80, 'dinov2-small': 0.45, 'clip-vit-b32': 0.75, 'dinov2-small-ft': 0.45,
                 'dino-ft+hist': 0.60}


class ImageError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code, self.message = code, message


def load_image(data):
    """INVALID_INPUT checks done before any model is called: size, real format, pixels, decodable."""
    from PIL import Image
    if not data:
        raise ImageError('INVALID_INPUT', 'No image was sent.')
    if len(data) > MAX_BYTES:
        raise ImageError('INVALID_INPUT', 'The image is larger than 5 MB.')
    try:
        probe = Image.open(io.BytesIO(data))
        fmt, (w, h) = probe.format, probe.size
        if fmt not in ALLOWED:
            raise ImageError('INVALID_INPUT', 'Only JPEG, PNG or WebP images are accepted.')
        if w * h > MAX_PIXELS or min(w, h) < MIN_SIDE:
            raise ImageError('INVALID_INPUT', 'The image is too large or too small.')
        probe.verify()                                 # truncated / corrupt files fail here
        img = Image.open(io.BytesIO(data))
        img.load()
    except ImageError:
        raise
    except Exception:
        raise ImageError('INVALID_INPUT', 'The file is not a readable image.')
    return flatten(img)


def flatten(img):
    """RGB on a white background (PNG transparency), the way catalogue photos look."""
    from PIL import Image
    if img.mode in ('RGBA', 'LA', 'P'):
        img = img.convert('RGBA')
        bg = Image.new('RGB', img.size, (255, 255, 255))
        bg.paste(img, mask=img.split()[-1])
        return bg
    return img.convert('RGB')


def build_head(dim=384, hidden=512):
    """Residual projection head trained by finetune_dino.py: normalise(x + W2 gelu(W1 x))."""
    import torch.nn as nn

    class Head(nn.Module):
        def __init__(self):
            super().__init__()
            self.fc1, self.fc2, self.act = nn.Linear(dim, hidden), nn.Linear(hidden, dim), nn.GELU()

        def forward(self, x):
            return nn.functional.normalize(x + self.fc2(self.act(self.fc1(x))), dim=-1)
    return Head()


def _l2(v):
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


class ImageEncoder:
    """One encoder, loaded lazily and shared by the Index Builder and the Image Search Service."""

    def __init__(self, name):
        if name not in ENCODERS:
            raise ValueError(f'unknown image encoder {name}')
        self.name, self.version = name, name           # model_version stored in image_embedding
        self.dim = ENCODERS[name]['dim']
        self._model = self._proc = self._torch = None
        self._lock = threading.Lock()

    def _ensure(self):
        if self.name == 'color-hist-v2' or self._model is not None:
            return
        with self._lock:
            if self._model is not None:
                return
            import torch
            from transformers import AutoImageProcessor, AutoModel, CLIPModel, CLIPProcessor
            hf = ENCODERS[self.name]['hf']
            self._torch = torch
            self._device = 'mps' if torch.backends.mps.is_available() else 'cpu'
            if self.name.startswith('clip'):
                self._proc, self._model = CLIPProcessor.from_pretrained(hf), CLIPModel.from_pretrained(hf)
            else:
                self._proc, self._model = AutoImageProcessor.from_pretrained(hf), AutoModel.from_pretrained(hf)
            self._model.eval().to(self._device)
            self._head = None
            if ENCODERS[self.name].get('head'):
                self._head = build_head().eval()
                path = Path(__file__).resolve().parent.parent / ENCODERS[self.name]['head']
                self._head.load_state_dict(torch.load(path, map_location='cpu'))

    def encode(self, images):
        """PIL images -> list of L2-normalised vectors."""
        if ENCODERS[self.name].get('fusion'):
            shape_name, w = ENCODERS[self.name]['fusion']
            shape, colour = get_encoder(shape_name).encode(images), get_encoder('color-hist-v2').encode(images)
            a, b = math.sqrt(w), math.sqrt(1 - w)
            return [[a * x for x in s] + [b * y for y in c] for s, c in zip(shape, colour)]
        if self.name == 'color-hist-v2':
            return [self._histogram(im) for im in images]
        self._ensure()
        torch = self._torch
        with torch.no_grad():
            batch = self._proc(images=images, return_tensors='pt')
            pixels = batch['pixel_values'].to(self._device)
            if self.name.startswith('clip'):
                feats = self._model.get_image_features(pixel_values=pixels)
            else:
                feats = self._model(pixel_values=pixels).pooler_output      # CLS token after the final norm
            feats = torch.nn.functional.normalize(feats.float(), dim=-1).cpu()
            if self._head is not None:
                feats = self._head(feats)
        return feats.cpu().tolist()

    @staticmethod
    def _histogram(img):
        w, h = img.size
        crop = img.crop((int(w * 0.1), int(h * 0.1), int(w * 0.9), int(h * 0.9))).resize((64, 64))
        hist = [0.0] * 64
        for r, g, b in crop.getdata():
            if r > 235 and g > 235 and b > 235:      # white studio background carries no information
                continue
            hist[(r // 64) * 16 + (g // 64) * 4 + b // 64] += 1
        return _l2([math.sqrt(x) for x in hist])


_encoders = {}


def get_encoder(name=None):
    name = name or DEFAULT_ENCODER
    if name not in _encoders:
        _encoders[name] = ImageEncoder(name)
    return _encoders[name]


def timed_encode(encoder, images):
    t = time.perf_counter()
    v = encoder.encode(images)
    return v, (time.perf_counter() - t) * 1000
