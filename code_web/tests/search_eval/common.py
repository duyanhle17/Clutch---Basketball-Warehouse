"""Shared helpers for the search evaluation: the catalogue, query intents and relevance.

A query in the data sets carries an *intent*, the conditions a person typing it means:
    {"kind": "SHOE", "brand": "NIKE", "cut": "LOW", "colours": ["black"], "max_price": 3000000}
or, for a name query, {"model": "Harden Vol.6"} / {"player": "James Harden"}.
Relevance is computed from the intent and the catalogue, so labels never go stale when the
catalogue changes and nobody has to tick products by hand.
"""
import json
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT))
os.environ.setdefault('CLUTCH_AI', '0')

from clutch.text_search import colour_tokens  # noqa: E402

FIELDS = ['kind', 'acc_type', 'brand', 'cut', 'court', 'size', 'max_price', 'min_price', 'colours']


def load_catalogue():
    """Seeds a throw-away database from the crawled data and returns (app, products)."""
    import server
    from clutch.repository import ProductRepository
    app = server.build(Path(tempfile.mkdtemp()) / 'eval.sqlite3')
    with app.search.db.read() as c:
        products = ProductRepository().find_all(c)
    return app, products


def product_colours(p):
    return colour_tokens(s.color for s in p.skus)


def relevant(p, intent):
    """Does product p satisfy every condition of the intent?"""
    i = intent
    if i.get('kind') and p.KIND != i['kind']:
        return False
    if i.get('acc_type') and getattr(p, 'accessory_type', None) != i['acc_type']:
        return False
    if i.get('brand') and p.brand != i['brand']:
        return False
    if i.get('cut') and getattr(p, 'cut', None) != i['cut']:
        return False
    if i.get('court') and getattr(p, 'court_type', None) not in (i['court'], 'BOTH'):
        return False
    if i.get('model') and p.name.lower() != i['model'].lower():
        return False
    if i.get('player') and (getattr(p, 'signature_player', None) or '') != i['player']:
        return False
    if i.get('cushioning') and i['cushioning'].lower() not in (getattr(p, 'cushioning', '') or '').lower():
        return False
    skus = p.skus
    if i.get('size'):
        skus = [s for s in skus if s.size == i['size']]
    if i.get('max_price'):
        skus = [s for s in skus if s.current_price <= i['max_price']]
    if i.get('min_price'):
        skus = [s for s in skus if s.current_price >= i['min_price']]
    if i.get('colours'):
        skus = [s for s in skus if colour_tokens([s.color]) & set(i['colours'])]
    return bool(skus)


def read_jsonl(path):
    with open(path, encoding='utf-8') as f:
        return [json.loads(line) for line in f if line.strip()]


def write_jsonl(path, rows):
    with open(path, 'w', encoding='utf-8') as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + '\n')
