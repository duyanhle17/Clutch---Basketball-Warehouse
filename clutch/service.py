"""Service layer (Chapter 5): rules that need several objects, a transaction or an AI step."""
import re
import secrets
import time
import unicodedata

from .model import DomainError, User, Customer, cosine_similarity
from .repository import (CartRepository, ChangeLogRepository, EmbeddingRepository, InventoryRepository,
                         OrderRepository, ProductRepository, UserRepository)

IMAGE_MODEL_VERSION = 'color-hist-4x4x4-v1'   # baseline image encoder, computed in the browser
IMAGE_DIM = 64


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


class SearchService:
    """Search Service + Ranking Service: retrieve candidates, then filter by the current catalogue."""

    def __init__(self, db):
        self.db, self.products, self.embeddings = db, ProductRepository(), EmbeddingRepository()

    @staticmethod
    def _filters(f):
        f = f or {}
        out = {'kind': f.get('kind') or None, 'brand': normalize(f.get('brand')) or None,
               'size': (str(f.get('size')).strip() or None) if f.get('size') else None,
               'max_price': int(f['max_price']) if str(f.get('max_price') or '').isdigit() else None,
               'in_stock': bool(f.get('in_stock'))}
        if out['kind'] not in (None, 'SHOE', 'ACCESSORY'):
            raise DomainError('INVALID_INPUT', 'Invalid product kind filter.')
        return out

    @staticmethod
    def _matching_skus(p, f):
        return [s for s in p.skus if (not f['size'] or s.size == f['size'])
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
            d['score'] = round(scores[p.product_id], 4)
            result.append(d)
        result.sort(key=lambda d: (-d['score'], d['id']))
        return result[:limit]

    def search_text(self, query, filters=None, mode='keyword'):
        f = self._filters(filters)
        q = normalize(query)
        if len(q) > 200:
            raise DomainError('INVALID_INPUT', 'Query is too long.')
        with self.db.read() as c:
            products = self.products.find_all(c)
        tokens = q.split()
        scores = {}
        for p in products:
            fields = {'name': normalize(p.name), 'brand': normalize(p.brand),
                      'spec': normalize(' '.join(str(v) for _, v in p.get_specification() if v)),
                      'colors': normalize(' '.join(s.color for s in p.skus)), 'desc': normalize(p.description)}
            weights = {'name': 3, 'brand': 2, 'spec': 1.5, 'colors': 1.5, 'desc': 1}
            words = {k: v.split() for k, v in fields.items()}

            def hit(t, k):
                return any(w == t or (len(t) >= 3 and w.startswith(t)) for w in words[k])

            score = sum(weights[k] * hit(t, k) for t in tokens for k in fields)
            for a, b in zip(tokens, tokens[1:]):            # phrase bonus, e.g. "co cao"
                phrase = a + ' ' + b
                score += sum(2 * weights[k] for k in fields if phrase in fields[k])
            if not tokens or score > 0:
                scores[p.product_id] = score / max(len(tokens), 1)
        items = self._rank([p for p in products if p.product_id in scores], scores, f)
        status = 'OK' if items else 'EMPTY'
        return {'status': status, 'mode': mode, 'query': query, 'items': items}

    def search_image(self, vector, model_version, filters=None, k=12, threshold=0.55):
        f = self._filters(filters)
        if model_version != IMAGE_MODEL_VERSION:
            raise DomainError('INDEX_MISMATCH', 'The image encoder version does not match the index.')
        if not isinstance(vector, list) or len(vector) != IMAGE_DIM or \
                not all(isinstance(x, (int, float)) and x == x and abs(x) < 1e6 for x in vector):
            raise DomainError('INVALID_INPUT', 'Invalid image vector.')
        with self.db.read() as c:
            index = self.embeddings.find_by_model_version(c, model_version)
            if not index:
                return {'status': 'NEEDS_TEXT', 'mode': 'image', 'items': [],
                        'message': 'The image index has not been built yet. Staff need to build it; please search by text for now.'}
            best = {}
            for _image_id, product_id, v in index:
                s = cosine_similarity(vector, v)
                best[product_id] = max(best.get(product_id, -1), s)
            top = sorted(best, key=best.get, reverse=True)[:k]
            products = self.products.find_current(c, top)
        items = self._rank(products, best, f, limit=k)
        if not items:
            return {'status': 'EMPTY', 'mode': 'image', 'items': []}
        status = 'OK' if items[0]['score'] >= threshold else 'LOW_RELEVANCE'
        return {'status': status, 'mode': 'image', 'items': items}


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
    """Index Builder: stores catalogue image vectors produced by the same encoder as the queries."""

    def __init__(self, db):
        self.db, self.embeddings = db, EmbeddingRepository()

    def images(self):
        with self.db.read() as c:
            return {'images': self.embeddings.images(c), 'model_version': IMAGE_MODEL_VERSION,
                    'indexed': self.embeddings.count(c, IMAGE_MODEL_VERSION)}

    def rebuild(self, vectors, model_version):
        if model_version != IMAGE_MODEL_VERSION:
            raise DomainError('INDEX_MISMATCH', 'Encoder version does not match.')
        if not isinstance(vectors, list) or not vectors:
            raise DomainError('INVALID_INPUT', 'No vectors were sent.')
        index_version = 'idx-' + time.strftime('%Y%m%d%H%M%S')
        with self.db.transaction() as c:
            known = {i['image_id'] for i in self.embeddings.images(c)}
            for item in vectors:
                v = item.get('vector')
                if item.get('image_id') not in known or not isinstance(v, list) or len(v) != IMAGE_DIM:
                    raise DomainError('INVALID_INPUT', 'Invalid vector or image id.')
                self.embeddings.upsert(c, item['image_id'], [float(x) for x in v], model_version, index_version, now())
        return {'indexed': len(vectors), 'index_version': index_version}
