"""Turns the raw records of tools/crawl_giaybongro.py into Chapter 4 catalogue rows.

The site lists one page per colourway ("Harden Vol.6 Clear Pink"). The data model sells a
Product in several colours and sizes (SKU = product + colour + size, BR-01), so pages of the
same model are grouped into one Product and each page becomes one colour of it, with its own
photo and price.

Fields the site does not publish are filled by documented rules, never presented as measured:
  cut, cushioning, court_type, signature_player   from the model line (LINES below)
  sizes                                            standard EU runs (SHOE_SIZES)
  available_quantity                               deterministic pseudo-random 0-12 per SKU
  description                                      generated from the specification
"""
import json
import random
import re
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RAW = ROOT / 'data' / 'giaybongro.json'
IMG_DIR = ROOT / 'static' / 'img' / 'gbr'

BRANDS = [('li-ning', 'LI-NING'), ('lining', 'LI-NING'), ('adidas', 'ADIDAS'), ('nike', 'NIKE'), ('jordan', 'JORDAN'),
          ('anta', 'ANTA'), ('peak', 'PEAK'), ('rigorer', 'RIGORER'), ('crossover', 'CROSSOVER'), ('puma', 'PUMA'),
          ('under armour', 'UNDER ARMOUR'), ('new balance', 'NEW BALANCE')]
CATEGORY_BRAND = {'giay-nike-chinh-hang': 'NIKE', 'giay-adidas-chinh-hang': 'ADIDAS', 'giay-anta-chinh-hang': 'ANTA',
                  'giay-peak-chinh-hang': 'PEAK', 'giay-lining-chinh-hang': 'LI-NING'}

# model keyword -> (signature player, cut, cushioning or None for the brand default)
LINES = [
    ('harden', 'James Harden', 'MID', 'Boost + Lightstrike'), ('trae young', 'Trae Young', 'LOW', 'Lightstrike'),
    ('d.o.n', 'Donovan Mitchell', 'MID', 'Lightstrike'), ('dame', 'Damian Lillard', 'LOW', 'Bounce Pro'),
    ('ae 1', 'Anthony Edwards', 'MID', 'Jet Boost'), ('anthony edwards', 'Anthony Edwards', 'MID', 'Jet Boost'),
    ('gh1', 'Gordon Hayward', 'MID', 'A-Flashfoam'), ('kai', 'Kyrie Irving', 'LOW', 'Nitroedge'), ('kt', 'Klay Thompson', 'MID', 'Nitroedge'),
    ('shock wave', None, 'LOW', 'A-Shock'), ('ja ', 'Ja Morant', 'LOW', 'Zoom Air'),
    ('sabrina', 'Sabrina Ionescu', 'LOW', 'React + Zoom Air'), ('book', 'Devin Booker', 'LOW', 'Zoom Air'),
    ('a one', 'A\'ja Wilson', 'LOW', 'Air Zoom'), ('zoom freak', 'Giannis Antetokounmpo', 'MID', 'Zoom Air'),
    ('giannis', 'Giannis Antetokounmpo', 'MID', 'Zoom Air'), ('lebron', 'LeBron James', 'HIGH', 'Zoom Air + Max Air'),
    ('kobe', 'Kobe Bryant', 'LOW', 'Zoom Air'), ('kd', 'Kevin Durant', 'MID', 'Zoom Air'),
    ('luka', 'Luka Doncic', 'MID', 'Formula 23 foam'), ('tatum', 'Jayson Tatum', 'LOW', 'Air Zoom'),
    ('gt cut', None, 'LOW', 'ZoomX'), ('g.t. cut', None, 'LOW', 'ZoomX'), ('wade', 'Dwyane Wade', 'MID', 'Boom foam'),
    ('dlo', 'D\'Angelo Russell', 'LOW', 'Boom foam'), ('jimmy butler', 'Jimmy Butler', 'MID', 'Boom foam'),
    ('yushuai', None, 'MID', 'Boom foam'), ('taichi', None, 'MID', 'Taichi adaptive foam'),
    ('taiji', None, 'MID', 'Taichi adaptive foam'), ('ar', 'Austin Reaves', 'LOW', 'Rigorer foam'),
    ('curry', 'Stephen Curry', 'LOW', 'UA Flow'), ('mb', 'LaMelo Ball', 'MID', 'Nitro foam'),
]
BRAND_CUSHION = {'NIKE': 'Zoom Air', 'JORDAN': 'Zoom Air', 'ADIDAS': 'Lightstrike', 'ANTA': 'A-Shock',
                 'PEAK': 'Taichi adaptive foam', 'LI-NING': 'Boom foam', 'RIGORER': 'Rigorer foam',
                 'CROSSOVER': 'EVA foam', 'PUMA': 'Nitro foam'}
SHOE_SIZES = ['39', '40', '40.5', '41', '42', '42.5', '43', '44', '45']
WOMEN_SIZES = ['36', '37', '38', '39', '40', '41']
ACC = {  # accessory_type -> (sizes, material, compatibility)
    'SOCKS': (['S', 'M', 'L'], 'Cotton-polyester blend', 'All basketball shoes'),
    'SLEEVE': (['S', 'M', 'L'], 'Nylon spandex', None),
    'BAG': (['Free size'], 'Polyester', 'Shoes, ball and kit'),
}
SKIP = re.compile(r'(?i)\bkids?\b|tre em|trẻ em')
SITE_CODE = re.compile(r'-\s*([A-Z]{2,4}\d{2,3})\s*$')
# Vietnamese / English colour words in accessory names -> colour label
COLOUR_WORDS = [('đen', 'Black'), ('trắng', 'White'), ('xám', 'Grey'), ('camo', 'Camo'), ('red', 'Red'), ('đỏ', 'Red')]
ACC_BRANDS = [('jordan', 'JORDAN'), ('jd ', 'JORDAN'), ('stance', 'STANCE'), ('under armour', 'STANCE'),
              ('tommup', 'TOMMUP'), ('kay yow', 'NIKE'), ('nike', 'NIKE'), ('just do it', 'NIKE'), ('elite', 'NIKE')]
# coarse palette for naming a photo's main colour when the site gives no colourway name
PALETTE = [('Black', (25, 25, 25)), ('White', (240, 240, 240)), ('Grey', (140, 140, 140)), ('Red', (190, 35, 40)),
           ('Pink', (240, 150, 185)), ('Orange', (240, 130, 40)), ('Yellow', (240, 210, 50)), ('Green', (60, 150, 70)),
           ('Teal', (40, 160, 160)), ('Blue', (50, 100, 210)), ('Navy', (30, 40, 80)), ('Purple', (120, 70, 180)),
           ('Brown', (120, 80, 45)), ('Beige', (215, 185, 130)), ('Purple', (175, 150, 215))]


def hue_name(r, g, b):
    """HSV rules: dark -> Black, unsaturated -> White/Grey, otherwise the hue band.
    Colourful pixels weigh 3x, because the colourway is named after its accents."""
    import colorsys
    h, sat, v = colorsys.rgb_to_hsv(r / 255, g / 255, b / 255)
    h *= 360
    if v < 0.22:
        return 'Black', 1
    lavender = 240 <= h < 300 and sat >= 0.1
    if sat < 0.2 and not lavender:
        return ('White' if v > 0.78 else 'Grey'), 1
    if (h < 45) and v < 0.5:
        name = 'Brown'
    elif h < 15 or h >= 345 or (h >= 300 and v < 0.55):
        name = 'Red'
    elif h < 42:
        name = 'Orange'
    elif h < 70:
        name = 'Yellow'
    elif h < 165:
        name = 'Green'
    elif h < 195:
        name = 'Teal'
    elif h < 255:
        name = 'Navy' if v < 0.4 else 'Blue'
    elif h < 290:
        name = 'Purple'
    else:
        name = 'Pink'
    return name, 3


def photo_colour(path):
    """Names the one or two main colours of a product photo.

    The shoe sits in the middle of the frame on a light background, so only the centre 60% is
    read and near-white / background-coloured pixels are skipped."""
    try:
        from PIL import Image
        im = Image.open(path).convert('RGB').resize((60, 60))
    except Exception:
        return None
    px = [im.getpixel((x, y)) for y in range(12, 48) for x in range(6, 54)]
    corners = [im.getpixel(xy) for xy in ((0, 0), (59, 0), (0, 59), (59, 59))]
    bg = tuple(sorted(c[i] for c in corners)[1] for i in range(3))
    counts = {}
    for p in px:
        if min(p) > 225 or sum(abs(p[i] - bg[i]) for i in range(3)) < 45:
            continue
        name, weight = hue_name(*p)
        counts[name] = counts.get(name, 0) + weight
    total = sum(counts.values())
    if total < 40:
        return 'White'                                    # almost nothing but light pixels: a white shoe
    top = sorted(counts, key=counts.get, reverse=True)
    names = [top[0]] + [n for n in top[1:2] if counts[n] > 0.3 * total]
    return ' / '.join(names)


def _ascii(s):
    s = unicodedata.normalize('NFD', s.replace('đ', 'd').replace('Đ', 'D'))
    return ''.join(ch for ch in s if unicodedata.category(ch) != 'Mn')


EN_COLOURS = {'black', 'white', 'grey', 'gray', 'red', 'pink', 'orange', 'yellow', 'green', 'teal', 'blue', 'navy',
              'purple', 'brown', 'beige', 'cream', 'gold', 'camo', 'violet', 'aqua', 'lavender', 'cyan'}


def colour_words_in(text):
    return set(re.findall(r'[a-z]+', text.lower())) & EN_COLOURS


def clean_name(name):
    name = re.sub(r'\[[^\]]*\]|\([^)]*\)', ' ', name)
    name = re.sub(r'(?i)^gi[aà]y( b[oó]ng r[oổ])?\s+', '', name.strip())
    return re.sub(r'\s+', ' ', name).strip()


def split_model(name):
    """'Harden Vol.6 Clear Pink' -> ('Harden Vol.6', 'Clear Pink'); the model ends at the first number."""
    words = re.sub(r'(?i)\bvol\.?\s*(\d)', r'Vol.\1', name).split()
    for i, w in enumerate(words):
        if re.search(r'\d', w):
            j = i + 1
            if j < len(words) and re.fullmatch(r'(?i)ep|pro|low|mid|se', words[j]) and j + 1 < len(words):
                j += 1
            return ' '.join(words[:j]), ' '.join(words[j:])
    return name, ''


def brand_of(rec, name):
    low = (rec['brand_label'] + ' ' + name).lower()
    for key, brand in BRANDS:
        if key in low:
            return brand
    return CATEGORY_BRAND.get(rec['category'], 'OTHER')


def line_of(model):
    low = ' ' + _ascii(model).lower() + ' '
    for key, sig, cut, cush in LINES:
        if re.search(r'(?<![a-z])' + re.escape(key.strip()) + r'(?![a-z])', low):
            return sig, cut, cush
    return None, 'MID', None


def code_part(text, n):
    letters = re.sub(r'[^A-Z0-9]', '', _ascii(text).upper())
    return letters[:n] or 'X'


def model_code(model):
    words = re.findall(r'[A-Za-z]+|\d+', _ascii(model))
    head = ''.join(w[0] for w in words if w.isalpha())[:3]
    digits = ''.join(w for w in words if w.isdigit())[:2]
    return (head + digits).upper() or 'MDL'


COLOUR_NAMES = ROOT / 'data' / 'colour_names.json'     # names checked by eye against each photo
SPECS = ROOT / 'data' / 'shoe_specs.json'               # notes from the store's review (tools/build_specs.py)


def _json(path):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}


def build_catalogue(raw=None, require_images=True, name_colours=True):
    """Returns (shoes, accessories); each product has colours [(colour, price, image_url)]."""
    raw = raw if raw is not None else json.loads(RAW.read_text(encoding='utf-8'))
    groups, checked = {}, (_json(COLOUR_NAMES) if name_colours else {})
    for rec in raw:
        if SKIP.search(rec['name']) or not rec.get('price'):
            continue
        if require_images and not (IMG_DIR / f"{rec['source_id']}.jpg").exists():
            continue
        name = clean_name(rec['name'])
        site_code = SITE_CODE.search(rec['brand_label'])
        if rec['kind'] == 'SHOE':
            brand = brand_of(rec, name)
            model, colour = split_model(name)
        else:
            low = name.lower() + ' '
            brand = next((b for k, b in ACC_BRANDS if k in low), 'GBR')
            colour = next((c for w, c in COLOUR_WORDS if re.search(r'(?i)(?<!\w)' + w + r'(?!\w)', name)), '')
            model = name
            for w, _c in COLOUR_WORDS:
                model = re.sub(r'(?i)\s*-?\s*(?<!\w)' + w + r'(?!\w)', '', model)
            model = re.sub(r'\s+', ' ', model).strip(' -')
        colour = colour.title() if colour.isupper() else colour
        key = (rec['kind'], brand, _ascii(model).lower())
        g = groups.setdefault(key, {'kind': rec['kind'], 'brand': brand, 'model': model, 'colours': [],
                                    'acc_type': rec['accessory_type'], 'women': rec['category'] == 'giay-bong-ro-nu',
                                    'sources': []})
        g['sources'].append(rec['url'])
        if site_code:
            g.setdefault('site_codes', []).append(site_code.group(1))
        if str(rec['source_id']) in checked:
            colour = checked[str(rec['source_id'])]  # hand-checked name wins over the automatic one
        else:
            photo = name_colours and photo_colour(IMG_DIR / f"{rec['source_id']}.jpg")
            if colour and photo and not colour_words_in(colour):
                colour = f'{colour} ({photo})'        # "Valentine (Pink / White)": searchable by colour
            colour = colour or photo or 'Colourway'
        names = [c[0] for c in g['colours']]
        if colour in names:
            n = 2
            while f'{colour} {n}' in names:
                n += 1
            colour = f'{colour} {n}'
        g['colours'].append((colour, rec['price'], f"/img/gbr/{rec['source_id']}.jpg", rec.get('list_price')))
    shoes, accessories = [], []
    for g in groups.values():
        (shoes if g['kind'] == 'SHOE' else accessories).append(g)
    return shoes, accessories


MAX_SHOES, MAX_COLOURS = 30, 3
ACC_QUOTA, MAX_ACC_COLOURS = {'SOCKS': 6, 'BAG': 5, 'SLEEVE': 4}, 3


def _newest(g):
    return max(int(c[2].rsplit('/', 1)[-1][:-4]) for c in g['colours'])


def select(shoes, accessories):
    """The prototype catalogue: 30 shoe models (at most 3 colourways each) and 15 accessories. Models sold in several
    colourways come first (they exercise the colour -> photo switch), then the newest."""
    pick = sorted(shoes, key=lambda g: (-min(len(g['colours']), MAX_COLOURS), -_newest(g)))[:MAX_SHOES]
    for g in pick:
        g['colours'] = g['colours'][:MAX_COLOURS]
    accs = []
    for t, n in ACC_QUOTA.items():
        group = sorted((g for g in accessories if g['acc_type'] == t),
                       key=lambda g: (-min(len(g['colours']), MAX_ACC_COLOURS), -_newest(g)))[:n]
        for g in group:
            g['colours'] = g['colours'][:MAX_ACC_COLOURS]
        accs += group
    return pick, accs


def wanted_images():
    """Source ids whose photo the selected catalogue needs (used by the crawler)."""
    shoes, accs = select(*build_catalogue(require_images=False, name_colours=False))
    return {int(c[2].rsplit('/', 1)[-1][:-4]) for g in shoes + accs for c in g['colours']}


def describe_shoe(g, sig, cut, cush, court):
    cut_text = {'LOW': 'low-cut', 'MID': 'mid-cut', 'HIGH': 'high-cut'}[cut]
    court_text = {'INDOOR': 'indoor courts', 'OUTDOOR': 'outdoor courts', 'BOTH': 'indoor and outdoor courts'}[court]
    brand = g['brand'].title()
    name = g['model'] if g['model'].lower().startswith(brand.lower()) else f"{brand} {g['model']}"
    parts = [f"{name}: a {cut_text} basketball shoe with {cush} cushioning for {court_text}."]
    if sig:
        parts.append(f'Signature line of {sig}.')
    parts.append('Colourways: ' + ', '.join(c[0] for c in g['colours']) + '.')
    return ' '.join(parts)


def court_of(brand, model=None):
    """ESTIMATE, not read from the store: the store pages give no court type. A review note on outdoor use
    (data/shoe_specs.json) wins; otherwise outdoor-capable rubber is taken as a selling point of the Chinese
    brands and the rest are treated as indoor. Cut and cushioning come from the LINES table in the same way."""
    if model and (_json(SPECS).get(model) or {}).get('fields', {}).get('outdoor'):
        return 'BOTH'
    return 'BOTH' if brand in ('ANTA', 'PEAK', 'LI-NING', 'RIGORER', 'CROSSOVER') else 'INDOOR'


def stock_for(sku_code):
    r = random.Random(sku_code).random()
    return 0 if r < 0.12 else 1 + int(r * 1000) % 12


def insert_all(c, products, t):
    """Writes the crawled catalogue through ProductRepository. Returns (shoes, accessories) counts."""
    shoes, accessories = select(*build_catalogue(require_images=False))
    for g in shoes + accessories:               # a colourway is sold only if its photo was downloaded
        g['colours'] = [c for c in g['colours'] if (ROOT / 'static' / c[2].lstrip('/')).exists()]
    shoes = [g for g in shoes if g['colours']]
    accessories = [g for g in accessories if g['colours']]
    used = set()

    def sku_code(base, colour_idx, size):
        code = f'{base}-C{colour_idx + 1}-{size.replace(" ", "").upper()}'
        assert code not in used, code
        used.add(code)
        return code

    for g in sorted(shoes, key=lambda g: (g['brand'], g['model'])):
        sig, cut, cush = line_of(g['model'])
        cush = cush or BRAND_CUSHION.get(g['brand'], 'EVA foam')
        court = court_of(g['brand'], g['model'])
        pid = products.insert_shoe(c, g['model'], g['brand'], describe_shoe(g, sig, cut, cush, court),
                                   cut, cush, court, sig, t)
        base = f"{code_part(g['brand'], 3)}-{model_code(g['model'])}-{pid:03d}"
        sizes = WOMEN_SIZES if g['women'] else SHOE_SIZES
        for i, (colour, price, img, _list) in enumerate(g['colours']):
            products.insert_image(c, pid, img, i)
            for size in sizes:
                code = sku_code(base, i, size)
                products.insert_sku(c, pid, code, colour, size, price, stock_for(code))
    for g in sorted(accessories, key=lambda g: (g['acc_type'], g['model'])):
        sizes, material, compat = ACC[g['acc_type']]
        kind = {'SOCKS': 'socks', 'SLEEVE': 'arm / leg sleeve', 'BAG': 'backpack'}[g['acc_type']]
        desc = f"{g['model']}: basketball {kind}, {g['brand'].title()}. Material: {material}."
        if g.get('site_codes'):
            desc += ' Supplier codes: ' + ', '.join(sorted(set(g['site_codes']))) + '.'
        pid = products.insert_accessory(c, g['model'], g['brand'], desc, g['acc_type'], material, compat, t)
        base = f"{g['acc_type'][:3]}-{code_part(g['brand'], 3)}-{pid:03d}"
        for i, (colour, price, img, _list) in enumerate(g['colours']):
            products.insert_image(c, pid, img, i)
            for size in sizes:
                code = sku_code(base, i, size)
                products.insert_sku(c, pid, code, colour, size, price, stock_for(code))
    return len(shoes), len(accessories)
