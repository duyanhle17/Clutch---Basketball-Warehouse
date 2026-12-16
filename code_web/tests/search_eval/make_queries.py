#!/usr/bin/env python3
"""Generates the labelled query sets: query -> labels (type, model, brand, colour, size, price).

Every query is built from a real product of the seeded catalogue, piece by piece, so we know
both the labels and which words carry each label (BIO tags for training a token tagger):

    "lebron 19 xanh size 42"
     B-MODEL I-MODEL B-COLOUR B-SIZE I-SIZE
    labels: {"model": ["Lebron 19"], "colour": "blue", "size": "42"}

Splits (three wording pools per label: A, B and NOVEL; product names are shared, the catalogue is fixed):
  train       1500  pools A + B + extra synonyms, typing noise (no diacritics 30%, one typo 10%)
  dev          300  same pools and noise, other queries: picks the best epoch / learning rate
  test         299  pool B only (words seen in training, new sentences), heavier noise (40% / 15%)
  test_novel   200  NOVEL pool: words used by no other split, heavier noise -> honest generalisation
  voice        100  pool B, no noise (--voice; read aloud by eval_voice.py)

Output (tests/search_eval/data/): train.jsonl, dev.jsonl, test.jsonl, test_novel.jsonl. One line:
    {"id", "query", "tokens", "tags", "labels", "split"}
"""
import random
import re
import unicodedata

from common import HERE, load_catalogue, product_colours, write_jsonl

R = random.Random(2026)

TYPE = {
    ('SHOE', None): (['giày', 'giày bóng rổ', 'shoes', 'basketball shoes'], ['đôi giày', 'giầy', 'sneakers', 'giày bóng rổ nam']),
    ('ACCESSORY', 'SOCKS'): (['tất', 'tất bóng rổ', 'socks'], ['vớ', 'đôi tất', 'basketball socks']),
    ('ACCESSORY', 'BAG'): (['balo', 'túi', 'backpack'], ['ba lô', 'balo đựng giày', 'bag']),
    ('ACCESSORY', 'SLEEVE'): (['băng tay', 'băng chân', 'sleeve'], ['bó gối', 'ống tay', 'arm sleeve']),
}
COLOUR = {'black': (['đen', 'black', 'màu đen'], ['đen tuyền', 'mau den', 'blackk']),
          'white': (['trắng', 'white', 'màu trắng'], ['trắng tinh', 'mau trang', 'all white']),
          'red': (['đỏ', 'red', 'màu đỏ'], ['đỏ rực', 'mau do', 'đỏ đô']),
          'pink': (['hồng', 'pink', 'màu hồng'], ['hồng pastel', 'mau hong', 'hồng phấn']),
          'blue': (['xanh dương', 'blue', 'màu xanh'], ['xanh biển', 'xanh', 'xanh nước biển']),
          'green': (['xanh lá', 'green'], ['xanh lá cây', 'xanh rêu']),
          'yellow': (['vàng', 'yellow'], ['vàng chanh', 'mau vang']),
          'orange': (['cam', 'orange'], ['màu cam', 'cam đất']),
          'purple': (['tím', 'purple'], ['tím than', 'mau tim']),
          'grey': (['xám', 'grey'], ['màu ghi', 'gray']),
          'brown': (['nâu', 'brown'], ['nâu đất', 'mau nau']),
          'teal': (['xanh ngọc', 'teal'], ['xanh mint', 'màu ngọc'])}
PRICE = (['dưới {m} triệu', 'under {m}m', 'giá dưới {m} triệu'], ['tầm {m}tr đổ lại', 'không quá {m} củ', 'dưới {m}tr', '<{m}tr'])
SIZE = (['size {s}', 'cỡ {s}'], ['sz {s}', 'số {s}', 'chân {s}'])
LEAD = (['', 'tìm', 'cho tôi', 'muốn mua'], ['', 'shop có', 'mình cần', 'có bán', 'ai có'])
# --- synonym enrichment: more ways people say each label, used in TRAINING only (train/dev)
EXTRA = {
    ('SHOE', None): ['sneaker', 'giày thể thao', 'giày nam', 'basketball sneakers', 'kicks', 'giày bóng rổ chính hãng'],
    ('ACCESSORY', 'SOCKS'): ['đôi vớ', 'tất thể thao', 'tất cổ cao', 'vớ bóng rổ'],
    ('ACCESSORY', 'BAG'): ['túi đựng giày', 'cặp', 'túi thể thao', 'balo bóng rổ'],
    ('ACCESSORY', 'SLEEVE'): ['băng gối', 'bó cổ chân', 'ống chân', 'leg sleeve', 'băng bảo vệ'],
    'black': ['đen nhám', 'all black', 'màu đen tuyền'], 'white': ['trắng sữa', 'màu trắng tinh'],
    'red': ['đỏ tươi', 'đỏ đậm', 'đỏ mận'], 'pink': ['hồng nhạt', 'hồng đậm'],
    'blue': ['xanh da trời', 'xanh navy', 'xanh lam', 'navy'], 'green': ['xanh lục', 'xanh olive', 'olive'],
    'yellow': ['vàng nghệ', 'vàng tươi'], 'orange': ['cam cháy', 'màu cam đậm'], 'purple': ['tím nhạt', 'tím đậm', 'violet'],
    'grey': ['xám tro', 'ghi', 'xám nhạt'], 'brown': ['nâu sẫm', 'màu be nâu'], 'teal': ['xanh ngọc bích', 'màu mint'],
    'PRICE': ['max {m} triệu', 'tối đa {m} triệu', 'dưới {m} củ', 'tầm {m} triệu đổ xuống'],
    'SIZE': ['size giày {s}', 'cỡ chân {s}', 'mang {s}'],
    'LEAD': ['cho mình xem', 'tư vấn', 'bên shop có'],
}
# --- a third set of wordings that NO split above uses: test_novel measures new words honestly
NOVEL = {
    ('SHOE', None): ['giày chơi bóng', 'đôi sneaker', 'giày đánh bóng rổ'],
    ('ACCESSORY', 'SOCKS'): ['vớ thể thao', 'tất chơi bóng'], ('ACCESSORY', 'BAG'): ['balô', 'túi xách thể thao'],
    ('ACCESSORY', 'SLEEVE'): ['đai bảo vệ gối', 'ống bó tay'],
    'black': ['đen bóng', 'màu mun'], 'white': ['trắng muốt', 'bạch'], 'red': ['đỏ son', 'màu đỏ thẫm'],
    'pink': ['hồng cánh sen', 'màu hồng nhạt'], 'blue': ['xanh coban', 'xanh biển đậm'], 'green': ['xanh bộ đội', 'xanh cốm'],
    'yellow': ['vàng óng', 'vàng nhạt'], 'orange': ['cam sữa', 'màu cam tươi'], 'purple': ['tím mộng mơ', 'tím lavender'],
    'grey': ['xám khói', 'màu tro'], 'brown': ['nâu cà phê', 'màu nâu đậm'], 'teal': ['xanh ngọc lam', 'ngọc'],
    'PRICE': ['chưa tới {m} triệu', 'budget {m}tr', 'trong tầm {m} triệu'],
    'SIZE': ['đi size {s}', 'chân cỡ {s}'],
    'LEAD': ['bên mình có', 'cho em xem', 'em muốn tìm'],
}


def words(pair, split, key):
    """Wordings of one label for a split: train/dev = pool A + pool B + extra synonyms,
    test/voice = pool B (seen words, new sentences), novel = never-seen words."""
    if split == 'novel':
        return NOVEL[key]
    if split in ('test', 'voice'):
        return pair[1]
    return pair[0] + pair[1] + EXTRA.get(key, [])


OUTSIDE = ['Kyrie', 'Curry', 'Kobe', 'Luka', 'Tatum', 'Giannis']   # names the shop does not stock


def strip_marks(text):
    text = text.replace('đ', 'd').replace('Đ', 'D')
    return ''.join(ch for ch in unicodedata.normalize('NFD', text) if unicodedata.category(ch) != 'Mn')


NOISE = {'train': (0.3, 0.10), 'dev': (0.3, 0.10), 'test': (0.4, 0.15),   # (no diacritics, one typo)
         'voice': (0.0, 0.0), 'novel': (0.4, 0.15)}      # spoken test: test wordings, said correctly (a voice has no typos)


SPOKEN = [(r'(\d+)tr\b', r'\1 triệu'), (r'<\s*', 'dưới '), (r'\bsz\b', 'size'), (r'\bblackk\b', 'black'),
          (r'\bmau den\b', 'màu đen'), (r'\bmau trang\b', 'màu trắng'), (r'\bmau do\b', 'màu đỏ'),
          (r'\bmau hong\b', 'màu hồng'), (r'\bmau vang\b', 'màu vàng'), (r'\bmau tim\b', 'màu tím'),
          (r'\bmau nau\b', 'màu nâu')]


def spoken(text):
    """How the voice split is said out loud: "3tr" -> "3 triệu", "sz" -> "size", accents back."""
    for pat, rep in SPOKEN:
        text = re.sub(pat, rep, text)
    return text


def noisy(text, split):
    if split == 'voice':
        return spoken(text)
    no_marks, typo = NOISE[split]
    if R.random() < no_marks:
        text = strip_marks(text)
    if R.random() < typo:
        words = text.split()
        long = [i for i, w in enumerate(words) if len(w) > 4 and w.isalpha()]
        if long:
            i = R.choice(long)
            w = words[i]
            j = R.randrange(1, len(w) - 1)
            words[i] = w[:j] + w[j + 1] + w[j] + w[j + 2:]
            text = ' '.join(words)
    return text


def model_aliases(products):
    """alias text -> product names it refers to (full name, name without brand, line, player)."""
    out = {}

    def add(alias, name):
        out.setdefault(alias, set()).add(name)

    for p in products:
        add(p.name, p.name)
        words = p.name.split()
        if words[0].upper() in ('ANTA', 'PEAK', 'LI-NING', 'RIGORER') and len(words) > 1:
            add(' '.join(words[1:]), p.name)
        if p.KIND == 'SHOE':
            line = []
            for w in words:
                if re.search(r'\d', w):
                    break
                line.append(w)
            if line and len(line) < len(words) and line[0].upper() not in ('ANTA', 'PEAK', 'LI-NING', 'RIGORER'):
                add(line[0], p.name)
            if p.signature_player:
                add(p.signature_player, p.name)
                add(p.signature_player.split()[-1], p.name)
    return out


def make(p, split, aliases):
    """One query about product p (or, rarely, about a name the shop does not sell)."""
    parts, labels = [], {}
    kind_key = (p.KIND, getattr(p, 'accessory_type', None) if p.KIND == 'ACCESSORY' else None)
    mine = [a for a, names in aliases.items() if p.name in names]
    use_model = p.KIND == 'SHOE' and R.random() < 0.55
    if use_model and R.random() < 0.08:
        alias = R.choice(OUTSIDE)
        labels['model'] = []                                        # asked for, not stocked
        parts.append((alias, 'MODEL'))
    elif use_model:
        alias = R.choice(mine)
        labels['model'] = sorted(aliases[alias])
        if split == 'test' and R.random() < 0.5:
            alias = alias.lower().replace('.', ' ').replace('-', ' ')
        parts.append((alias, 'MODEL'))
    if not use_model or R.random() < 0.4:
        labels['type'] = kind_key[1] or kind_key[0]
        parts.insert(0, (R.choice(words(TYPE[kind_key], split, kind_key)), 'TYPE'))
    extra = R.sample(['brand', 'colour', 'size', 'price'], R.randint(1 if use_model else 1, 3 if not use_model else 2))
    if use_model:
        extra = [e for e in extra if e != 'brand']
    for e in extra:
        if e == 'brand':
            labels['brand'] = p.brand
            b = p.brand.lower() if R.random() < 0.7 else p.brand.title()
            parts.append((b.replace('-', ' ') if split == 'test' and R.random() < 0.3 else b, 'BRAND'))
        elif e == 'colour':
            cols = sorted(c for c in product_colours(p) if c in COLOUR)
            if cols:
                c = R.choice(cols)
                labels['colour'] = c
                parts.append((R.choice(words(COLOUR[c], split, c)), 'COLOUR'))
        elif e == 'size':
            s = R.choice(p.skus).size
            labels['size'] = s
            parts.append((R.choice(words(SIZE, split, 'SIZE')).format(s=s), 'SIZE'))
        elif e == 'price':
            m = max(1, -(-min(s.current_price for s in p.skus) // 1_000_000))
            labels['max_price'] = m * 1_000_000
            parts.append((R.choice(words(PRICE, split, 'PRICE')).format(m=m), 'PRICE'))
    head, rest = parts[:1], parts[1:]
    R.shuffle(rest)
    lead = R.choice(words(LEAD, split, 'LEAD'))
    seq = ([(lead, 'O')] if lead else []) + head + rest
    tokens, tags = [], []
    for text, tag in seq:
        text = noisy(text, split)
        for k, w in enumerate(text.split()):
            tokens.append(w)
            tags.append('O' if tag == 'O' else ('B-' if k == 0 else 'I-') + tag)
    return tokens, tags, labels


def build(products, split, n):
    aliases = model_aliases(products)
    rows, seen = [], set()
    shoes = [p for p in products if p.KIND == 'SHOE']
    while len(rows) < n:
        p = R.choice(shoes if R.random() < 0.7 else products)
        tokens, tags, labels = make(p, split, aliases)
        q = ' '.join(tokens)
        if q in seen or len(labels) < 1:
            continue
        seen.add(q)
        rows.append({'id': f'{split}-{len(rows) + 1:04d}', 'query': q, 'tokens': tokens, 'tags': tags,
                     'labels': labels, 'split': split})
    return rows


def main():
    import sys
    _app, products = load_catalogue()
    if '--voice' in sys.argv:                  # the spoken test set only (eval_voice.py); other files untouched
        R.seed(4040)
        rows = build(products, 'voice', 100)
        write_jsonl(HERE / 'data' / 'voice.jsonl', rows)
        print(f'voice set: {len(rows)} queries')
        return
    out = HERE / 'data'
    out.mkdir(exist_ok=True)
    train = build(products, 'train', 1500)
    seen = {r['query'] for r in train}
    dev = [r for r in build(products, 'dev', 330) if r['query'] not in seen][:300]
    seen |= {r['query'] for r in dev}
    test = [r for r in build(products, 'test', 300) if r['query'] not in seen]
    novel = [r for r in build(products, 'novel', 200) if r['query'] not in seen]
    write_jsonl(out / 'test_novel.jsonl', novel)
    write_jsonl(out / 'train.jsonl', train)
    write_jsonl(out / 'dev.jsonl', dev)
    write_jsonl(out / 'test.jsonl', test)
    print(f'{len(products)} products -> train {len(train)}, dev {len(dev)}, test {len(test)}, test_novel {len(novel)}')
    for r in test[:10]:
        print('  ', r['query'], '->', r['labels'])


if __name__ == '__main__':
    main()
