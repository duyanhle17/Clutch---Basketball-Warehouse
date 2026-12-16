#!/usr/bin/env python3
"""Downloads extra photos (other angles) of the catalogue's shoe colourways, for a harder image test.

The shop shows each colourway with 4-5 gallery photos (side, back, sole...). Photo 1 is the main
photo already in the catalogue; photos 2 and 3 are taken here. They are NOT added to the catalogue
or the image index: they are test (and training) queries only, kept in tests/search_eval/data/photos.

Same politeness as crawl_giaybongro.py: robots.txt Crawl-delay 30 s between all requests, cached pages.

    python tools/crawl_gallery.py            # about 200 requests, ~1 h 45 min
"""
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import crawl_giaybongro as c          # noqa: E402

ROOT = c.ROOT
OUT = ROOT / 'tests' / 'search_eval' / 'data' / 'photos'
PER_COLOURWAY = 2


def main():
    sys.path.insert(0, str(ROOT))
    from clutch.catalog_import import build_catalogue, select
    shoes, _acc = select(*build_catalogue(require_images=False, name_colours=False))
    ids = [int(col[2].rsplit('/', 1)[-1][:-4]) for g in shoes for col in g['colours']]
    raw = {r['source_id']: r for r in json.loads(c.OUT.read_text(encoding='utf-8'))}
    OUT.mkdir(parents=True, exist_ok=True)
    c.CACHE.mkdir(parents=True, exist_ok=True)
    index_file = OUT / 'photos.json'
    found = json.loads(index_file.read_text(encoding='utf-8')) if index_file.exists() else {}
    for n, sid in enumerate(ids, 1):
        url = raw[sid]['url']
        page = c.CACHE / f'product-{sid}.html'
        if not page.exists():
            print(f'[{n}/{len(ids)}] page {sid}', flush=True)
            page.write_bytes(c.fetch(url))
        html = page.read_text(encoding='utf-8', errors='replace')
        gallery = re.findall(r'<img src="(/upload/images/[^"]+_%d_(\d+)_media_t2_\.(?:jpg|jpeg|png|webp))"' % sid, html)
        extra = [(u, int(k)) for u, k in gallery if int(k) >= 2][:PER_COLOURWAY]
        saved = []
        for u, k in extra:
            f = OUT / f'{sid}_{k}.jpg'
            if not f.exists():
                try:
                    f.write_bytes(c.fetch(c.BASE + u))
                    print(f'[{n}/{len(ids)}] photo {sid}_{k}', flush=True)
                except Exception as e:
                    print(f'[{n}/{len(ids)}] photo {sid}_{k} failed: {e}', flush=True)
                    continue
            saved.append(f.name)
        found[str(sid)] = saved
        index_file.write_text(json.dumps(found, indent=1), encoding='utf-8')
    print(f'{sum(len(v) for v in found.values())} extra photos for {len(found)} colourways -> {OUT}')


if __name__ == '__main__':
    main()
