#!/usr/bin/env python3
"""Image search: colour histogram vs DINOv2-small vs CLIP ViT-B/32 (no training, zero-shot).

There is one photo per colourway, so queries are made from the catalogue photos the way a
customer's photo differs from the shop's: each photo is changed in 6 ways (seeded, repeatable)

  crop      a tight crop of 65-80% of the frame
  rotate    tilted 10-20 degrees, brightness changed
  flip      mirrored, with a colour cast
  scene     the shoe pasted, smaller, on a coloured background (a photo taken at home)
  blur      blurred and saved as a low-quality JPEG (an old phone / a screenshot)
  far       the shoe small in the middle of a large frame

Two tasks
  same      the photo's colourway is in the index: find exactly that colourway
            -> Top-1, Recall@5, MRR (colourway level)
  sibling   the photo's own colourway is removed from the index (only models with >= 2 colourways):
            can it still find the same model in another colour?  -> Top-1 model accuracy
Also: encode+search latency per query, model size, extra RAM.

    python tests/search_eval/eval_image.py
"""
import argparse
import io
import random
import statistics
import time

from common import HERE, ROOT, load_catalogue, write_jsonl

from clutch.image_search import ENCODERS, ImageEncoder, flatten

AUGS = ['crop', 'rotate', 'flip', 'scene', 'blur', 'far']


def augment(img, kind, rnd):
    from PIL import Image, ImageEnhance, ImageFilter, ImageOps
    w, h = img.size
    if kind == 'crop':
        f = rnd.uniform(0.65, 0.8)
        cw, ch = int(w * f), int(h * f)
        x, y = rnd.randint(0, w - cw), rnd.randint(0, h - ch)
        return img.crop((x, y, x + cw, y + ch)).resize((w, h))
    if kind == 'rotate':
        out = img.rotate(rnd.choice([-1, 1]) * rnd.uniform(10, 20), fillcolor=(255, 255, 255), resample=Image.BICUBIC)
        return ImageEnhance.Brightness(out).enhance(rnd.uniform(0.7, 1.3))
    if kind == 'flip':
        out = ImageOps.mirror(img)
        tint = Image.new('RGB', img.size, tuple(rnd.randint(120, 255) for _ in range(3)))
        return Image.blend(out, tint, 0.15)
    if kind == 'scene':
        bg = Image.new('RGB', (w, h), tuple(rnd.randint(60, 200) for _ in range(3)))
        small = img.resize((int(w * 0.75), int(h * 0.75)))
        mask = small.convert('L').point(lambda v: 0 if v > 235 else 255)       # drop the white studio background
        bg.paste(small, (rnd.randint(0, w // 4), rnd.randint(0, h // 4)), mask)
        return bg
    if kind == 'blur':
        buf = io.BytesIO()
        img.filter(ImageFilter.GaussianBlur(2)).save(buf, 'JPEG', quality=25)
        return Image.open(io.BytesIO(buf.getvalue())).convert('RGB')
    if kind == 'far':
        bg = Image.new('RGB', (w * 2, h * 2), (245, 245, 245))
        bg.paste(img, (w // 2 + rnd.randint(-w // 4, w // 4), h // 2 + rnd.randint(-h // 4, h // 4)))
        return bg
    raise ValueError(kind)


def rss_mb():
    try:
        import psutil
        return psutil.Process().memory_info().rss / 1e6
    except ImportError:
        return float('nan')


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--encoders', nargs='*', default=[e for e in ENCODERS if e != 'dinov2-small-ft'])
    ap.add_argument('--hard', action='store_true', help='queries = real other-angle photos (tools/crawl_gallery.py)')
    ap.add_argument('--angle', type=int, default=0, help='with --hard: only this angle (3 = test split of finetune_dino)')
    args = ap.parse_args()
    from PIL import Image
    _app, products = load_catalogue()
    photos = []                                    # (product id, colour index, PIL image)
    for p in products:
        for i, im in enumerate(p.images):
            photos.append((p.product_id, i, flatten(Image.open(ROOT / 'static' / im['image_url'].lstrip('/')))))
    n_colours = {}
    for pid, i, _ in photos:
        n_colours[pid] = n_colours.get(pid, 0) + 1
    rnd = random.Random(11)
    if args.hard:                                  # real photos of other angles from the product pages
        src = {}
        for p in products:
            for i, im in enumerate(p.images):
                src[im['image_url'].rsplit('/', 1)[-1][:-4]] = (p.product_id, i)
        queries = []
        for f in sorted((HERE / 'data' / 'photos').glob('*_*.jpg')):
            sid, angle = f.stem.split('_')
            if sid in src and (not args.angle or int(angle) == args.angle):
                pid, i = src[sid]
                queries.append((pid, i, f'angle{angle}', flatten(Image.open(f))))
        kinds = sorted({q[2] for q in queries})
    else:
        queries = [(pid, i, aug, augment(img, aug, rnd)) for pid, i, img in photos for aug in AUGS]
        kinds = AUGS
    print(f'{len(products)} products, {len(photos)} catalogue photos, {len(queries)} query photos')

    results = []
    for name in args.encoders:
        enc = ImageEncoder(name)
        before = rss_mb()
        t = time.perf_counter()
        index = enc.encode([img for _p, _i, img in photos])          # first call also loads the model
        build_s = time.perf_counter() - t
        ram = rss_mb() - before
        same, sib, times, per_aug = [], [], [], {a: [] for a in kinds}
        for pid, i, aug, img in queries:
            t = time.perf_counter()
            q = enc.encode([img])[0]
            scores = [sum(a * b for a, b in zip(q, v)) for v in index]
            times.append((time.perf_counter() - t) * 1000)
            order = sorted(range(len(photos)), key=lambda k: -scores[k])
            ranked = [(photos[k][0], photos[k][1]) for k in order]
            rank = ranked.index((pid, i)) + 1
            same.append(rank)
            per_aug[aug].append(rank == 1)
            if n_colours[pid] >= 2:                                    # sibling task: own photo removed
                others = [x for x in ranked if x != (pid, i)]
                sib.append(others[0][0] == pid)
        params = ENCODERS[name]['params']
        res = {'encoder': name, 'params_M': params, 'dim': enc.dim,
               'top1': round(statistics.mean(r == 1 for r in same), 3),
               'recall5': round(statistics.mean(r <= 5 for r in same), 3),
               'mrr': round(statistics.mean(1 / r for r in same), 3),
               'sibling_top1_model': round(statistics.mean(sib), 3) if sib else None,
               'p50_ms': round(sorted(times)[len(times) // 2], 1),
               'p95_ms': round(sorted(times)[int(len(times) * 0.95) - 1], 1),
               'index_build_s': round(build_s, 1), 'extra_ram_MB': round(ram),
               **{f'top1_{a}': round(statistics.mean(v), 3) for a, v in per_aug.items()}}
        results.append(res)
        print(f"{name:<14} top1 {res['top1']:.3f}  R@5 {res['recall5']:.3f}  MRR {res['mrr']:.3f}  "
              f"sibling {res['sibling_top1_model']}  p50 {res['p50_ms']} ms  RAM +{res['extra_ram_MB']} MB  | "
              + '  '.join(f"{a} {res['top1_' + a]:.2f}" for a in kinds), flush=True)
    write_jsonl(HERE / 'data' / ('results_image_hard.jsonl' if args.hard else 'results_image.jsonl'), results)


if __name__ == '__main__':
    main()
