#!/usr/bin/env python3
"""Photo -> labels with a vision-language model (NVIDIA NIM), versus DINOv2 retrieval.

  VLM route    photo -> VLM -> JSON {type, brand, model, colour} -> the same label matching as text
               search (clutch/service.py search_labels) -> product-colourway cards
  DINOv2 route photo -> vector -> nearest catalogue photo (eval_image.py / finetune_dino.py)

Test photos: the extra-angle photos of the product pages (tools/crawl_gallery.py), angle 3 by
default (the test split of finetune_dino.py --split photo), so both routes are scored on the
same photos. Gold: the colourway the photo belongs to.

Metrics: Top-1 / Recall@5 colourway, Top-1 model, label accuracy (type, brand, model, colour),
latency per photo.

    python tests/search_eval/eval_image_vlm.py --vlm nvidia/nemotron-3-nano-omni-30b-a3b-reasoning
    python tests/search_eval/eval_image_vlm.py --vlm google/paligemma        # question per label, no JSON
"""
import argparse
import base64
import io
import json
import os
import re
import statistics
import time
import urllib.error
import urllib.request

from common import HERE, load_catalogue, product_colours, write_jsonl
from eval_understanding import load_env

from clutch.label_model import ModelNames
from clutch.text_search import ParsedQuery

PHOTOS = HERE / 'data' / 'photos'
PROMPT = ('You see one product photo from a basketball shop. Reply with ONLY one JSON object, no other text:\n'
          '{"type": "SHOE"|"SOCKS"|"BAG"|"SLEEVE", "brand": "NIKE"|"ADIDAS"|"ANTA"|"PEAK"|"LI-NING"|"RIGORER"|null, '
          '"model": the shoe model name if you recognise it (e.g. "LeBron 19", "Harden Vol.6") or null, '
          '"colour": the main colour, one of black, white, red, pink, blue, green, yellow, orange, purple, grey, brown, teal}')


def post(url, payload, key, timeout=120):
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers={
        'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json', 'Accept': 'application/json'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read())


def ask_chat(model, b64, key):
    out = post('https://integrate.api.nvidia.com/v1/chat/completions', {
        'model': model, 'temperature': 0, 'max_tokens': 1500,
        'chat_template_kwargs': {'enable_thinking': False, 'thinking': False},
        'messages': [{'role': 'user', 'content': [{'type': 'text', 'text': PROMPT},
                                                  {'type': 'image_url', 'image_url': {'url': 'data:image/jpeg;base64,' + b64}}]}]}, key)
    text = out['choices'][0]['message'].get('content') or ''
    m = re.search(r'\{.*\}', re.sub(r'<think>.*?</think>', '', text, flags=re.S), re.S)
    return json.loads(m.group(0)) if m else {}


def ask_paligemma(b64, key):
    """PaliGemma answers short questions, not JSON: one question per label."""
    def q(text):
        out = post('https://ai.api.nvidia.com/v1/vlm/google/paligemma', {
            'messages': [{'role': 'user', 'content': f'{text} <img src="data:image/jpeg;base64,{b64}" />'}],
            'max_tokens': 20, 'temperature': 0.01, 'top_p': 0.7, 'stream': False}, key)
        return out['choices'][0]['message']['content'].strip().lower()
    kind = q('answer en Is this a shoe, socks, a bag or a sleeve?')
    return {'type': 'SHOE' if 'shoe' in kind else 'SOCKS' if 'sock' in kind else 'BAG' if 'bag' in kind else 'SLEEVE' if 'sleeve' in kind else None,
            'brand': q('answer en What brand is this?').upper() or None,
            'colour': (q('answer en What is the main colour?').split() or [None])[0], 'model': None}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--vlm', default='nvidia/nemotron-3-nano-omni-30b-a3b-reasoning')
    ap.add_argument('--angle', type=int, default=3)
    ap.add_argument('--n', type=int, default=0, help='first N photos only (0 = all)')
    args = ap.parse_args()
    load_env()
    key = os.environ['NVIDIA_API_KEY']
    from PIL import Image
    app, products = load_catalogue()
    names = ModelNames(products)
    by_src, by_id = {}, {p.product_id: p for p in products}
    for p in products:
        colours = list(dict.fromkeys(s.color for s in p.skus))
        for i, im in enumerate(p.images):
            by_src[im['image_url'].rsplit('/', 1)[-1][:-4]] = (p.product_id, colours[i] if i < len(colours) else colours[0])
    photos = [f for f in sorted(PHOTOS.glob(f'*_{args.angle}.jpg')) if f.stem.split('_')[0] in by_src]
    if args.n:
        photos = photos[:args.n]
    rows, times = [], []
    for k, f in enumerate(photos, 1):
        pid, colour = by_src[f.stem.split('_')[0]]
        buf = io.BytesIO()
        Image.open(f).convert('RGB').save(buf, 'JPEG', quality=90)
        b64 = base64.b64encode(buf.getvalue()).decode()
        t = time.perf_counter()
        try:
            raw = ask_paligemma(b64, key) if 'paligemma' in args.vlm else ask_chat(args.vlm, b64, key)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, KeyError) as e:
            print('  failed:', str(e)[:100], flush=True)
            raw = {}
        times.append((time.perf_counter() - t) * 1000)
        q = ParsedQuery('')
        t_ = str(raw.get('type') or '').upper()
        q.kind, q.acc_type = ('SHOE', None) if t_ == 'SHOE' else ('ACCESSORY', t_) if t_ else (None, None)
        q.brand = str(raw['brand']).upper() if raw.get('brand') else None
        q.colours = [str(raw['colour']).lower()] if raw.get('colour') else []
        if raw.get('model'):
            q.model_asked, q.model = True, str(raw['model'])
            q.model_ids = {p.product_id for p in products if p.name in set(names.resolve(str(raw['model'])))}
        q.free_text = ''
        r = app.search.search_labels(q, mode='image')
        ranked = [(c['id'], c['color']) for c in r['cards']]
        p = by_id[pid]
        rows.append({'photo': f.name, 'raw': raw, 'rank': ranked.index((pid, colour)) + 1 if (pid, colour) in ranked else None,
                     'top1_model': bool(ranked) and ranked[0][0] == pid,
                     'type_ok': q.kind == p.KIND, 'brand_ok': q.brand == p.brand,
                     'model_ok': pid in q.model_ids, 'colour_ok': bool(set(q.colours) & product_colours(p))})
        if k % 10 == 0:
            print(f'  {k}/{len(photos)}', flush=True)
    m = lambda xs: round(statistics.mean(xs), 3)
    res = {'vlm': args.vlm, 'n': len(rows),
           'top1': m([r['rank'] == 1 for r in rows]), 'recall5': m([bool(r['rank']) and r['rank'] <= 5 for r in rows]),
           'top1_model': m([r['top1_model'] for r in rows]),
           **{k: m([r[k] for r in rows]) for k in ('type_ok', 'brand_ok', 'model_ok', 'colour_ok')},
           'p50_ms': round(sorted(times)[len(times) // 2])}
    print(res)
    write_jsonl(HERE / 'data' / f"results_image_vlm_{args.vlm.split('/')[-1]}.jsonl", [res] + rows)


if __name__ == '__main__':
    main()
