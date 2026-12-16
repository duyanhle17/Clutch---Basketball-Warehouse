#!/usr/bin/env python3
"""data/giaybongro_details.json (review sections crawled by crawl_details.py) -> data/shoe_specs.json.

Each section is put into one of six fixed fields by keywords on its heading (then on its text for
"outdoor"). A field keeps a short note: the first one or two sentences of the section, without the
store's sales lines. Fields with no section stay empty, and the compare page shows "—".
Run: python3 tools/build_specs.py
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from clutch.service import normalize  # noqa: E402

SRC, OUT = ROOT / 'data' / 'giaybongro_details.json', ROOT / 'data' / 'shoe_specs.json'
FIELDS = [   # field -> keywords on the folded heading, in priority order
    ('traction', ['traction', 'bam', 'de giay', 'outsole', 'van de', 'xuong ca']),
    ('fit', ['size', 'fit', 'form']),
    ('cushioning', ['dem', 'cushion', 'boost', 'zoom', 'lightstrike', 'bounce', 'foam', 'em']),
    ('upper', ['upper', 'than giay', 'chat lieu', 'lacing', 'vien']),
    ('support', ['support', 'suport', 'ho tro', 'on dinh', 'tpu', 'lockdown', 'co chan']),
    ('outdoor', ['outdoor', 'ngoai troi']),
]
JUNK_HEAD = re.compile(r'^(giam toi|tang |hinh anh|phoi mau)', re.I)
SALES = re.compile(r'giaybongro|cua hang|vui long|lien he|hotline|mua hang|tu van|uu dai|khuyen mai', re.I)
MAX = 230


def has(folded, words):
    return any(re.search(r'(?<!\w)' + re.escape(w) + r'(?!\w)', folded) for w in words)


def note(text):
    sents = [s.strip() for s in re.split(r'(?<=[.!?])\s+', text) if s.strip()]
    sents = [s for s in sents if not SALES.search(normalize(s)) and '[Thanh Lý]' not in s]
    out = ''
    for s in sents:
        if len(out) + len(s) + 1 > MAX:
            break
        out = (out + ' ' + s).strip()
    if not out and sents and len(sents[0]) <= 330:      # one long sentence: keep it whole
        out = sents[0]
    elif not out and sents:
        cut = sents[0][:MAX].rsplit(' ', 1)[0]
        out = cut.rstrip(',;:') + '…'
    return out


def build():
    details = json.loads(SRC.read_text(encoding='utf-8'))
    specs = {}
    for sid, d in details.items():
        secs = [s for s in d['sections'] if not JUNK_HEAD.search(normalize(s['heading']))
                and '[Thanh Lý]' not in s['text']]
        fields, used = {}, set()
        for key, words in FIELDS:
            hit = next(((i, s) for w in words for i, s in enumerate(secs)      # earlier keyword wins
                        if i not in used and has(normalize(s['heading']), [w]) and note(s['text'])), None)
            if hit:
                fields[key], used = {'note': note(hit[1]['text']), 'from': hit[1]['heading']}, used | {hit[0]}
        if 'outdoor' not in fields:                 # "...có thể đáp ứng được khả năng Outdoor" inside another section
            for s in secs:
                hit = [x for x in re.split(r'(?<=[.!?])\s+', s['text']) if has(normalize(x), ['outdoor', 'ngoai troi'])]
                if hit:
                    fields['outdoor'] = {'note': note(hit[0]), 'from': s['heading']}
                    break
        if fields:
            specs[d['product']] = {'source': d['url'], 'site_code': d.get('site_code'),
                                   'fields': {k: v['note'] for k, v in fields.items()},
                                   'from': {k: v['from'] for k, v in fields.items()}}
    OUT.write_text(json.dumps(specs, ensure_ascii=False, indent=1), encoding='utf-8')
    print(f'{len(specs)} of {len(details)} products have review notes -> {OUT.relative_to(ROOT)}')
    for name, s in specs.items():
        print(f'  {name}: {", ".join(s["fields"])}')


if __name__ == '__main__':
    build()
