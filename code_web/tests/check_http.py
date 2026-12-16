"""End-to-end HTTP checks against a temporary database (does not touch clutch.sqlite3).

Covers the verification scenarios of Tables 2.10 and 5.8: inheritance mapping, search,
cart merge, order transaction, repeated request, price change, stock race, tracking,
staff authorisation, version conflicts, history and image index.
"""
import base64
import concurrent.futures
import http.cookiejar
import json
import os
import sqlite3
import sys
import tempfile
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.dont_write_bytecode = True
os.environ['CLUTCH_SEED'] = 'sample'      # fixed stock of the built-in sample
os.environ['CLUTCH_AI'] = '0'             # lexical search only: fast and deterministic
os.environ['CLUTCH_IMAGE_MODEL'] = 'color-hist-v2'   # image checks without downloading a model
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server  # noqa: E402
from clutch.controller import make_handler  # noqa: E402
from clutch.db import TABLES  # noqa: E402
from clutch import service as service_mod, techlog  # noqa: E402

checks = []


def ok(cond, name):
    assert cond, name
    checks.append(name)


with tempfile.TemporaryDirectory() as tmp:
    db_path = Path(tmp) / 'test.sqlite3'
    service_mod.IndexService.BACKUP_DIR = Path(tmp) / 'index_backup'   # keep the real backups and logs untouched
    techlog.LOG_DIR = Path(tmp) / 'logs'
    app = server.build(db_path)
    httpd = ThreadingHTTPServer(('127.0.0.1', 0), make_handler(app))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = 'http://127.0.0.1:%d/api' % httpd.server_address[1]

    def client():
        return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def call(op, method, path, data=None):
        req = urllib.request.Request(base + path, method=method, headers={'Content-Type': 'application/json'},
                                     data=json.dumps(data).encode() if data is not None else None)
        try:
            with op.open(req) as r:
                return r.status, json.load(r)
        except urllib.error.HTTPError as e:
            return e.code, json.load(e)

    shopper = client()
    raw = sqlite3.connect(db_path)
    tables = {r[0] for r in raw.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    ok(set(TABLES) <= tables and len(TABLES) == 16, '16 tables of Chapter 4 exist')
    ok(raw.execute('SELECT COUNT(*) FROM product p WHERE (SELECT COUNT(*) FROM shoe s WHERE s.product_id=p.product_id)'
                   ' + (SELECT COUNT(*) FROM accessory a WHERE a.product_id=p.product_id) <> 1').fetchone()[0] == 0,
       'every product has exactly one subclass row (BR-09)')

    _, items = call(shopper, 'GET', '/products')
    shoes = [p for p in items if p['kind'] == 'SHOE']
    acc = [p for p in items if p['kind'] == 'ACCESSORY']
    ok(len(shoes) == 10 and len(acc) == 5, 'catalogue lists 10 shoes and 5 accessories')
    _, shoe = call(shopper, 'GET', '/products/%d' % shoes[0]['id'])
    _, sock = call(shopper, 'GET', '/products/%d' % acc[0]['id'])
    ok(shoe['specification'][0]['label'] == 'Cut' and sock['specification'][0]['label'] == 'Accessory type',
       'get_specification() differs by subclass (polymorphism)')

    _, r = call(shopper, 'POST', '/search', {'query': 'basketball socks', 'filters': {}})
    ok(r['items'][0]['kind'] == 'ACCESSORY', 'accent-insensitive keyword search finds socks')
    _, r = call(shopper, 'POST', '/search', {'query': 'shoe', 'filters': {'kind': 'ACCESSORY'}})
    ok(all(i['kind'] == 'ACCESSORY' for i in r['items']), 'kind filter is a hard filter')
    _, r = call(shopper, 'POST', '/search', {'query': 'zzzz', 'filters': {}})
    ok(r['status'] == 'EMPTY', 'no match returns EMPTY')
    static = Path(__file__).resolve().parents[1] / 'static'
    photo = lambda url: base64.b64encode((static / url.lstrip('/')).read_bytes()).decode()
    import io, wave
    buf = io.BytesIO()
    with wave.open(buf, 'wb') as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(16000), w.writeframes(b'\x00\x00' * 16000)
    _, r = call(shopper, 'POST', '/search/voice', {'audio': base64.b64encode(buf.getvalue()).decode()})
    ok(r['status'] == 'NEEDS_TEXT' and r['transcript'] == '', 'a silent recording asks the customer to type')
    ok(call(shopper, 'POST', '/search/voice', {'audio': base64.b64encode(b'RIFF not audio').decode()})[1]['code']
       == 'INVALID_INPUT', 'a file that is not a WAV recording is refused')
    _, r = call(shopper, 'POST', '/search/image', {'image': photo('/img/shoe_1.jpg')})
    ok(r['status'] == 'NEEDS_TEXT', 'image search without index asks for text')
    ok(call(shopper, 'POST', '/search/image', {'image': base64.b64encode(b'not an image at all').decode()})[1]['code']
       == 'INVALID_INPUT', 'a file that is not an image is refused before any model runs')

    sku = shoe['skus'][0]
    sock_sku = sock['skus'][0]
    call(shopper, 'POST', '/cart/items', {'sku_id': sku['id'], 'quantity': 1})
    _, cart = call(shopper, 'POST', '/cart/items', {'sku_id': sku['id'], 'quantity': 1})
    ok(len(cart['lines']) == 1 and cart['lines'][0]['quantity'] == 2, 'same SKU is merged into one cart line (BR-02)')
    _, cart = call(shopper, 'POST', '/cart/items', {'sku_id': sock_sku['id'], 'quantity': 2})
    ok(len(cart['lines']) == 2, 'shoe and accessory share one cart')
    ok(call(shopper, 'POST', '/cart/items', {'sku_id': sku['id'], 'quantity': 10})[0] == 409, 'cart refuses more than stock')
    ok(call(shopper, 'GET', '/products/%d' % shoes[0]['id'])[1]['skus'][0]['stock'] == 5, 'cart holds no stock')

    delivery = {'name': 'Demo', 'phone': '0911222333', 'address': '1 Pho Hue, Ha Noi'}
    order = {'request_id': 'req-test-0001', 'delivery': delivery, 'accepted_total': cart['total'] - 1}
    ok(call(shopper, 'POST', '/orders', order)[1]['code'] == 'PRICE_CHANGED', 'wrong accepted total is refused')
    order['accepted_total'] = cart['total']
    status, placed = call(shopper, 'POST', '/orders', order)
    ok(status == 200 and placed['order_code'].startswith('CL-'), 'order is recorded')
    ok(call(shopper, 'POST', '/orders', order)[1]['order_code'] == placed['order_code'], 'repeated request returns same order (BR-05)')
    ok(call(shopper, 'GET', '/cart')[1]['count'] == 0, 'ordered lines are removed from the cart')
    ok(call(shopper, 'GET', '/products/%d' % shoes[0]['id'])[1]['skus'][0]['stock'] == 3, 'stock decreased once')
    ok(raw.execute("SELECT COUNT(*) FROM inventory_movement WHERE source='ORDER'").fetchone()[0] == 2, 'order movements recorded')
    code, track = call(shopper, 'POST', '/orders/track', {'code': placed['order_code'], 'phone': '0911222333'})
    ok(code == 200 and len(track['items']) == 2, 'tracking with code and phone in the body (UC-09)')
    ok(call(shopper, 'POST', '/orders/track', {'code': placed['order_code'], 'phone': '0000000000'})[0] == 404, 'wrong phone reveals nothing')

    ok(call(shopper, 'PATCH', '/staff/skus/%d/price' % sku['id'], {'price': 1, 'version': 0})[0] == 403, 'customer cannot use staff API')
    ok(call(shopper, 'POST', '/auth/staff-login', {'login': 'demo', 'password': 'demo123'})[0] == 403, 'customer cannot log into staff portal')
    staff = client()
    ok(call(staff, 'POST', '/auth/staff-login', {'login': 'staff', 'password': 'clutch123'})[1]['user']['role'] == 'staff', 'staff login')
    cur = call(staff, 'GET', '/products/%d' % shoes[0]['id'])[1]['skus'][0]
    ok(call(staff, 'PATCH', '/staff/skus/%d/price' % sku['id'], {'price': 0, 'version': cur['version']})[0] == 400, 'non-positive price refused')
    ok(call(staff, 'PATCH', '/staff/skus/%d/price' % sku['id'], {'price': 2700000, 'version': cur['version'] + 7})[1]['code'] == 'CONFLICT',
       'stale version detected')
    ok(call(staff, 'PATCH', '/staff/skus/%d/price' % sku['id'], {'price': 2700000, 'version': cur['version']})[0] == 200, 'price changed')
    ok(call(shopper, 'POST', '/orders/track', {'code': placed['order_code'], 'phone': '0911222333'})[1]['items'][0]['price'] == sku['price'],
       'old order keeps its locked price (BR-04)')
    cur = call(staff, 'GET', '/products/%d' % shoes[0]['id'])[1]['skus'][0]
    ok(call(staff, 'PATCH', '/staff/skus/%d/quantity' % sku['id'], {'delta': -9, 'reason': 'Stock count', 'version': cur['version']})[1]['code'] == 'NEGATIVE_STOCK',
       'quantity never below zero')
    ok(call(staff, 'PATCH', '/staff/skus/%d/quantity' % sku['id'], {'delta': -2, 'reason': 'Stock count', 'version': cur['version']})[0] == 200, 'quantity adjusted')
    prod = [p for p in call(staff, 'GET', '/staff/products')[1] if p['id'] == shoes[0]['id']][0]
    ok(call(staff, 'PATCH', '/staff/products/%d/description' % prod['id'], {'description': 'New description', 'updated_at': prod['updated_at']})[0] == 200,
       'description changed')
    hist = call(staff, 'GET', '/staff/history')[1]
    ok(len(hist['changes']) == 2 and any(m['source'] == 'STAFF' for m in hist['movements']), 'history has price, description and staff movement')

    imgs = call(staff, 'GET', '/staff/index/images')[1]['images']
    code, built = call(staff, 'POST', '/staff/index', {})
    ok(code == 200 and built['indexed'] > 0, 'image index rebuilt on the server')
    target = next(im for im in imgs if im['image_url'].endswith('.jpg'))
    _, r = call(shopper, 'POST', '/search/image', {'image': photo(target['image_url'])})
    ok(r['status'] == 'OK' and r['cards'][0]['id'] == target['product_id'], 'image search returns the closest product')
    first_version = built['index_version']
    code, again = call(staff, 'POST', '/staff/index', {})
    ok(code == 200 and again.get('previous_kept'), 'old index is kept before a rebuild (AIR-06)')
    code, back = call(staff, 'POST', '/staff/index/restore', {})
    ok(code == 200 and back['index_version'] == first_version and back['restored'] > 0
       and call(shopper, 'POST', '/staff/index/restore', {})[0] == 403, 'staff can restore the previous index')

    # advisor + compare (extra feature); CLUTCH_LLM=0 keeps the test offline: the rule-based picks answer
    os.environ['CLUTCH_LLM'] = '0'
    _, adv = call(shopper, 'POST', '/advise', {'need': 'hau ve san ngoai troi tam 2 trieu'})
    cand = {c['id'] for c in adv['candidates']}
    ok(adv['source'] == 'rules' and adv['picks'] and all(p['id'] in cand for p in adv['picks'])
       and all(c['kind'] == 'SHOE' for c in adv['candidates']), 'advisor picks come from its shoe candidates')
    code, cmp_ = call(shopper, 'GET', '/compare?ids=%d,%d' % (shoes[0]['id'], shoes[1]['id']))
    ok(code == 200 and [d['id'] for d in cmp_['items']] == [shoes[0]['id'], shoes[1]['id']]
       and call(shopper, 'GET', '/compare?ids=1,2,3,4,5')[0] == 400, 'compare returns the chosen shoes, at most 4')

    # stock race: 4 buyers, 1 pair left
    left_sku = shoe['skus'][1]['id']
    cur = call(staff, 'GET', '/products/%d' % shoes[0]['id'])[1]['skus'][1]
    call(staff, 'PATCH', '/staff/skus/%d/quantity' % left_sku, {'delta': -4, 'reason': 'Con 1 doi', 'version': cur['version']})

    def race(i):
        op = client()
        _, c = call(op, 'POST', '/cart/items', {'sku_id': left_sku, 'quantity': 1})
        return call(op, 'POST', '/orders', {'request_id': 'race-req-%04d' % i, 'delivery': delivery, 'accepted_total': c['total']})[0]

    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(race, range(4)))
    ok(results.count(200) == 1 and results.count(409) == 3, 'only one of four concurrent orders gets the last pair')
    ok(raw.execute('SELECT available_quantity FROM sku WHERE sku_id=?', (left_sku,)).fetchone()[0] == 0, 'stock ends at zero')
    # brand/colour filters (FR-03) and the tracking limit (UC-09 A4) go last: the limit blocks this client
    b = shoes[0]['brand']
    _, r = call(shopper, 'POST', '/search', {'query': '', 'filters': {'brand': b, 'kind': 'SHOE'}})
    ok(r['items'] and all(i['brand'] == b for i in r['items']), 'brand filter keeps one brand')
    _, r = call(shopper, 'POST', '/search', {'query': 'giay', 'filters': {'brand': b, 'kind': 'SHOE'}})
    ok(all(i['brand'] == b for i in r['items']), 'brand filter also applies to label search')
    ok(any(techlog.LOG_DIR.glob('tech-*.log')) and 'query' not in next(techlog.LOG_DIR.glob('tech-*.log')).read_text(), 'search calls write a technical log line (FAI-08)')
    app.track_fails.clear()                        # the wrong-phone check above already counted one failure
    codes = [call(shopper, 'POST', '/orders/track', {'code': 'CL-NOPE%02d' % i, 'phone': '0900000000'})[0] for i in range(6)]
    ok(codes[:5] == [404] * 5 and codes[5] == 429, 'too many failed lookups are refused for a while')
    # AI time limit (NAI-02): an encoder slower than the limit gives TEMPORARY_ERROR at once, not a hang
    import time as _t
    from clutch import image_search
    enc = image_search.get_encoder()
    slow, real = (lambda imgs: (_t.sleep(1.5), real(imgs))[1]), enc.encode
    enc.encode, service_mod.IMAGE_TIMEOUT = slow, 0.3
    t0 = _t.perf_counter()
    _, r = call(client(), 'POST', '/search/image', {'image': photo(target['image_url'])})
    ok(r['status'] == 'TEMPORARY_ERROR' and r.get('error') == 'TIMEOUT' and _t.perf_counter() - t0 < 1.2,
       'a slow image model is cut off by the time limit')
    enc.encode, service_mod.IMAGE_TIMEOUT = real, 10
    # rate limit of AI routes (Table 3.11): the advisor (NIM quota) allows 10 calls per client and minute
    app.rate_calls.clear()
    codes = [call(client(), 'POST', '/advise', {'need': 'giay cho hau ve'})[0] for _ in range(11)]
    ok(codes[:10] == [200] * 10 and codes[10] == 429, 'too many AI calls from one client are refused for a minute')
    raw.close()
    httpd.shutdown()

print('PASS %d checks:' % len(checks))
for c in checks:
    print(' -', c)
