"""Voice search (UC-05.2): the Speech Service, speech -> editable transcript.

Recognition and search are two separate steps (Chapter 5, 5.3.2): this module only turns the
recording into text. The customer reads and edits the transcript, confirms, and only then the
text goes through the normal text search (labels -> matching).

Model: OpenAI Whisper, run on the shop's own server (CPU, or the GPU of a Mac with Apple silicon).
  whisper-base            74 M parameters  ~300 MB   fast, weaker on Vietnamese
  whisper-small          244 M parameters  ~1 GB     good balance (default)
  whisper-large-v3-turbo 809 M parameters  ~3 GB     best, slowest
The language is fixed to Vietnamese; Whisper still writes English names it hears ("lebron 19").

Input: 16-bit PCM WAV (the browser records it directly, so no ffmpeg is needed), mono or stereo,
any sample rate (resampled to 16 kHz), 0.3 to 10 seconds (NAI-03), at most 2 MB.
"""
import io
import os
import threading
import time
import wave

MODELS = {'whisper-base': 'openai/whisper-base', 'whisper-small': 'openai/whisper-small',
          'whisper-large-v3-turbo': 'openai/whisper-large-v3-turbo'}
DEFAULT_ASR = os.environ.get('CLUTCH_ASR_MODEL', 'whisper-small')
MAX_BYTES, MIN_SECONDS, MAX_SECONDS, RATE = 2_000_000, 0.3, 10.0, 16_000
SILENCE_RMS = 0.006          # quieter than this on average: nothing was said


class SpeechError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code, self.message = code, message


def read_wav(data):
    """WAV bytes -> float32 mono samples at 16 kHz (numpy array). INVALID_INPUT on anything else."""
    import numpy as np
    if not data or len(data) > MAX_BYTES:
        raise SpeechError('INVALID_INPUT', 'The recording is empty or larger than 2 MB.')
    try:
        with wave.open(io.BytesIO(data)) as w:
            channels, width, rate, frames = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
            raw = w.readframes(frames)
    except (wave.Error, EOFError):
        raise SpeechError('INVALID_INPUT', 'The recording is not a WAV file.')
    if width != 2 or rate < 8000:
        raise SpeechError('INVALID_INPUT', 'The recording must be 16-bit PCM.')
    x = np.frombuffer(raw, dtype='<i2').astype('float32') / 32768.0
    if channels > 1:
        x = x.reshape(-1, channels).mean(axis=1)
    seconds = len(x) / rate
    if seconds < MIN_SECONDS or seconds > MAX_SECONDS:
        raise SpeechError('INVALID_INPUT', f'The recording must last {MIN_SECONDS}-{MAX_SECONDS:.0f} seconds.')
    if rate != RATE:                                   # linear resampling is enough for speech recognition
        n = int(len(x) * RATE / rate)
        x = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype('float32')
    return x


class SpeechRecognizer:
    def __init__(self, name=None):
        self.name = name or DEFAULT_ASR
        if self.name not in MODELS:
            raise ValueError(f'unknown speech model {self.name}')
        self._model = self._proc = None
        self._lock = threading.Lock()
        self.vocabulary, self._prompt_ids = '', None

    def set_vocabulary(self, products):
        """Prompt with the shop's words (types, brands, model names, "size"): Whisper then writes
        "size 44 Adidas" instead of "Sire 44 ADI DATSAN". No training; rebuilt when the catalogue changes."""
        names = list(dict.fromkeys([p.brand.title() for p in products] + [p.name for p in products if p.KIND == 'SHOE']))
        self.vocabulary = 'giày bóng rổ, sneakers, size, tất, vớ, balo, băng tay, màu, triệu. ' + ', '.join(names)
        self._prompt_ids = None

    def _ensure(self):
        if self._model is not None:
            return
        with self._lock:
            if self._model is None:
                import torch
                from transformers import WhisperForConditionalGeneration, WhisperProcessor
                self._torch = torch
                self._device = 'mps' if torch.backends.mps.is_available() else 'cpu'
                self._proc = WhisperProcessor.from_pretrained(MODELS[self.name])
                self._model = WhisperForConditionalGeneration.from_pretrained(MODELS[self.name]).eval().to(self._device)

    def transcribe(self, samples):
        """float32 16 kHz samples -> (text, ms). Empty text when the recording is silent."""
        import numpy as np
        t = time.perf_counter()
        if float(np.sqrt(np.mean(samples ** 2))) < SILENCE_RMS:
            return '', (time.perf_counter() - t) * 1000
        self._ensure()
        feats = self._proc(samples, sampling_rate=RATE, return_tensors='pt').input_features.to(self._device)
        kw = {}
        if self.vocabulary:
            if self._prompt_ids is None:
                self._prompt_ids = self._proc.get_prompt_ids(self.vocabulary[:600], return_tensors='pt').to(self._device)
            kw['prompt_ids'] = self._prompt_ids
        with self._torch.no_grad():
            ids = self._model.generate(feats, language='vi', task='transcribe', max_new_tokens=64, **kw)
        text = self._proc.batch_decode(ids, skip_special_tokens=True)[0].strip()
        if self.vocabulary and text.startswith(self.vocabulary[:40]):     # some versions echo the prompt
            text = text[len(self.vocabulary):].strip()
        return text.strip(' .'), (time.perf_counter() - t) * 1000


_recognizers = {}


def get_recognizer(name=None):
    name = name or DEFAULT_ASR
    if name not in _recognizers:
        _recognizers[name] = SpeechRecognizer(name)
    return _recognizers[name]
