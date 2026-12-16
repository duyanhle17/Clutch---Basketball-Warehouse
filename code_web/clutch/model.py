"""Model layer: the entity classes of Figure 2.8 / 5.4 and their single-object invariants.

Product is abstract; Shoe and Accessory implement get_specification() (polymorphism).
User is abstract; Customer and Staff specialise it. No class here knows about HTTP or SQL.
"""
import hashlib
import hmac
import math
import secrets
from abc import ABC, abstractmethod


class DomainError(Exception):
    """Business error with a code, an HTTP status and an optional field name (NFR-07 style)."""

    def __init__(self, code, message, status=400, field=None):
        super().__init__(message)
        self.code, self.message, self.status, self.field = code, message, status, field

    def to_dict(self):
        d = {'error': self.message, 'code': self.code}
        if self.field:
            d['field'] = self.field
        return d


# ---------------------------------------------------------------- accounts
class User(ABC):
    ROLE = None
    ITERATIONS = 180_000

    def __init__(self, user_id, login_name, password_hash, full_name, created_at=None):
        self.user_id, self.login_name = user_id, login_name
        self.password_hash, self.full_name, self.created_at = password_hash, full_name, created_at

    @staticmethod
    def hash_password(raw_password, salt=None):
        salt = salt or secrets.token_hex(16)
        digest = hashlib.pbkdf2_hmac('sha256', raw_password.encode(), bytes.fromhex(salt), User.ITERATIONS)
        return salt + '$' + digest.hex()

    def authenticate(self, raw_password):
        salt = self.password_hash.split('$', 1)[0]
        return hmac.compare_digest(User.hash_password(raw_password, salt), self.password_hash)

    def to_public(self):
        return {'id': self.user_id, 'login': self.login_name, 'name': self.full_name, 'role': self.ROLE}


class Customer(User):
    ROLE = 'customer'

    def __init__(self, phone, email=None, **kw):
        super().__init__(**kw)
        self.phone, self.email = phone, email

    @staticmethod
    def validate_registration(login_name, raw_password, full_name, phone):
        if not (3 <= len(login_name) <= 100):
            raise DomainError('VALIDATION_FAILED', 'Username must have 3 to 100 characters.', field='login')
        if not (6 <= len(raw_password) <= 128):
            raise DomainError('VALIDATION_FAILED', 'Password must have 6 to 128 characters.', field='password')
        if not full_name or len(full_name) > 100:
            raise DomainError('VALIDATION_FAILED', 'Invalid full name.', field='name')
        if not phone.isdigit() or not (9 <= len(phone) <= 15):
            raise DomainError('VALIDATION_FAILED', 'Phone number must have 9 to 15 digits.', field='phone')


class Staff(User):
    ROLE = 'staff'

    def __init__(self, staff_code, active=True, **kw):
        super().__init__(**kw)
        self.staff_code, self.active = staff_code, bool(active)

    def can_edit(self):
        return self.active


# ---------------------------------------------------------------- catalogue
SALE_STATUSES = ('ON_SALE', 'HIDDEN', 'DISCONTINUED')


class Product(ABC):
    KIND = None

    def __init__(self, product_id, name, brand, description, sale_status, updated_at=None):
        self.product_id, self.name, self.brand = product_id, name, brand
        self.description, self.sale_status, self.updated_at = description, sale_status, updated_at
        self.skus, self.images = [], []

    def is_on_sale(self):
        return self.sale_status == 'ON_SALE'

    def code(self):
        """Product code shown to customers and Staff: the product_id in a fixed format."""
        return 'CL-%s%04d' % ('S' if self.KIND == 'SHOE' else 'A', self.product_id)

    def update_description(self, new_description):
        text = (new_description or '').strip()
        if not text or len(text) > 5000:
            raise DomainError('VALIDATION_FAILED', 'Description must not be empty and has at most 5,000 characters.', field='description')
        old, self.description = self.description, text
        return old

    @abstractmethod
    def get_specification(self):
        """Kind-specific specification as a list of (label, value) pairs."""

    def to_dict(self, with_skus=True):
        prices = [s.current_price for s in self.skus]
        d = {'id': self.product_id, 'code': self.code(), 'kind': self.KIND, 'name': self.name, 'brand': self.brand,
             'description': self.description, 'status': self.sale_status, 'updated_at': self.updated_at,
             'images': [i['image_url'] for i in self.images],
             'colors': sorted({s.color for s in self.skus}, key=[s.color for s in self.skus].index),
             'price_from': min(prices) if prices else None, 'price_to': max(prices) if prices else None,
             'in_stock': any(s.available_quantity > 0 for s in self.skus),
             'specification': [{'label': k, 'value': v} for k, v in self.get_specification() if v]}
        d['colourways'] = self.colourways()
        if with_skus:
            d['skus'] = [s.to_dict() for s in self.skus]
        return d

    def colourways(self):
        """One entry per colour (product-colourway): its photo (image i shows colour i), price and stock."""
        out = []
        for i, c in enumerate(dict.fromkeys(s.color for s in self.skus)):
            skus = [s for s in self.skus if s.color == c]
            img = self.images[i]['image_url'] if i < len(self.images) else (self.images[0]['image_url'] if self.images else '')
            out.append({'color': c, 'image': img, 'price_from': min(s.current_price for s in skus),
                        'price_to': max(s.current_price for s in skus),
                        'in_stock': any(s.available_quantity > 0 for s in skus)})
        return out


CUTS = {'LOW': 'Low cut', 'MID': 'Mid cut', 'HIGH': 'High cut'}
COURTS = {'INDOOR': 'Indoor', 'OUTDOOR': 'Outdoor', 'BOTH': 'Indoor and outdoor'}
ACCESSORY_TYPES = {'SOCKS': 'Socks', 'INSOLE': 'Insole', 'LACES': 'Laces', 'SLEEVE': 'Compression sleeve', 'BAG': 'Bag'}


class Shoe(Product):
    KIND = 'SHOE'

    def __init__(self, cut, cushioning, court_type, signature_player=None, **kw):
        super().__init__(**kw)
        self.cut, self.cushioning, self.court_type, self.signature_player = cut, cushioning, court_type, signature_player

    def get_specification(self):
        return [('Cut', CUTS.get(self.cut, self.cut)), ('Cushioning', self.cushioning),
                ('Court type', COURTS.get(self.court_type, self.court_type)), ('Signature line', self.signature_player)]


class Accessory(Product):
    KIND = 'ACCESSORY'

    def __init__(self, accessory_type, material, compatibility=None, **kw):
        super().__init__(**kw)
        self.accessory_type, self.material, self.compatibility = accessory_type, material, compatibility

    def get_specification(self):
        return [('Accessory type', ACCESSORY_TYPES.get(self.accessory_type, self.accessory_type)),
                ('Material', self.material), ('Compatibility', self.compatibility)]


class SKU:
    def __init__(self, sku_id, product_id, sku_code, color, size, current_price, available_quantity, version=0):
        self.sku_id, self.product_id, self.sku_code = sku_id, product_id, sku_code
        self.color, self.size = color, size
        self.current_price, self.available_quantity, self.version = current_price, available_quantity, version

    def check_availability(self, quantity):
        return 0 < quantity <= self.available_quantity

    def update_price(self, new_price):
        if not isinstance(new_price, int) or isinstance(new_price, bool) or new_price <= 0:
            raise DomainError('VALIDATION_FAILED', 'Price must be a positive whole number (VND).', field='price')
        old, self.current_price = self.current_price, new_price
        return old

    def adjust_quantity(self, delta):
        if not isinstance(delta, int) or isinstance(delta, bool) or delta == 0:
            raise DomainError('VALIDATION_FAILED', 'The adjustment must be a non-zero whole number.', field='delta')
        if self.available_quantity + delta < 0:
            raise DomainError('NEGATIVE_STOCK', f'The new quantity would be negative; {self.available_quantity} in stock.', field='delta')
        self.available_quantity += delta
        return self.available_quantity

    def to_dict(self):
        return {'id': self.sku_id, 'code': self.sku_code, 'color': self.color, 'size': self.size,
                'price': self.current_price, 'stock': self.available_quantity, 'version': self.version}


def cosine_similarity(a, b):
    """ImageEmbedding.cosine_similarity(): angle between two vectors, not a probability."""
    if len(a) != len(b):
        raise DomainError('INDEX_MISMATCH', 'Vector size does not match the index.')
    dot = sum(x * y for x, y in zip(a, b))
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0
