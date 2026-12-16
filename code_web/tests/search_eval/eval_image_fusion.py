#!/usr/bin/env python3
"""Real other-angle photos: shape (DINOv2) + colour (histogram) fusion, and a multi-view index.

Finding that motivates it: the shop's extra photos are top, back and sole views. DINOv2 matches
shape, which changes with the viewpoint; colour stays the same from every side. So:

  fusion       score = w * cos_dino + (1 - w) * cos_hist. w is chosen on the angle-2 photos
               (calibration, Chapter 5: weights come from data, not set by hand) and the result
               is reported on the angle-3 photos.
  multi-view   the index holds the catalogue photo AND the angle-2 photo of every colourway;
               queries are the angle-3 photos (never in the index).

Metrics: Top-1 / Recall@5 colourway, Top-1 model.

    python tests/search_eval/eval_image_fusion.py
"""
import statistics

from common import HERE, ROOT, load_catalogue, write_jsonl

from clutch.image_search import ImageEncoder, flatten

PHOTOS = HERE / 'data' / 'photos'


def scores(q, index):
    return [sum(a * b for a, b in zip(q, v)) for v in index]


def evaluate(query_vecs, index_vecs, index_cls, gold, w):
    """query_vecs / index_vecs: {encoder: [vectors]}; fused with weight w on dino."""
    top1, r5, model = [], [], []
    for k, g in enumerate(gold):
        s_d = scores(query_vecs['dino'][k], index_vecs['dino'])
        s_h = scores(query_vecs['hist'][k], index_vecs['hist'])
        fused = [w * a + (1 - w) * b for a, b in zip(s_d, s_h)]
        order = sorted(range(len(fused)), key=lambda i: -fused[i])
        ranked = list(dict.fromkeys(index_cls[i] for i in order))         # one entry per colourway
        rank = ranked.index(g) + 1
        top1.append(rank == 1)
        r5.append(rank <= 5)
        model.append(ranked[0][0] == g[0])
    m = lambda xs: round(statistics.mean(xs), 3)
    return {'top1': m(top1), 'recall5': m(r5), 'top1_model': m(model)}


def main():
    from PIL import Image
    _app, products = load_catalogue()
    cat, cat_cls, src = [], [], {}
    for p in products:
        for i, im in enumerate(p.images):
            cat.append(flatten(Image.open(ROOT / 'static' / im['image_url'].lstrip('/'))))
            cat_cls.append((p.product_id, i))
            src[im['image_url'].rsplit('/', 1)[-1][:-4]] = (p.product_id, i)
    extra = {2: [], 3: []}
    for f in sorted(PHOTOS.glob('*_*.jpg')):
        sid, angle = f.stem.split('_')
        if sid in src and int(angle) in extra:
            extra[int(angle)].append((src[sid], flatten(Image.open(f))))
    print(f'{len(cat)} catalogue photos, {len(extra[2])} angle-2 photos, {len(extra[3])} angle-3 photos')

    results = []
    for dino_name in ('dinov2-small', 'dinov2-small-ft'):
        enc = {'dino': ImageEncoder(dino_name), 'hist': ImageEncoder('color-hist-v2')}
        vec = lambda imgs: {k: [v for i in range(0, len(imgs), 32) for v in e.encode(imgs[i:i + 32])] for k, e in enc.items()}
        cat_v, a2_v, a3_v = vec(cat), vec([x for _c, x in extra[2]]), vec([x for _c, x in extra[3]])
        a2_gold, a3_gold = [c for c, _x in extra[2]], [c for c, _x in extra[3]]
        # calibration of w on angle 2 (catalogue-only index), grid 0.0 .. 1.0
        grid = [round(0.1 * k, 1) for k in range(11)]
        calib = {w: evaluate(a2_v, cat_v, cat_cls, a2_gold, w)['top1'] for w in grid}
        best_w = max(grid, key=lambda w: (calib[w], -abs(w - 0.5)))
        note = ' (head trained on angle 2: calibration optimistic)' if dino_name.endswith('-ft') else ''
        print(f'{dino_name}: calibration on angle 2  ' + '  '.join(f'w={w}:{calib[w]:.2f}' for w in grid) + note)
        for label, w in (('histogram only', 0.0), (dino_name + ' only', 1.0), (f'fusion w={best_w}', best_w)):
            r = evaluate(a3_v, cat_v, cat_cls, a3_gold, w)
            results.append({'index': 'catalogue', 'method': label, 'dino': dino_name, **r})
            print(f'  index=catalogue     {label:<28} top1 {r["top1"]:.3f}  R@5 {r["recall5"]:.3f}  model {r["top1_model"]:.3f}')
        mv_v = {k: cat_v[k] + a2_v[k] for k in cat_v}                      # multi-view index
        mv_cls = cat_cls + a2_gold
        for label, w in (('histogram only', 0.0), (dino_name + ' only', 1.0), (f'fusion w={best_w}', best_w)):
            r = evaluate(a3_v, mv_v, mv_cls, a3_gold, w)
            results.append({'index': 'catalogue+angle2', 'method': label, 'dino': dino_name, **r})
            print(f'  index=multi-view    {label:<28} top1 {r["top1"]:.3f}  R@5 {r["recall5"]:.3f}  model {r["top1_model"]:.3f}')
    write_jsonl(HERE / 'data' / 'results_image_fusion.jsonl', results)


if __name__ == '__main__':
    main()
