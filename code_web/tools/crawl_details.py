#!/usr/bin/env python3
"""Collect the product page of every catalogue product from giaybongro.vn (for the comparison page).

Matching: each catalogue image /img/gbr/<source_id>.jpg came from the listing record with that
source_id, and that record holds the product page URL. One page per product is read (its first
colourway), so the text belongs to exactly that product.

Politeness: the same 30-second Crawl-delay as crawl_giaybongro.py; pages are cached in
data/cache/detail, so a re-run only fetches what is missing.

Output
  data/giaybongro_details.json   per source_id: product name, site product code and the review
                                 sections (heading + paragraph) of the page

Usage
  python tools/crawl_details.py                 # products of the current database
  python tools/crawl_details.py --db other.sqlite3
"""
import argparse
import html
import json
import re
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import crawl_giaybongro as base   # noqa: E402  (fetch with Crawl-delay, headers)

ROOT = base.ROOT
CACHE = ROOT / 'data' / 'cache' / 'detail'
RAW = ROOT / 'data' / 'giaybongro.json'
OUT = ROOT / 'data' / 'giaybongro_details.json'
STOP = ('HÌNH ẢNH THỰC TẾ', 'Sản phẩm liên quan', 'SẢN PHẨM LIÊN QUAN', 'Bình luận', 'Đánh giá')


def lines_of(page):
    h = re.sub(r'(?is)<(script|style)[^>]*>.*?</\1>', ' ', page)
    t = html.unescape(re.sub(r'(?s)<[^>]+>', '\n', h))
    return [re.sub(r'\s+', ' ', l).strip() for l in t.splitlines() if l.strip()]


def parse(page):
    L = lines_of(page)
    code = next((m.group(1) for l in L for m in [re.search(r'Mã sản phẩm\s*:\s*([A-Za-z0-9\-]+)', l)] if m), None)
    # review: after the size-guide link, pairs of a short heading and a long paragraph
    starts = [k for k, l in enumerate(L) if l.startswith('Hướng dẫn cách đo')]   # the last one opens the review
    start = starts[-1] if starts else None
    sections = []
    if start is not None:
        k = start + 1
        while k < len(L) - 1:
            head, body = L[k], L[k + 1]
            if head.startswith('Copyright'):
                break
            if any(head.startswith(s) for s in STOP):
                k += 2
                continue
            if len(head) <= 90 and len(body) >= 80:
                sections.append({'heading': head, 'text': body})
                k += 2
            elif len(head) >= 80 and sections:
                sections[-1]['text'] += ' ' + head
                k += 1
            else:
                k += 1
            if len(sections) >= 25:
                break
    return {'site_code': code, 'sections': sections}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--db', default=str(ROOT / 'clutch.sqlite3'))
    args = ap.parse_args()
    records = {r['source_id']: r for r in json.loads(RAW.read_text(encoding='utf-8'))}
    c = sqlite3.connect(args.db)
    rows = c.execute("""SELECT p.product_id, p.name, pi.image_url FROM product p
                        JOIN product_image pi ON pi.product_id = p.product_id
                        WHERE pi.image_url LIKE '/img/gbr/%'
                          AND pi.display_order = (SELECT MIN(display_order) FROM product_image x
                                                  WHERE x.product_id = p.product_id AND x.image_url LIKE '/img/gbr/%')
                        ORDER BY p.product_id""").fetchall()
    CACHE.mkdir(parents=True, exist_ok=True)
    out = json.loads(OUT.read_text(encoding='utf-8')) if OUT.exists() else {}
    for n, (pid, name, url) in enumerate(rows, 1):
        sid = int(re.search(r'/(\d+)\.jpg$', url).group(1))
        rec = records.get(sid)
        if not rec:
            print(f'[{n}/{len(rows)}] {name}: no listing record for {sid}, skipped', flush=True)
            continue
        f = CACHE / f'{sid}.html'
        if not f.exists():
            print(f'[{n}/{len(rows)}] GET {name} ({sid})', flush=True)
            try:
                f.write_bytes(base.fetch(rec['url']))
            except Exception as e:                      # keep going; a re-run retries what is missing
                print(f'   failed: {e}', flush=True)
                continue
        d = parse(f.read_text(encoding='utf-8', errors='replace'))
        out[str(sid)] = {'product': name, 'url': rec['url'], **d}
        OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding='utf-8')
        print(f'   {name}: code {d["site_code"]}, {len(d["sections"])} sections', flush=True)
    print('done', len(out), 'products ->', OUT.relative_to(ROOT))


if __name__ == '__main__':
    main()
