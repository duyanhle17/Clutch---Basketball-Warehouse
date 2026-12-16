#!/usr/bin/env python3
"""Collect sample catalogue data from giaybongro.vn for the coursework prototype.

Politeness: the site's robots.txt asks for `Crawl-delay: 30`, so every request (pages and
images alike) waits 30 seconds after the previous one. HTML pages are cached in data/cache,
so a re-run only fetches what is missing. Only public listing pages and product thumbnails
are read; nothing is posted and no login is used.

Output
  data/giaybongro.json        one record per product listed on the site
  static/img/gbr/<id>.jpg     the product thumbnail

Usage
  python tools/crawl_giaybongro.py              # categories + images
  python tools/crawl_giaybongro.py --no-images  # categories only (about 6 minutes)
"""
import argparse
import html
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

BASE = 'https://giaybongro.vn'
DELAY = 30                      # robots.txt Crawl-delay
ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / 'data' / 'cache'
OUT = ROOT / 'data' / 'giaybongro.json'
IMG_DIR = ROOT / 'static' / 'img' / 'gbr'
HEADERS = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) coursework-crawler',
           'Accept': 'text/html,application/xhtml+xml,image/*,*/*;q=0.8', 'Accept-Language': 'vi,en;q=0.8'}

# category page -> (kind, accessory_type or None)
CATEGORIES = {
    'giay-nike-chinh-hang': ('SHOE', None),
    'giay-adidas-chinh-hang': ('SHOE', None),
    'giay-anta-chinh-hang': ('SHOE', None),
    'giay-peak-chinh-hang': ('SHOE', None),
    'giay-lining-chinh-hang': ('SHOE', None),
    'giay-bong-ro-puma-rigorer-crossover': ('SHOE', None),
    'giay-bong-ro-nu': ('SHOE', None),
    'giay-bong-ro': ('SHOE', None),
    'tat-bong-ro': ('ACCESSORY', 'SOCKS'),
    'balo-cap-tui-bong-ro': ('ACCESSORY', 'BAG'),
    'bang-chan-bang-tay-bong-ro': ('ACCESSORY', 'SLEEVE'),
}

_last = [0.0]


def fetch(url):
    wait = DELAY - (time.time() - _last[0])
    if wait > 0:
        time.sleep(wait)
    req = urllib.request.Request(url, headers=HEADERS)
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.read()
    finally:
        _last[0] = time.time()


def page(slug):
    f = CACHE / (slug + '.html')
    if not f.exists():
        print('GET', slug, flush=True)
        f.write_bytes(fetch(f'{BASE}/{slug}.html'))
    return f.read_text(encoding='utf-8', errors='replace')


def text(s):
    return re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', ' ', s))).strip()


def price(s):
    digits = re.sub(r'\D', '', s or '')
    return int(digits) if digits else None


ITEM = re.compile(r'<a class="product_img_link[^"]*"[^>]*href="(?P<url>[^"]+-(?P<id>\d+)\.html)"\s*>(?P<body>.*?)</a>\s*</li>', re.S)


def parse_listing(h, kind, acc_type, slug):
    for m in ITEM.finditer(h):
        body = m['body']
        name = re.search(r'<h4[^>]*>(.*?)</h4>', body, re.S)
        brand = re.search(r'<div class="gray-light f11[^"]*">(.*?)</div>', body, re.S)
        img = re.search(r'<img src="([^"]+)"', body)
        sale = re.search(r'<span class="price"\s*>(.*?)</span>', body, re.S)
        old = re.search(r'line-through">(.*?)</span>', body, re.S)
        gifts = [text(g) for g in re.findall(r'class="discounts_gift"[^>]*>(.*?)</span>\s*</strong>', body, re.S)]
        if not (name and img and sale):
            continue
        yield {'source_id': int(m['id']), 'url': m['url'], 'category': slug, 'kind': kind,
               'accessory_type': acc_type, 'name': text(name.group(1)),
               'brand_label': text(brand.group(1)) if brand else '', 'thumb': img.group(1),
               'price': price(text(sale.group(1))), 'list_price': price(text(old.group(1))) if old else None,
               'gifts': [g for g in gifts if g]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--no-images', action='store_true')
    args = ap.parse_args()
    CACHE.mkdir(parents=True, exist_ok=True)
    IMG_DIR.mkdir(parents=True, exist_ok=True)
    products = {}
    for slug, (kind, acc) in CATEGORIES.items():
        for p in parse_listing(page(slug), kind, acc, slug):
            products.setdefault(p['source_id'], p)        # first (most specific) category wins
    items = sorted(products.values(), key=lambda p: p['source_id'])
    OUT.write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding='utf-8')
    print(f'{len(items)} products -> {OUT}', flush=True)
    if args.no_images:
        return
    sys.path.insert(0, str(ROOT))
    from clutch.catalog_import import wanted_images      # 30 shoe models + 15 accessories, not the whole site
    need = wanted_images()
    wanted = [p for p in items if p['source_id'] in need]
    for n, p in enumerate(wanted, 1):
        f = IMG_DIR / f"{p['source_id']}.jpg"
        if f.exists():
            continue
        try:
            f.write_bytes(fetch(BASE + p['thumb']))
            print(f'[{n}/{len(wanted)}] image {p["source_id"]}', flush=True)
        except Exception as e:                            # keep going; seed skips products without a photo
            print(f'[{n}/{len(wanted)}] image {p["source_id"]} failed: {e}', file=sys.stderr, flush=True)


if __name__ == '__main__':
    main()
