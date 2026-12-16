"""Controller layer: HTTP routes. Each endpoint authenticates the caller and calls one Service operation.

REST/JSON API (all under /api):
  GET  /products?kind=SHOE|ACCESSORY       GET /products/<id>
  POST /search {query, mode, filters, method?}  GET /search/status      POST /search/image {image: base64 JPEG/PNG/WebP, filters}
  POST /search/voice {audio: base64 16-bit WAV} -> transcript to confirm (UC-05.2)
  GET  /cart   POST /cart/items {sku_id, quantity}   PUT /cart/items {sku_id, quantity}
  POST /orders {request_id, delivery, accepted_total}  POST /orders/track {code, phone}   GET /orders/mine
  POST /auth/register  POST /auth/login  POST /auth/staff-login  POST /auth/logout  GET /auth/me
  Staff: GET /staff/products  GET /staff/history  PATCH /staff/products/<id>/description
         PATCH /staff/skus/<id>/price  PATCH /staff/skus/<id>/quantity
         GET /staff/index/images  POST /staff/index  POST /staff/index/restore
  Extra (outside the 18 UCs): POST /advise {need}   GET /compare?ids=1,2,3
"""
import base64
import binascii
import json
import os
import mimetypes
import re
import secrets
import threading
import time
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from .advisor import AdvisorService
from . import techlog
from .model import DomainError
from .text_search import TextSearchEngine
from .service import (AuthService, CartService, CatalogInventoryService, CatalogService, IndexService,
                      OrderService, SearchService)

STATIC = Path(__file__).resolve().parent.parent / 'static'
SESSION_IDLE = 30 * 60
MAX_BODY = 64_000
MAX_IMAGE_BODY = 7_200_000      # a 5 MB photo in base64
TRACK_LIMIT, TRACK_WINDOW = 5, 10 * 60   # UC-09 A4: at most 5 failed lookups per client in 10 minutes
# Table 3.11 "rate limiting": AI calls per client and minute (the advisor also spends the NIM quota)
RATE_LIMITS = {'/api/search/image': 20, '/api/search/voice': 20, '/api/advise': 10}
RATE_WINDOW = 60
LOGGED = ('/api/search', '/api/search/voice', '/api/search/image', '/api/advise')


class App:
    """Builds the services once and keeps the login sessions (in memory, prototype only)."""

    def __init__(self, db, load_ai=True):
        self.text_engine = TextSearchEngine(load_model=load_ai and os.environ.get('CLUTCH_AI', '1') != '0')
        self.auth, self.catalog = AuthService(db), CatalogService(db)
        self.search = SearchService(db, self.text_engine)
        self.cart, self.orders = CartService(db), OrderService(db)
        self.staff, self.index = CatalogInventoryService(db), IndexService(db)
        self.advisor = AdvisorService(db, self.search)
        self.sessions = {}
        self.track_fails = {}               # client address -> times of failed order lookups
        self.rate_calls, self._rate_lock = {}, threading.Lock()   # (client, AI route) -> recent call times

    def track_allowed(self, who):
        now = time.time()
        fails = [t for t in self.track_fails.get(who, []) if now - t < TRACK_WINDOW]
        self.track_fails[who] = fails
        return len(fails) < TRACK_LIMIT

    def rate_allowed(self, who, path):
        """Sliding one-minute window per client and AI route; True when this call may go on."""
        limit = RATE_LIMITS.get(path)
        if not limit:
            return True
        now, key = time.time(), (who, path)
        with self._rate_lock:
            calls = [t for t in self.rate_calls.get(key, []) if now - t < RATE_WINDOW]
            ok = len(calls) < limit
            if ok:
                calls.append(now)
            self.rate_calls[key] = calls
            if len(self.rate_calls) > 5000:             # forget idle clients
                self.rate_calls = {k: v for k, v in self.rate_calls.items() if v and now - v[-1] < RATE_WINDOW}
        return ok

    def new_session(self, user):
        token = secrets.token_urlsafe(32)
        self.sessions[token] = {'user': user, 'seen': time.time()}
        return token

    def user_for(self, token):
        s = self.sessions.get(token or '')
        if not s or time.time() - s['seen'] > SESSION_IDLE:
            self.sessions.pop(token or '', None)
            return None
        s['seen'] = time.time()
        return s['user']


def make_handler(app):
    routes = []

    def route(method, pattern):
        def deco(fn):
            routes.append((method, re.compile('^' + pattern + '$'), fn))
            return fn
        return deco

    def need_staff(h):
        u = h.user
        if not u or u['role'] != 'staff':
            raise DomainError('FORBIDDEN', 'Staff login required.', 403)
        return u

    # ---------------- catalogue and search
    @route('GET', '/api/products')
    def products(h, q, body):
        return app.catalog.list(q.get('kind'))

    @route('GET', r'/api/products/(\d+)')
    def product(h, q, body, pid):
        return app.catalog.detail(int(pid))

    @route('POST', '/api/search')
    def search(h, q, body):
        mode = body.get('mode', 'keyword')
        if mode not in ('keyword', 'voice'):
            raise DomainError('INVALID_INPUT', 'Invalid search mode.')
        return app.search.search_text(str(body.get('query', '')), body.get('filters'), mode, body.get('method'))

    @route('POST', '/api/advise')
    def advise(h, q, body):
        ctx = body.get('context')
        return app.advisor.advise(body.get('need'), context=ctx if isinstance(ctx, list) else None)

    @route('GET', '/api/advise/status')
    def advise_status(h, q, body):
        return app.advisor.status()

    @route('GET', '/api/compare')
    def compare(h, q, body):
        try:
            ids = [int(x) for x in str(q.get('ids') or '').split(',') if x.strip()]
        except ValueError:
            raise DomainError('INVALID_INPUT', 'Invalid product ids.')
        return app.advisor.compare(ids)

    @route('GET', '/api/search/status')
    def search_status(h, q, body):
        return app.text_engine.status()

    @route('POST', '/api/search/voice')
    def search_voice(h, q, body):
        try:
            raw = base64.b64decode(str(body.get('audio') or '').split(',', 1)[-1], validate=True)
        except (ValueError, binascii.Error):
            raise DomainError('INVALID_INPUT', 'The recording could not be read.')
        return app.search.transcribe(raw)

    @route('POST', '/api/search/image')
    def search_image(h, q, body):
        data = str(body.get('image') or '')
        if data.startswith('data:'):
            data = data.split(',', 1)[-1]
        try:
            raw = base64.b64decode(data, validate=True)
        except (ValueError, binascii.Error):
            raise DomainError('INVALID_INPUT', 'The image could not be read.')
        return app.search.search_image(raw, body.get('filters'))

    # ---------------- cart and order
    @route('GET', '/api/cart')
    def cart(h, q, body):
        return app.cart.view(h.cart_ref, h.customer_id)

    @route('POST', '/api/cart/items')
    def cart_add(h, q, body):
        return app.cart.set_item(h.cart_ref, h.customer_id, body.get('sku_id'), body.get('quantity'), add=True)

    @route('PUT', '/api/cart/items')
    def cart_set(h, q, body):
        return app.cart.set_item(h.cart_ref, h.customer_id, body.get('sku_id'), body.get('quantity'), add=False)

    @route('POST', '/api/orders')
    def place_order(h, q, body):
        return app.orders.place_order(h.cart_ref, h.customer_id, body.get('request_id'), body.get('delivery'),
                                      body.get('accepted_total'))

    @route('POST', '/api/orders/track')
    def track(h, q, body):
        # code and phone come in the body, never in the URL (UC-09); repeated wrong lookups are limited (A4)
        who = h.client_address[0]
        if not app.track_allowed(who):
            raise DomainError('TOO_MANY_ATTEMPTS', 'Too many lookups. Please wait a few minutes and try again.', 429)
        try:
            return app.orders.track(str(body.get('code') or ''), str(body.get('phone') or ''))
        except DomainError as e:
            if e.code == 'NOT_FOUND':
                app.track_fails.setdefault(who, []).append(time.time())
            raise

    @route('GET', '/api/orders/mine')
    def my_orders(h, q, body):
        if not h.customer_id:
            raise DomainError('AUTH_REQUIRED', 'Please log in.', 401)
        return app.orders.my_orders(h.customer_id)

    # ---------------- accounts
    @route('GET', '/api/auth/me')
    def me(h, q, body):
        return {'user': h.user}

    @route('POST', '/api/auth/register')
    def register(h, q, body):
        user = app.auth.register(str(body.get('login', '')), str(body.get('password', '')), str(body.get('name', '')),
                                 str(body.get('phone', '')), body.get('email'))
        h.set_cookie('session', app.new_session(user))
        return {'user': user}

    @route('POST', '/api/auth/login')
    def login(h, q, body):
        user = app.auth.login(str(body.get('login', '')), str(body.get('password', '')), 'customer')
        h.set_cookie('session', app.new_session(user))
        return {'user': user}

    @route('POST', '/api/auth/staff-login')
    def staff_login(h, q, body):
        user = app.auth.login(str(body.get('login', '')), str(body.get('password', '')), 'staff')
        h.set_cookie('session', app.new_session(user))
        return {'user': user}

    @route('POST', '/api/auth/logout')
    def logout(h, q, body):
        app.sessions.pop(h.cookie('session') or '', None)
        h.set_cookie('session', '', expire=True)
        return {'ok': True}

    # ---------------- staff
    @route('GET', '/api/staff/products')
    def staff_products(h, q, body):
        need_staff(h)
        return app.staff.list()

    @route('GET', '/api/staff/history')
    def staff_history(h, q, body):
        need_staff(h)
        return app.staff.history()

    @route('PATCH', r'/api/staff/products/(\d+)/description')
    def change_description(h, q, body, pid):
        u = need_staff(h)
        return app.staff.change_description(u['id'], pid, body.get('description'), body.get('updated_at'))

    @route('PATCH', r'/api/staff/skus/(\d+)/price')
    def change_price(h, q, body, sid):
        u = need_staff(h)
        return app.staff.change_price(u['id'], sid, body.get('price'), body.get('version'))

    @route('PATCH', r'/api/staff/skus/(\d+)/quantity')
    def change_quantity(h, q, body, sid):
        u = need_staff(h)
        return app.staff.adjust_quantity(u['id'], sid, body.get('delta'), body.get('reason'), body.get('version'))

    @route('GET', '/api/staff/index/images')
    def index_images(h, q, body):
        need_staff(h)
        return app.index.images()

    @route('POST', '/api/staff/index')
    def index_rebuild(h, q, body):
        need_staff(h)
        return app.index.rebuild()

    @route('POST', '/api/staff/index/restore')
    def index_restore(h, q, body):
        need_staff(h)
        return app.index.restore()

    class Handler(BaseHTTPRequestHandler):
        server_version = 'Clutch/2.0'

        def log_message(self, fmt, *args):  # keep the console quiet; no request bodies are logged
            pass

        def cookie(self, name):
            c = SimpleCookie()
            c.load(self.headers.get('Cookie', ''))
            return c[name].value if name in c else None

        def set_cookie(self, name, value, expire=False):
            attrs = '; HttpOnly; SameSite=Lax; Path=/' + ('; Max-Age=0' if expire else '')
            self._cookies.append(f'{name}={value}{attrs}')

        def _prepare(self):
            self._cookies = []
            self.user = app.user_for(self.cookie('session'))
            self.customer_id = self.user['id'] if self.user and self.user['role'] == 'customer' else None
            self.cart_ref = self.cookie('cart')
            if not self.cart_ref or not re.fullmatch(r'[\w-]{16,64}', self.cart_ref):
                self.cart_ref = secrets.token_urlsafe(24)
                self.set_cookie('cart', self.cart_ref)

        def _send(self, status, payload):
            self._status, self._code = status, (payload.get('code') if status >= 400 and isinstance(payload, dict) else None)
            if isinstance(payload, dict) and status == 200:
                self._versions = {k: payload.get(k) for k in ('model_version', 'index_version', 'label_reader', 'engine', 'source', 'model')
                                  if isinstance(payload.get(k), str)}
            data = json.dumps(payload, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Cache-Control', 'no-store')
            for ck in self._cookies:
                self.send_header('Set-Cookie', ck)
            self.end_headers()
            self.wfile.write(data)

        def _static(self, path):
            rel = 'index.html' if path in ('/', '') else path.lstrip('/')
            f = (STATIC / rel).resolve()
            if STATIC not in f.parents or not f.is_file():
                f = STATIC / 'index.html'      # single-page app fallback
            data = f.read_bytes()
            self.send_response(200)
            ctype = mimetypes.guess_type(str(f))[0] or 'application/octet-stream'
            self.send_header('Content-Type', ctype + ('; charset=utf-8' if ctype.startswith('text') or ctype.endswith('javascript') else ''))
            self.send_header('Cache-Control', 'no-cache')
            self.end_headers()
            self.wfile.write(data)

        def _dispatch(self, method):
            url = urlparse(self.path)
            if not url.path.startswith('/api/'):
                if method != 'GET':
                    return self.send_error(405)
                return self._static(url.path)
            self._prepare()
            t0, self._versions = time.perf_counter(), {}
            try:
                return self._handle(method, url)
            finally:
                if url.path in LOGGED:
                    techlog.write(url.path, getattr(self, '_status', 0), (time.perf_counter() - t0) * 1000,
                                  getattr(self, '_code', None), **self._versions)

        def _handle(self, method, url):
            try:
                body = {}
                if method in ('POST', 'PUT', 'PATCH'):
                    n = int(self.headers.get('Content-Length') or 0)
                    limit = MAX_IMAGE_BODY if url.path in ('/api/search/image', '/api/search/voice') else MAX_BODY
                    if n > limit:
                        raise DomainError('INVALID_INPUT', 'Request body is too large.', 413)
                    body = json.loads(self.rfile.read(n) or b'{}')
                    if not isinstance(body, dict):
                        raise DomainError('INVALID_INPUT', 'Invalid data.')
                if method == 'POST' and not app.rate_allowed(self.client_address[0], url.path):
                    raise DomainError('TOO_MANY_REQUESTS', 'Too many searches in a short time. Please wait a minute.', 429)
                query = {k: v[0] for k, v in parse_qs(url.query).items()}
                for m, pattern, fn in routes:
                    match = pattern.match(url.path)
                    if m == method and match:
                        return self._send(200, fn(self, query, body, *match.groups()))
                raise DomainError('NOT_FOUND', 'Path not found.', 404)
            except DomainError as e:
                self._send(e.status, e.to_dict())
            except json.JSONDecodeError:
                self._send(400, {'error': 'Invalid JSON.', 'code': 'INVALID_INPUT'})
            except Exception:  # never leak internals (NFR / Table 5.7)
                self._send(500, {'error': 'Temporary system error. Please try again.', 'code': 'TEMPORARY_ERROR'})

        def do_GET(self):
            self._dispatch('GET')

        def do_POST(self):
            self._dispatch('POST')

        def do_PUT(self):
            self._dispatch('PUT')

        def do_PATCH(self):
            self._dispatch('PATCH')

    return Handler
