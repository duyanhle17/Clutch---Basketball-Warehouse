"""Shoe advisor and comparison (an extra feature outside the 18 use cases of the report).

advise(need):
  1. the need goes through the same Query Service as text search (labels: brand, price, size, cut, court...)
     -> shoes that pass the label matching rule (search_text, kind = SHOE)
  2. words about the way the customer plays ("ngoài trời", "đệm êm", "hậu vệ", "cổ cao"...) are matched
     against the shoe attributes (cut, cushioning, court type) and the specs read from the store pages,
     and re-rank the shoes -> top k candidates
  3. the need and the facts of the k candidates go to an LLM (NVIDIA NIM), which picks 1-3 of them and
     says why, using only those facts. Ids are checked against the candidates. Without a key, or when the
     LLM fails, the picks come from the ranking itself (rules), so the page always answers.

Specs crawled from the store live in data/shoe_specs.json (not in the database: the ERD stays at 16 tables).
"""
import json
import os
import re
import time
import urllib.error
import urllib.request
from pathlib import Path

from .model import CUTS, COURTS, DomainError
from .repository import ProductRepository
from .service import normalize

ROOT = Path(__file__).resolve().parent.parent
SPECS_FILE = ROOT / 'data' / 'shoe_specs.json'
NIM_URL = 'https://integrate.api.nvidia.com/v1/chat/completions'
DEFAULT_MODELS = ('qwen/qwen4-35b-a3b', 'z-ai/glm-5.3-flash')

SPEC_FIELDS = (('traction', 'Traction', 'Độ bám'), ('cushioning', 'Cushioning feel', 'Đệm'),
               ('upper', 'Upper', 'Thân giày'), ('fit', 'Fit and sizing', 'Form, chọn size'),
               ('support', 'Support', 'Hỗ trợ, ổn định'), ('outdoor', 'Outdoor use', 'Chơi ngoài trời'))


def load_env(path=ROOT / '.env.local'):
    """KEY=value lines into os.environ (values already set win). The file is gitignored."""
    path = Path(path)
    if path.exists():
        for line in path.read_text(encoding='utf-8').splitlines():
            if '=' in line and not line.lstrip().startswith('#'):
                k, v = line.split('=', 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"\''))


class SpecStore:
    """Specs from the store pages, keyed by product name; reloaded when the file changes."""

    def __init__(self, path=SPECS_FILE):
        self.path, self.mtime, self.data = Path(path), None, {}

    def get(self, name):
        try:
            m = self.path.stat().st_mtime
        except OSError:
            return None
        if m != self.mtime:
            self.data, self.mtime = json.loads(self.path.read_text(encoding='utf-8')), m
        return self.data.get(name)


# cushioning setups, from firm and low (court feel) to soft and thick (impact protection)
CUSHION_SOFT = {'Zoom Air + Max Air': 3, 'Boost + Lightstrike': 3, 'React + Zoom Air': 2.5, 'Nitroedge': 2.5,
                'Zoom Air': 2, 'Boom foam': 2, 'Taichi adaptive foam': 2, 'Bounce Pro': 2,
                'Lightstrike': 1.5, 'A-Shock': 1.5, 'Rigorer foam': 1}
CUSHION_LOW = {'Lightstrike', 'Zoom Air', 'React + Zoom Air', 'Nitroedge', 'Bounce Pro'}


def _has(spec, field):
    return 1.0 if spec and spec.get('fields', {}).get(field) else 0.0


def _budget(p, spec, ctx):
    lo, hi = ctx['price_range']
    return 3 * (1 - (p.price - lo) / (hi - lo)) if hi > lo else 0


# (key, Vietnamese name, English name, keywords on the folded need, score(shoe, spec, ctx))
PROFILES = [
    ('outdoor', 'chơi sân ngoài trời', 'outdoor courts',
     ['outdoor', 'ngoai troi', 'xi mang', 'be tong', 'san nhua', 'san ngoai', 'cong vien', 'san truong', 'san xau'],
     lambda p, s, c: (3 if p.court_type in ('BOTH', 'OUTDOOR') else -2) + _has(s, 'outdoor')),
    ('indoor', 'sân trong nhà', 'indoor courts',
     ['indoor', 'trong nha', 'san go', 'san tham', 'nha thi dau'],
     lambda p, s, c: 1.5 if p.court_type == 'INDOOR' else 1),
    ('support', 'giữ cổ chân, ổn định', 'ankle support and stability',
     ['co cao', 'co chan', 'lat co', 'chan thuong', 'trung phong', 'center', 'big man', 'danh c', 'choi c',
      'vi tri c', 'danh so 5', 'danh 5', 'danh pf', 'danh f', 'kha cao', 'nguoi cao', 'to con', 'cao to', 'tien phong', 'forward',
      'va cham', 'on dinh', 'chac chan', 'giu chan', 'rebound', 'tranh bong', 'bat bong', 'support', 'ho tro'],
     lambda p, s, c: {'HIGH': 3, 'MID': 2}.get(p.cut, 0) + _has(s, 'support')),
    ('speed', 'nhẹ, nhanh, đổi hướng', 'light and quick',
     ['nhe chan', 'sieu nhe', 'giay nhe', 'nhe nhat', 'nhe hon', 'toc do', 'nhanh', 'hau ve', 'guard', 'dot pha',
      'doi huong', 'linh hoat', 'di bong', 'crossover', 'danh pg', 'danh sg', 'danh g', 'danh so 1', 'danh so 2', 'nho con', 'step back', 'stepback', 'ban xa', 'ban 3', 'quick'],
     lambda p, s, c: {'LOW': 3, 'MID': 1.5}.get(p.cut, 0) + (0.5 if p.cushioning in CUSHION_LOW else 0)),
    ('cushion', 'đệm êm, giảm chấn', 'soft cushioning',
     ['dem', 'em chan', 'em ai', 'rat em', 'sieu em', 'cuc em', 'em hon', 'giam chan', 'bat nhay', 'bat cao',
      'nhay', 'dau goi', 'khop goi', 'nang ky', 'nguoi nang', 'can nang', 'beo', 'dap ro', 'cushion', 'soft'],
     lambda p, s, c: CUSHION_SOFT.get(p.cushioning, 1.5) + 0.5 * _has(s, 'cushioning')),
    ('court_feel', 'cảm giác sân, phản hồi nhanh', 'court feel',
     ['cam giac san', 'phan hoi', 'sat san', 'court feel', 'responsive'],
     lambda p, s, c: 2 if p.cushioning in CUSHION_LOW else 0),
    ('traction', 'bám sân tốt', 'grip',
     ['bam san', 'do bam', 'bam tot', 'bam dinh', 'truot', 'tron', 'traction', 'grip'],
     lambda p, s, c: 1.5 * _has(s, 'traction') + (0.5 if p.court_type == 'INDOOR' else 0)),
    ('wide', 'chân bè, cần form rộng', 'wide feet',
     ['chan be', 'be ngang', 'chan rong', 'mu chan day', 'chan to', 'wide'],
     lambda p, s, c: -1.5 if re.search(r'om chan|bo chat|bo qua chat|chan be', normalize(((s or {}).get('fields') or {}).get('fit', ''))) else 0),
    ('budget', 'tiết kiệm', 'budget',
     ['gia re', 're nhat', 're hon', 'tiet kiem', 'sinh vien', 'hoc sinh', 'gia mem', 'binh dan', 'cheap', 'budget'],
     _budget),
]


PRICE_NEAR = re.compile(r'(?:tam|khoang|tam gia|around|about|budget|ngan sach)\s*(\d+(?:[.,]\d+)?)\s*(trieu|tr|cu|m|k|nghin|ngan)?(?!\w)')


def target_price(folded):
    """'tầm 2 triệu', 'khoảng 1tr5', 'budget 1500k' -> a price to stay close to (a soft wish, not a filter)."""
    m = re.search(r'(?:tam|khoang|around|about|budget|ngan sach)\s*(\d+)\s*(?:tr|trieu|cu)\s*(\d)(?!\w)', folded)
    if m:                                                   # "1tr5" = 1.5 million
        return int(m.group(1)) * 1_000_000 + int(m.group(2)) * 100_000
    m = PRICE_NEAR.search(folded)
    if not m:
        return None
    n, unit = float(m.group(1).replace(',', '.')), m.group(2)
    if unit in ('trieu', 'tr', 'cu', 'm') or (not unit and n <= 10):
        return int(n * 1_000_000)
    if unit in ('k', 'nghin', 'ngan') or (not unit and n >= 100):
        return int(n * 1000)
    return None


def _vn(text):
    """True when the customer writes Vietnamese (the answer follows their language)."""
    return normalize(text) != re.sub(r'\s+', ' ', re.sub(r'[^\w\s-]', ' ', (text or '').lower())).strip()


def _money(n):
    return f'{n:,}'.replace(',', '.') + 'đ'


class AdvisorService:
    def __init__(self, db, search, specs=None):
        self.db, self.search, self.products = db, search, ProductRepository()
        self.specs = specs or SpecStore()
        self.cache = {}

    def status(self):
        """Which LLM the advisor will try first (shown in the chat header)."""
        load_env()
        on = bool(os.environ.get('NVIDIA_API_KEY')) and os.environ.get('CLUTCH_LLM', '1') != '0'
        models = [m for m in [os.environ.get('CLUTCH_LLM_MODEL')] if m] or list(DEFAULT_MODELS)
        return {'llm': on, 'model': models[0] if on else None, 'fallback': models[1:] if on else [],
                'provider': 'NVIDIA NIM' if on else None}

    # ------------------------------------------------------------ compare
    def compare(self, ids):
        if not 1 <= len(ids) <= 4:
            raise DomainError('INVALID_INPUT', 'Choose 1 to 4 products to compare.')
        with self.db.read() as c:
            found = {p.product_id: p for p in self.products.find_all(c)}
        items = []
        for i in dict.fromkeys(ids):
            p = found.get(i)
            if not p:
                raise DomainError('NOT_FOUND', f'Product {i} was not found.')
            items.append(self._facts(p, ui=True))
        return {'items': items, 'fields': [{'key': k, 'label': en, 'label_vi': vi} for k, en, vi in SPEC_FIELDS]}

    def _facts(self, p, ui=False):
        def num(x):
            try:
                return float(x)
            except ValueError:
                return 99.0
        sizes = sorted({s.size for s in p.skus}, key=num)
        in_stock = sorted({s.size for s in p.skus if s.available_quantity > 0}, key=num)
        spec = self.specs.get(p.name) if p.KIND == 'SHOE' else None
        d = p.to_dict(with_skus=False) if ui else {'id': p.product_id, 'name': p.name, 'brand': p.brand}
        d.update({'cut': getattr(p, 'cut', None), 'cushioning': getattr(p, 'cushioning', None),
                  'court_type': getattr(p, 'court_type', None), 'signature': getattr(p, 'signature_player', None),
                  'sizes': [sizes[0], sizes[-1]] if sizes else [], 'sizes_in_stock': in_stock,
                  'price_min': min(s.current_price for s in p.skus), 'price_max': max(s.current_price for s in p.skus),
                  'store_notes': (spec or {}).get('fields', {}), 'source': (spec or {}).get('source')})
        return d

    # ------------------------------------------------------------ advise
    def advise(self, need, k=6, context=None):
        """context = the customer's earlier messages in this chat (up to 2): they are read together with the
        new one, so "dưới 2 triệu" after "tôi đánh C" keeps the position."""
        need = re.sub(r'\s+', ' ', str(need or '')).strip()
        earlier = [re.sub(r'\s+', ' ', str(x)).strip()[:300] for x in (context or [])[-2:] if str(x).strip()]
        if len(need) < 3:
            raise DomainError('INVALID_INPUT', 'Tell us a bit about how you play (court, position, budget...).')
        if len(need) > 300:
            raise DomainError('INVALID_INPUT', 'Please keep it under 300 characters.')
        t0 = time.perf_counter()
        said = '. '.join(earlier + [need])
        res = self.search.search_text(said[-200:], {'kind': 'SHOE'})
        with self.db.read() as c:
            shoes = [p for p in self.products.find_all(c) if p.KIND == 'SHOE' and p.sale_status == 'ON_SALE']
        for p in shoes:
            p.price = min(s.current_price for s in p.skus)
        folded = ' ' + normalize(said) + ' '
        asked = [pr for pr in PROFILES if any(re.search(r'(?<!\w)' + re.escape(w) + r'(?!\w)', folded) for w in pr[3])]
        ctx = {'price_range': (min(p.price for p in shoes), max(p.price for p in shoes))}
        hits = [it['id'] for it in res['items']]
        full = {c['id'] for c in res['cards'] if not c['missed']}
        missed = {}
        for c in res['cards']:
            if c['id'] not in full:
                missed.setdefault(c['id'], c['missed'])
        want = None if (res['understood'].get('max_price') or res['understood'].get('min_price')) else target_price(folded)
        colours = {it['id']: (it.get('matching_colours') or [None])[0] for it in res['items']}
        pool = [p for p in shoes if p.product_id in hits] if hits else list(shoes)
        relaxed = not hits and bool(res['labels'])

        q = self.search.text_engine.understand(said[-200:])[0] if not hits and res['labels'] else None

        def rank(p):
            spec = self.specs.get(p.name)
            fit = {pr[0]: pr[4](p, spec, ctx) for pr in asked}
            s = sum(fit.values())
            if q is not None:                               # nothing matches all labels: reward the ones it keeps
                w = self.search.LABEL_WEIGHTS
                s += 0.8 * max(sum(w[lab] * self.search._check(lab, q, p, col, [k for k in p.skus if k.color == col])
                                   for lab in res['labels']) for col in dict.fromkeys(k.color for k in p.skus))
            if p.product_id in hits:
                s += 3 * (1 - hits.index(p.product_id) / len(hits))
            if want:                                        # around a price: lose points the further away
                s -= min(4, 4 * abs(p.price - want) / want)
            return s, fit

        scored = sorted(((rank(p), p) for p in pool), key=lambda x: (-x[0][0], x[1].price, x[1].product_id))
        if hits and len(scored) < 3:                       # too few strict matches: add the closest others
            extra = sorted(((rank(p), p) for p in shoes if p.product_id not in hits),
                           key=lambda x: (-x[0][0], x[1].price))
            scored += extra[:3 - len(scored)]
        kept = {}
        if q is not None:                                   # which labels each shoe keeps (any colour)
            for _, p in scored:
                kept[p.product_id] = [lab for lab in res['labels'] if any(
                    self.search._check(lab, q, p, col, [x for x in p.skus if x.color == col])
                    for col in dict.fromkeys(x.color for x in p.skus))]
        top = scored[:k]
        for lab in (res['labels'] if q is not None else []):  # keep one shoe per label so the LLM can weigh them
            if not any(lab in kept[p.product_id] for _, p in top):
                best = next((x for x in scored if lab in kept[x[1].product_id]), None)
                if best:
                    top = top[:k - 1] + [best] if len(top) >= k else top + [best]
        cands = []
        for (score, fit), p in top:
            d = self._facts(p, ui=True)
            d.update({'fit_score': round(score, 2), 'strict': p.product_id in full,
                      'missed': missed.get(p.product_id, []) if p.product_id in hits else
                      [lab for lab in res['labels'] if lab not in kept.get(p.product_id, [])],
                      'colour': colours.get(p.product_id), 'good_for': [pr[0] for pr in asked if fit[pr[0]] >= 2]})
            cands.append(d)
        vi = _vn(need)
        out = {'need': need, 'context': earlier, 'understood': res['understood'], 'target_price': want, 'labels': res['labels'], 'relaxed': relaxed,
               'needs': [{'key': pr[0], 'name': pr[1] if vi else pr[2]} for pr in asked],
               'candidates': cands, 'lang': 'vi' if vi else 'en'}
        picks = self._llm(need, out) if cands else None
        if picks:
            out.update(picks)
        else:
            out.update(self._rules(out, vi))
        out['took_ms'] = round((time.perf_counter() - t0) * 1000, 1)
        return out

    def _rules(self, out, vi):
        picks = []
        names = {n['key']: n['name'] for n in out['needs']}
        for d in out['candidates'][:3]:
            cut = {'LOW': 'cổ thấp', 'MID': 'cổ lửng (mid)', 'HIGH': 'cổ cao'}[d['cut']] if vi \
                else CUTS.get(d['cut'], d['cut']).lower()
            court = {'INDOOR': 'sân trong nhà', 'OUTDOOR': 'sân ngoài trời', 'BOTH': 'cả trong nhà và ngoài trời'}[d['court_type']] if vi \
                else COURTS.get(d['court_type'], d['court_type']).lower()
            good = ', '.join(names[g] for g in d['good_for'])
            if vi:
                r = f"{cut}, đệm {d['cushioning']}, đi {court}; giá từ {_money(d['price_min'])}."
                r += f' Hợp với: {good}.' if good else ''
            else:
                r = f"{cut}, {d['cushioning']} cushioning, for {court}; from {_money(d['price_min'])}."
                r += f' Suits: {good}.' if good else ''
            picks.append({'id': d['id'], 'reason': r[0].upper() + r[1:]})
        if vi:
            s = ('Gợi ý theo quy tắc: xếp theo nhãn tìm được trong câu và thuộc tính giày'
                 + (f" ({', '.join(names.values())})." if names else '.'))
        else:
            s = 'Rule-based picks: ranked by the labels in your request and the shoe attributes' \
                + (f" ({', '.join(names.values())})." if names else '.')
        return {'picks': picks, 'summary': s, 'source': 'rules', 'model': None}

    # ------------------------------------------------------------ LLM
    SYSTEM = ("You are the basketball shoe advisor of the Clutch store. You get the customer's need and a list of "
              "candidate shoes with facts. Choose the 1 to 3 candidates that suit the need best, best first. Use only "
              "the facts given: never invent technologies, prices, weights or specs, and never recommend a shoe that "
              "is not in the list. Cut, cushioning and court are estimated from the model line, so say 'likely' rather than "
              "stating them as certain. Cushioning is not grip: claim traction, weight or durability only when a store note "
              "says so. Talk about sizing (true to size, half a size up) only when a store fit note says so; otherwise just "
              "say whether the asked size is in stock. If a candidate misses part of the need (budget, court), say so. Reply in the "
              "customer's language (Vietnamese if they write Vietnamese). Output exactly one JSON object: "
              '{"summary": "<one or two sentences>", "picks": [{"id": <candidate id>, "reason": "<one or two '
              'sentences citing the facts>"}]}. No markdown, no text outside the JSON.')

    def _llm(self, need, out):
        load_env()
        key = os.environ.get('NVIDIA_API_KEY')
        if not key or os.environ.get('CLUTCH_LLM', '1') == '0':
            out['llm_note'] = 'no API key' if not key else 'LLM turned off'
            return None
        facts = []
        for d in out['candidates']:
            f = {'id': d['id'], 'name': d['name'], 'brand': d['brand'], 'cut': d['cut'], 'cushioning': d['cushioning'],
                 'court': d['court_type'], 'signature_player': d['signature'],
                 'price_vnd': d['price_min'] if d['price_min'] == d['price_max'] else [d['price_min'], d['price_max']],
                 'eu_sizes_in_stock': d['sizes_in_stock'], 'matches_all_conditions': d['strict'],
                 'misses': d['missed']}
            if out['understood'].get('size'):
                f['asked_size_in_stock'] = out['understood']['size'] in d['sizes_in_stock']
            notes = {k: v for k, v in d['store_notes'].items() if v}
            if notes:
                f['store_review_notes'] = notes
            facts.append(f)
        cond = dict(out['understood'], **({'around_price_vnd': out['target_price']} if out['target_price'] else {}))
        msg = ((f'Earlier messages from the customer: {json.dumps(out["context"], ensure_ascii=False)}\n'
                if out['context'] else '') +
               f'Customer need (latest message, it wins over earlier ones): {need}\nConditions read from it: {json.dumps(cond, ensure_ascii=False)}'
               f'\nCandidates: {json.dumps(facts, ensure_ascii=False)}')
        ck = (tuple(out['context']), need, tuple(d['id'] for d in out['candidates']))
        if ck in self.cache:
            return self.cache[ck]
        models = [m for m in [os.environ.get('CLUTCH_LLM_MODEL')] if m] or list(DEFAULT_MODELS)
        ids = {d['id'] for d in out['candidates']}
        errors = []
        for model in models:
            try:
                text = self._chat(model, key, msg)
                data = json.loads(re.search(r'\{.*\}', text, re.S).group(0))
                picks, seen = [], set()
                for p in data.get('picks') or []:
                    pid = int(p.get('id'))
                    if pid in ids and pid not in seen and str(p.get('reason') or '').strip():
                        seen.add(pid)
                        picks.append({'id': pid, 'reason': str(p['reason']).strip()[:500]})
                if not picks:
                    raise ValueError('no valid pick')
                r = {'picks': picks[:3], 'summary': str(data.get('summary') or '').strip()[:600],
                     'source': 'llm', 'model': model}
                if len(self.cache) > 200:
                    self.cache.clear()
                self.cache[ck] = r
                return r
            except Exception as e:                                  # 503, timeout, bad JSON: next model, then rules
                errors.append(f'{model}: {type(e).__name__}')
        out['llm_note'] = 'LLM unavailable (' + '; '.join(errors) + ')'
        return None

    def _chat(self, model, key, msg, timeout=30):
        payload = {'model': model, 'temperature': 0.2, 'max_tokens': 700,
                   'response_format': {'type': 'json_object'},
                   'chat_template_kwargs': {'enable_thinking': False, 'thinking': False},
                   'messages': [{'role': 'system', 'content': self.SYSTEM}, {'role': 'user', 'content': msg}]}
        for _ in range(2):
            req = urllib.request.Request(NIM_URL, data=json.dumps(payload).encode(),
                                         headers={'Authorization': 'Bearer ' + key, 'Content-Type': 'application/json'})
            try:
                with urllib.request.urlopen(req, timeout=timeout) as r:
                    return json.loads(r.read())['choices'][0]['message'].get('content') or ''
            except urllib.error.HTTPError as e:
                if e.code == 400 and 'response_format' in payload:   # model without JSON mode
                    payload.pop('response_format')
                    continue
                raise
        return ''
