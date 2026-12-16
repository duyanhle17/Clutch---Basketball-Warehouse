"""Service layer (Chapter 5): rules that need several objects, a transaction or an AI step."""
import re
import secrets
import os
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor, TimeoutError as AITimeout
from pathlib import Path

from .speech import SpeechError, get_recognizer, read_wav
from .image_search import LOW_RELEVANCE, ImageError, get_encoder, load_image
from .model import DomainError, User, Customer
from .text_search import QueryService, TextSearchEngine, colour_tokens
from .repository import (CartRepository, ChangeLogRepository, EmbeddingRepository, InventoryRepository,
                         OrderRepository, ProductRepository, UserRepository)

STATIC_DIR = Path(__file__).resolve().parent.parent / 'static'


def now():
    return time.strftime('%Y-%m-%d %H:%M:%S')


def normalize(text):
    """QueryService.normalize(): lower case, strip Vietnamese diacritics (đ -> d), collapse spaces."""
    text = (text or '').replace('đ', 'd').replace('Đ', 'D')
    text = unicodedata.normalize('NFD', text)
    text = ''.join(ch for ch in text if unicodedata.category(ch) != 'Mn')
    return re.sub(r'\s+', ' ', re.sub(r'[^\w\s-]', ' ', text.lower())).strip()


def as_int(value, field, message):
    try:
        if isinstance(value, bool):
            raise ValueError
        n = int(value)
        if str(value).strip() not in (str(n), str(n) + '.0'):
            raise ValueError
        return n
    except (TypeError, ValueError):
        raise DomainError('VALIDATION_FAILED', message, field=field)


class AuthService:
    def __init__(self, db):
        self.db, self.users = db, UserRepository()

    def register(self, login_name, raw_password, full_name, phone, email=None):
        login_name, full_name, phone = login_name.strip().lower(), full_name.strip(), phone.strip()
        Customer.validate_registration(login_name, raw_password, full_name, phone)
        with self.db.transaction() as c:
            if self.users.find_by_login(c, login_name):
                raise DomainError('DUPLICATE', 'This username is already taken.', field='login')
            if self.users.phone_taken(c, phone):
                raise DomainError('DUPLICATE', 'This phone number is already registered.', field='phone')
            self.users.insert_customer(c, login_name, User.hash_password(raw_password), full_name, phone,
                                       (email or '').strip() or None, now())
        return self.login(login_name, raw_password)

    def login(self, login_name, raw_password, role=None):
        with self.db.read() as c:
            user = self.users.find_by_login(c, (login_name or '').strip().lower())
        if not user or not user.authenticate(raw_password or ''):
            raise DomainError('AUTH_FAILED', 'Wrong username or password.', 401)
        if role and user.ROLE != role:
            raise DomainError('FORBIDDEN', 'This account cannot access the staff area.', 403)
        if user.ROLE == 'staff' and not user.can_edit():
            raise DomainError('FORBIDDEN', 'This staff account is disabled.', 403)
        return user.to_public()


class CatalogService:
    def __init__(self, db):
        self.db, self.products = db, ProductRepository()

    def list(self, kind=None):
        with self.db.read() as c:
            items = self.products.find_all(c)
        return [p.to_dict(with_skus=False) for p in items if not kind or p.KIND == kind]

    def detail(self, product_id):
        with self.db.read() as c:
            p = self.products.find_by_id(c, product_id)
        if not p or not p.is_on_sale():
            raise DomainError('NOT_FOUND', 'This product is no longer published.', 404)
        return p.to_dict()


# Time limits of the AI steps (NAI-02, Table 3.10). The first call also loads the model, so the
# limits are generous; a call that runs over still finishes in the background (the model stays loaded)
# but the customer gets NEEDS_TEXT / TEMPORARY_ERROR at once instead of waiting.
VOICE_TIMEOUT = float(os.environ.get('CLUTCH_VOICE_TIMEOUT', '20'))
IMAGE_TIMEOUT = float(os.environ.get('CLUTCH_IMAGE_TIMEOUT', '10'))
_AI_POOL = ThreadPoolExecutor(max_workers=2, thread_name_prefix='ai')


def with_time_limit(fn, seconds):
    """fn() or AITimeout after `seconds`."""
    return _AI_POOL.submit(fn).result(timeout=seconds)


class SearchService:
    """Search Service + Ranking Service: retrieve candidates, then filter by the current catalogue."""

    def __init__(self, db, text_engine=None):
        self.db, self.products, self.embeddings = db, ProductRepository(), EmbeddingRepository()
        self.text_engine = text_engine or TextSearchEngine(load_model=False)
        self.default_method = 'hybrid'

    @staticmethod
    def _filters(f):
        f = f or {}
        out = {'kind': f.get('kind') or None, 'brand': normalize(f.get('brand')) or None,
               'size': (str(f.get('size')).strip() or None) if f.get('size') else None,
               'max_price': int(f['max_price']) if str(f.get('max_price') or '').isdigit() else None,
               'in_stock': bool(f.get('in_stock')),
               'colour': (colour_tokens([str(f.get('colour'))]) or {None}).pop() if f.get('colour') else None}
        if out['kind'] not in (None, 'SHOE', 'ACCESSORY'):
            raise DomainError('INVALID_INPUT', 'Invalid product kind filter.')
        return out

    @staticmethod
    def _matching_skus(p, f):
        return [s for s in p.skus if (not f['size'] or s.size == f['size'])
                and (not f.get('colour') or f['colour'] in colour_tokens([s.color]))
                and (not f['max_price'] or s.current_price <= f['max_price'])
                and (not f['in_stock'] or s.available_quantity > 0)]

    def _rank(self, products, scores, f, limit=24):
        """RankingService.rank(): hard filters on current data, one result per product, sort by score."""
        result = []
        for p in products:
            if f['kind'] and p.KIND != f['kind']:
                continue
            if f['brand'] and normalize(p.brand) != f['brand']:
                continue
            skus = self._matching_skus(p, f)
            if not skus:
                continue
            d = p.to_dict(with_skus=False)
            d['matching_sku_ids'] = [s.sku_id for s in skus]
            d['matching_colours'] = list(dict.fromkeys(s.color for s in skus))
            d['score'] = round(scores[p.product_id], 4)
            result.append(d)
        result.sort(key=lambda d: (-d['score'], d['id']))
        return result[:limit]

    # label -> weight: the model and the price matter most, then brand, then colour, size and cut
    LABEL_WEIGHTS = {'model': 5, 'price': 4, 'brand': 3, 'colour': 2, 'size': 2, 'cut': 2, 'court': 1}
    CORE_LABELS = ('model', 'price')
    LABEL_NAMES = {'model': 'model', 'price': 'price', 'brand': 'brand', 'colour': 'colour', 'size': 'size',
                   'cut': 'cut', 'court': 'court'}

    @staticmethod
    def _size_fit(skus, want):
        """1 = the size is in stock, 0.5 = half a size away is in stock (still wearable), 0 = no."""
        if any(s.size == want and s.available_quantity > 0 for s in skus):
            return 1.0
        try:
            w = float(want)
            if any(abs(float(s.size) - w) <= 0.5 and s.available_quantity > 0 for s in skus):
                return 0.5
        except ValueError:
            pass
        return 0.0

    def _labels(self, q):
        labels = []
        if q.model_asked:
            labels.append('model')
        if q.max_price or q.min_price:
            labels.append('price')
        for name in ('brand', 'cut', 'court', 'size'):
            if getattr(q, name):
                labels.append(name)
        if q.colours:
            labels.append('colour')
        return labels

    def _check(self, label, q, p, colour, skus):
        if label == 'model':
            return 1.0 if p.product_id in q.model_ids else 0.0
        if label == 'brand':
            return 1.0 if p.brand == q.brand else 0.0
        if label == 'cut':
            return 1.0 if getattr(p, 'cut', None) == q.cut else 0.0
        if label == 'court':
            return 1.0 if getattr(p, 'court_type', None) in (q.court, 'BOTH') else 0.0
        if label == 'colour':
            return 1.0 if colour_tokens([colour]) & set(q.colours) else 0.0
        if label == 'size':
            return self._size_fit(skus, q.size)
        if label == 'price':
            prices = [s.current_price for s in skus]
            ok = (not q.max_price or min(prices) <= q.max_price) and (not q.min_price or max(prices) >= q.min_price)
            return 1.0 if ok else 0.0
        return 0.0

    def search_text(self, query, filters=None, mode='keyword', method=None):
        """UC-05.1: query -> labels (Query Service) -> label matching per product-colourway.

        Matching rule for n labels read from the query (kind = shoe/accessory is always a hard filter):
          n = 1 or 2  every label must match
          n >= 3      at least n - 1 labels must match (one may miss), but the missing one is never
                      the model or the price: those two have priority and always have to match
        Cards are ranked by the weighted labels they match (model > price > brand > colour = size = cut),
        a size half a step away counts half. Words that are not labels ("êm", "nhẹ") go to the text
        retriever (keyword / TF-IDF / embedding), which ranks when there is no label and breaks ties otherwise.
        """
        if len(query or '') > 200:
            raise DomainError('INVALID_INPUT', 'Query is too long.')
        method = method or self.default_method
        if method not in ('keyword', 'tfidf', 'semantic', 'hybrid'):
            raise DomainError('INVALID_INPUT', 'Unknown search method.')
        t0 = time.perf_counter()
        with self.db.read() as c:
            products = self.products.find_all(c)
        self.text_engine.ensure_index(products)
        q, reader = self.text_engine.understand(query or '')
        return self.search_labels(q, filters, mode, method, query, reader, products, t0)

    def search_labels(self, q, filters=None, mode='keyword', method='hybrid', query='', reader='labels',
                      products=None, t0=None):
        """Label matching shared by text search and "photo -> labels" search (a ParsedQuery in, cards out)."""
        t0 = t0 or time.perf_counter()
        f = self._filters(filters)
        if products is None:
            with self.db.read() as c:
                products = self.products.find_all(c)
            self.text_engine.ensure_index(products)
        labels = self._labels(q)
        need = len(labels) if len(labels) <= 2 else len(labels) - 1
        free = q.free_text
        scores, engine = self.text_engine.score(free, method, query)
        if free and labels and not any(scores.values()):
            free, engine = '', engine + ' (extra words ignored: no match)'
        kind = f['kind'] or q.kind
        cards = []
        for p in products:
            if kind and p.KIND != kind:
                continue
            if f['brand'] and normalize(p.brand) != f['brand']:
                continue                                    # explicit brand filter (FR-03) is a hard filter
            if q.acc_type and getattr(p, 'accessory_type', None) != q.acc_type:
                continue
            text = scores.get(p.product_id, 0.0) if free else 0.0
            if free and not labels and text <= 0:
                continue                                    # no label and the retriever found nothing
            for colour in dict.fromkeys(s.color for s in p.skus):
                skus = self._matching_skus(p, {**f, 'size': f['size'], 'max_price': f['max_price']})
                skus = [s for s in skus if s.color == colour]
                if not skus:
                    continue                                # the customer's own filters exclude it
                values = {lab: self._check(lab, q, p, colour, skus) for lab in labels}
                matched = [lab for lab, v in values.items() if v > 0]
                if len(matched) < need or any(values[lab] == 0 for lab in self.CORE_LABELS if lab in values):
                    continue
                weight = sum(self.LABEL_WEIGHTS[lab] * v for lab, v in values.items())
                cards.append({'id': p.product_id, 'color': colour, 'matched': matched,
                              'missed': [lab for lab in labels if lab not in matched],
                              'near_size': values.get('size') == 0.5,
                              'score': round(weight + text, 4), '_sort': (len(matched), weight, text)})
        cards.sort(key=lambda c: (tuple(-x for x in c['_sort']), c['id']))
        cards = cards[:150]
        by_id = {p.product_id: p for p in products}
        items, seen = [], {}
        for c in cards:
            c.pop('_sort')
            if c['id'] not in seen:
                d = by_id[c['id']].to_dict(with_skus=False)
                d['matching_colours'], d['score'] = [], c['score']
                seen[c['id']] = d
                items.append(d)
            seen[c['id']]['matching_colours'].append(c['color'])
        ms = round((time.perf_counter() - t0) * 1000, 1)
        out = {'status': 'OK' if cards else 'EMPTY', 'mode': mode, 'query': query, 'items': items, 'cards': cards,
               'labels': labels, 'need': need, 'engine': engine if (free or not labels) else 'labels',
               'understood': q.understood(), 'label_reader': reader, 'free_text': free, 'took_ms': ms}
        if not cards and len(labels) >= 2:
            out['message'] = (f'No product matches {"all" if need == len(labels) else f"at least {need} of the"} '
                              f'{len(labels)} conditions you gave.')
        return out

    def transcribe(self, data, model=None):
        """UC-05.2 step 1: recording -> transcript for the customer to edit. Never searches by itself."""
        try:
            samples = read_wav(data)
        except SpeechError as e:
            raise DomainError(e.code, e.message)
        rec = get_recognizer(model)
        with self.db.read() as c:
            products = self.products.find_all(c)
        sig = tuple((p.product_id, p.name) for p in products)
        if getattr(rec, '_vocab_sig', None) != sig:     # shop words as Whisper prompt (WER 0.42 -> 0.29)
            rec.set_vocabulary(products)
            rec._vocab_sig = sig
        try:
            text, ms = with_time_limit(lambda: rec.transcribe(samples), VOICE_TIMEOUT)
        except AITimeout:
            return {'status': 'NEEDS_TEXT', 'transcript': '', 'model': rec.name, 'error': 'TIMEOUT',
                    'message': 'Speech recognition took too long. Please type your search.'}
        except Exception:
            return {'status': 'TEMPORARY_ERROR', 'transcript': '', 'model': rec.name,
                    'message': 'Speech recognition is not available right now. Please type your search.'}
        if not text:
            return {'status': 'NEEDS_TEXT', 'transcript': '', 'model': rec.name, 'took_ms': round(ms),
                    'message': 'No speech was recognised. Please try again or type your search.'}
        return {'status': 'OK', 'transcript': text, 'model': rec.name, 'took_ms': round(ms),
                'seconds': round(len(samples) / 16000, 1)}

    def search_image(self, data, filters=None, k=12, encoder=None):
        """UC-05.3: photo -> checks -> encoder (same model_version as the index) -> cosine -> top-k
        product-colourways, re-read from the current catalogue and filtered like text search."""
        t0 = time.perf_counter()
        f = self._filters(filters)
        enc = get_encoder(encoder)
        try:
            img = load_image(data)
        except ImageError as e:
            raise DomainError(e.code, e.message)
        with self.db.read() as c:
            index = self.embeddings.find_index(c, enc.version)
        if not index:
            return {'status': 'NEEDS_TEXT', 'mode': 'image', 'items': [], 'cards': [], 'model_version': enc.version,
                    'message': 'The image index has not been built yet. Staff need to build it; please search by text for now.'}
        try:
            q = with_time_limit(lambda: enc.encode([img])[0], IMAGE_TIMEOUT)
        except AITimeout:
            return {'status': 'TEMPORARY_ERROR', 'mode': 'image', 'items': [], 'cards': [], 'error': 'TIMEOUT',
                    'message': 'Image search took too long. Please try again or search by text.'}
        except Exception:
            return {'status': 'TEMPORARY_ERROR', 'mode': 'image', 'items': [], 'cards': [],
                    'message': 'The image model is not available right now. Please search by text.'}
        if any(len(v) != len(q) for _i, _p, _o, v in index):
            raise DomainError('INDEX_MISMATCH', 'The image index was built with another encoder. Staff need to rebuild it.')
        best = {}                                       # (product, photo order) -> best cosine
        for _image_id, pid, order, v in index:
            s = sum(x * y for x, y in zip(q, v))
            if s > best.get((pid, order), -2):
                best[(pid, order)] = s
        with self.db.read() as c:
            products = {p.product_id: p for p in self.products.find_current(c, list({pid for pid, _o in best}))}
        cards = []
        for (pid, order), s in sorted(best.items(), key=lambda kv: -kv[1]):
            p = products.get(pid)
            if not p or (f['kind'] and p.KIND != f['kind']):
                continue                                # not on sale any more, or filtered out
            colours = list(dict.fromkeys(x.color for x in p.skus))
            colour = colours[order] if order < len(colours) else colours[0]
            if not [x for x in self._matching_skus(p, f) if x.color == colour]:
                continue
            if any(c['id'] == pid and c['color'] == colour for c in cards):
                continue                                # several photos of one colourway: keep the best
            cards.append({'id': pid, 'color': colour, 'score': round(s, 4), 'matched': [], 'missed': [], 'near_size': False})
            if len(cards) >= k:
                break
        items, seen = [], set()
        for c in cards:
            if c['id'] not in seen:
                seen.add(c['id'])
                d = products[c['id']].to_dict(with_skus=False)
                d['score'] = c['score']
                items.append(d)
        status = 'EMPTY' if not cards else ('OK' if cards[0]['score'] >= LOW_RELEVANCE.get(enc.name, 0.5) else 'LOW_RELEVANCE')
        return {'status': status, 'mode': 'image', 'items': items, 'cards': cards, 'model_version': enc.version,
                'took_ms': round((time.perf_counter() - t0) * 1000, 1)}


class CartService:
    def __init__(self, db):
        self.db, self.carts, self.inventory = db, CartRepository(), InventoryRepository()

    def view(self, session_ref, customer_id=None):
        with self.db.read() as c:
            cart_id = CartRepository().find_id(c, session_ref, customer_id)
            lines = self.carts.load_items(c, cart_id) if cart_id else []
        for ln in lines:
            ln['subtotal'] = ln['current_price'] * ln['quantity']
            ln['available'] = ln['sale_status'] == 'ON_SALE' and ln['available_quantity'] >= ln['quantity']
        return {'lines': lines, 'total': sum(l['subtotal'] for l in lines), 'count': sum(l['quantity'] for l in lines)}

    def set_item(self, session_ref, customer_id, sku_id, quantity, add=False):
        sku_id = as_int(sku_id, 'sku', 'Please choose a colour and a size.')
        quantity = as_int(quantity, 'quantity', 'Quantity must be a whole number.')
        with self.db.transaction() as c:
            sku = self.inventory.lock_skus(c, [sku_id]).get(sku_id)
            if not sku or sku['sale_status'] != 'ON_SALE':
                raise DomainError('NOT_ON_SALE', 'This SKU is no longer on sale.', 409)
            cart_id = self.carts.find_or_create(c, session_ref, customer_id, now())
            total = self.carts.quantity_of(c, cart_id, sku_id) + quantity if add else quantity
            if add and quantity < 1:
                raise DomainError('VALIDATION_FAILED', 'Quantity must be greater than 0.', field='quantity')
            if total > sku['available_quantity']:
                raise DomainError('INSUFFICIENT_STOCK', f"Only {sku['available_quantity']} left for this option.",
                                  409, field='quantity')
            self.carts.set_quantity(c, cart_id, sku_id, total, now())     # BR-02: holds no stock
        return self.view(session_ref, customer_id)


class OrderService:
    def __init__(self, db):
        self.db = db
        self.orders, self.carts, self.inventory = OrderRepository(), CartRepository(), InventoryRepository()

    @staticmethod
    def _delivery(d):
        name, phone, address = (str(d.get(k, '')).strip() for k in ('name', 'phone', 'address'))
        if not name or len(name) > 100:
            raise DomainError('VALIDATION_FAILED', "Please enter the recipient's name.", field='name')
        if not phone.isdigit() or not (9 <= len(phone) <= 15):
            raise DomainError('VALIDATION_FAILED', 'Phone number must have 9 to 15 digits.', field='phone')
        if not (5 <= len(address) <= 300):
            raise DomainError('VALIDATION_FAILED', 'Delivery address must have 5 to 300 characters.', field='address')
        return {'name': name, 'phone': phone, 'address': address}

    def place_order(self, session_ref, customer_id, request_id, delivery, accepted_total):
        request_id = str(request_id or '')
        if not (8 <= len(request_id) <= 64):
            raise DomainError('VALIDATION_FAILED', 'Missing order request id.')
        delivery = self._delivery(delivery or {})
        accepted_total = as_int(accepted_total, 'total', 'Invalid total.')
        with self.db.transaction() as c:                                  # one transaction (BR-03)
            existing = self.orders.find_by_request_id(c, request_id)       # BR-05
            if existing:
                return {'order_code': existing['order_code'], 'total': existing['total_amount'], 'repeated': True}
            cart_id = self.carts.find_id(c, session_ref, customer_id)
            items = self.carts.load_items(c, cart_id) if cart_id else []
            if not items:
                raise DomainError('EMPTY_CART', 'Your cart is empty.')
            skus = self.inventory.lock_skus(c, [i['sku_id'] for i in items])
            short = [i['sku_code'] for i in items if skus[i['sku_id']]['sale_status'] != 'ON_SALE'
                     or skus[i['sku_id']]['available_quantity'] < i['quantity']]
            if short:
                raise DomainError('INSUFFICIENT_STOCK', 'Insufficient stock or no longer on sale: ' + ', '.join(short), 409)
            total = sum(skus[i['sku_id']]['current_price'] * i['quantity'] for i in items)
            if total != accepted_total:
                raise DomainError('PRICE_CHANGED', 'The price has changed. Please review the new total.', 409)
            lines = [{'sku_id': i['sku_id'], 'name': skus[i['sku_id']]['product_name'], 'color': i['color'],
                      'size': i['size'], 'price': skus[i['sku_id']]['current_price'], 'quantity': i['quantity']}
                     for i in items]                                        # snapshot (BR-04)
            code = 'CL-' + secrets.token_hex(3).upper()
            order_id = self.orders.insert(c, customer_id, code, request_id, now(), total, lines, delivery)
            for ln in lines:
                if not self.inventory.decrease(c, ln['sku_id'], ln['quantity']):
                    raise DomainError('INSUFFICIENT_STOCK', 'Insufficient stock, please try again.', 409)
                self.inventory.add_movement(c, ln['sku_id'], -ln['quantity'], 'Order ' + code, 'ORDER', now(),
                                            order_id=order_id)
            self.carts.remove_items(c, cart_id, [ln['sku_id'] for ln in lines])
        return {'order_code': code, 'total': total, 'repeated': False}

    def track(self, order_code, phone):
        with self.db.read() as c:
            order = self.orders.find_for_tracking(c, str(order_code).strip().upper(), str(phone).strip())
        if not order:
            raise DomainError('NOT_FOUND', 'No order matches this order code and phone number.', 404)
        return order

    def my_orders(self, customer_id):
        with self.db.read() as c:
            return self.orders.find_by_customer(c, customer_id)


class CatalogInventoryService:
    """The three Staff operations (UC-13, UC-14, UC-15), each with its own history."""

    def __init__(self, db):
        self.db = db
        self.products, self.inventory, self.logs = ProductRepository(), InventoryRepository(), ChangeLogRepository()

    def list(self):
        with self.db.read() as c:
            return [p.to_dict() for p in self.products.find_all(c, on_sale_only=False)]

    def change_description(self, staff_id, product_id, text, updated_at):
        with self.db.transaction() as c:
            p = self.products.find_by_id(c, as_int(product_id, 'product', 'Invalid product.'))
            if not p:
                raise DomainError('NOT_FOUND', 'Product does not exist.', 404)
            if updated_at != p.updated_at:
                raise DomainError('CONFLICT', 'Another staff member just edited this product. Please reload.', 409)
            old = p.update_description(text)
            if old == p.description:
                raise DomainError('VALIDATION_FAILED', 'The new description equals the old one.', field='description')
            self.products.save_description(c, p, now())
            self.logs.add(c, staff_id, p.product_id, None, 'DESCRIPTION', old, p.description, now())
        return {'ok': True}

    def _locked_sku(self, c, sku_id, version):
        sku = self.inventory.find_sku(c, as_int(sku_id, 'sku', 'Invalid SKU.'))
        if not sku:
            raise DomainError('NOT_FOUND', 'SKU does not exist.', 404)
        if as_int(version, 'version', 'Invalid version.') != sku.version:
            raise DomainError('CONFLICT', 'The SKU data has changed. Please reload.', 409)
        return sku

    def change_price(self, staff_id, sku_id, new_price, version):
        price = as_int(new_price, 'price', 'Price must be a positive whole number (VND).')
        with self.db.transaction() as c:
            sku = self._locked_sku(c, sku_id, version)
            v = sku.version
            old = sku.update_price(price)
            if old == price:
                raise DomainError('VALIDATION_FAILED', 'The new price equals the old price.', field='price')
            self.inventory.save(c, sku, v)
            self.logs.add(c, staff_id, sku.product_id, sku.sku_id, 'PRICE', old, price, now())
        return {'ok': True}

    def adjust_quantity(self, staff_id, sku_id, delta, reason, version):
        delta = as_int(delta, 'delta', 'The adjustment must be a non-zero whole number.')
        reason = (reason or '').strip()
        if not (3 <= len(reason) <= 200):
            raise DomainError('VALIDATION_FAILED', 'Please give a reason (3 to 200 characters).', field='reason')
        with self.db.transaction() as c:
            sku = self._locked_sku(c, sku_id, version)
            v = sku.version
            sku.adjust_quantity(delta)
            self.inventory.save(c, sku, v)
            self.inventory.add_movement(c, sku.sku_id, delta, reason, 'STAFF', now(), staff_id=staff_id)
        return {'ok': True}

    def history(self):
        with self.db.read() as c:
            return {'changes': self.logs.recent(c), 'movements': self.inventory.movements(c)}


class IndexService:
    """Index Builder: encodes every catalogue photo with the active encoder into image_embedding."""

    def __init__(self, db):
        self.db, self.embeddings = db, EmbeddingRepository()

    def images(self, encoder=None):
        enc = get_encoder(encoder)
        with self.db.read() as c:
            return {'images': self.embeddings.images(c), 'model_version': enc.version,
                    'indexed': self.embeddings.count(c, enc.version)}

    def rebuild(self, encoder=None, batch=16):
        from .image_search import flatten
        from PIL import Image
        enc = get_encoder(encoder)
        t0 = time.perf_counter()
        with self.db.read() as c:
            images = self.embeddings.images(c)
        vectors, skipped = [], 0
        for i in range(0, len(images), batch):
            chunk, pics = images[i:i + batch], []
            for im in chunk:
                path = STATIC_DIR / im['image_url'].lstrip('/')
                try:
                    pics.append(flatten(Image.open(path)))
                except Exception:
                    pics.append(None)
            ok = [(im, p) for im, p in zip(chunk, pics) if p is not None]
            skipped += len(chunk) - len(ok)
            for (im, _p), v in zip(ok, enc.encode([p for _im, p in ok]) if ok else []):
                vectors.append((im['image_id'], v))
        # checks before switching (3.11): every photo encoded or reported, one vector size, finite values
        dims = {len(v) for _i, v in vectors}
        if not vectors or len(dims) != 1 or any(x != x or abs(x) == float('inf') for _i, v in vectors for x in v):
            raise DomainError('INDEX_FAILED', 'The new index failed its checks; the current index is kept.', 500)
        index_version = 'idx-' + time.strftime('%Y%m%d%H%M%S')
        with self.db.transaction() as c:                 # the new index replaces the old one in one commit
            old = self.embeddings.rows(c, enc.version)
            if old:                                      # keep the previous index for rollback (AIR-06, NAI-07)
                self._save_backup(enc.version, old)
            for image_id, v in vectors:
                self.embeddings.upsert(c, image_id, [round(x, 6) for x in v], enc.version, index_version, now())
        return {'indexed': len(vectors), 'skipped': skipped, 'index_version': index_version,
                'model_version': enc.version, 'dimensions': dims.pop(), 'seconds': round(time.perf_counter() - t0, 1),
                'previous_kept': bool(old)}

    BACKUP_DIR = Path(__file__).resolve().parent.parent / 'data' / 'index_backup'
    KEEP_BACKUPS = 2

    def _backups(self, model_version):
        safe = re.sub(r'[^\w.+-]', '_', model_version)
        return sorted(self.BACKUP_DIR.glob(f'{safe}__*.json')), safe

    def _save_backup(self, model_version, rows):
        import json
        self.BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        files, safe = self._backups(model_version)
        version = rows[0]['index_version']
        (self.BACKUP_DIR / f'{safe}__{version}.json').write_text(json.dumps({'model_version': model_version, 'rows': rows}))
        for f in self._backups(model_version)[0][:-self.KEEP_BACKUPS]:
            f.unlink()

    def restore(self, encoder=None):
        """Puts back the previous index of the active encoder (the one replaced by the last rebuild)."""
        import json
        enc = get_encoder(encoder)
        files, _ = self._backups(enc.version)
        if not files:
            raise DomainError('NOT_FOUND', 'There is no previous index to restore.', 404)
        data = json.loads(files[-1].read_text())
        with self.db.transaction() as c:
            for r in data['rows']:
                self.embeddings.upsert(c, r['image_id'], json.loads(r['vector_json']), enc.version,
                                       r['index_version'], r['indexed_at'])
        files[-1].unlink()
        return {'restored': len(data['rows']), 'index_version': data['rows'][0]['index_version'],
                'model_version': enc.version}
