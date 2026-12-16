"""Repository layer: reads and writes the Chapter 4 tables and maps rows to model objects.

ProductRepository implements the Table per subclass mapping: the kind of a product is the
subclass table (shoe or accessory) that has a row with its product_id (Listing 4.4).
Every method takes an open connection so that a Service decides the transaction boundary.
"""
import json
from .model import Accessory, Customer, Product, SKU, Shoe, Staff

PRODUCT_SELECT = """
SELECT p.*, s.cut, s.cushioning, s.court_type, s.signature_player,
       a.accessory_type, a.material, a.compatibility,
       CASE WHEN s.product_id IS NOT NULL THEN 'SHOE'
            WHEN a.product_id IS NOT NULL THEN 'ACCESSORY' END AS kind
FROM product p
LEFT JOIN shoe s      ON s.product_id = p.product_id
LEFT JOIN accessory a ON a.product_id = p.product_id
"""


def _product_from_row(r):
    base = dict(product_id=r['product_id'], name=r['name'], brand=r['brand'], description=r['description'],
                sale_status=r['sale_status'], updated_at=r['updated_at'])
    if r['kind'] == 'SHOE':
        return Shoe(cut=r['cut'], cushioning=r['cushioning'], court_type=r['court_type'],
                    signature_player=r['signature_player'], **base)
    if r['kind'] == 'ACCESSORY':
        return Accessory(accessory_type=r['accessory_type'], material=r['material'],
                         compatibility=r['compatibility'], **base)
    raise RuntimeError('Product %s has no subclass row (BR-09)' % r['product_id'])


def _sku_from_row(r):
    return SKU(r['sku_id'], r['product_id'], r['sku_code'], r['color'], r['size'],
               r['current_price'], r['available_quantity'], r['version'])


class UserRepository:
    def find_by_login(self, c, login_name):
        r = c.execute("""SELECT u.*, c.phone, c.email, s.staff_code, s.active,
                         CASE WHEN c.user_id IS NOT NULL THEN 'customer' WHEN s.user_id IS NOT NULL THEN 'staff' END AS role
                         FROM users u LEFT JOIN customer c ON c.user_id = u.user_id
                         LEFT JOIN staff s ON s.user_id = u.user_id WHERE u.login_name = ?""", (login_name,)).fetchone()
        if not r:
            return None
        base = dict(user_id=r['user_id'], login_name=r['login_name'], password_hash=r['password_hash'],
                    full_name=r['full_name'], created_at=r['created_at'])
        if r['role'] == 'staff':
            return Staff(staff_code=r['staff_code'], active=r['active'], **base)
        return Customer(phone=r['phone'], email=r['email'], **base)

    def phone_taken(self, c, phone):
        return c.execute('SELECT 1 FROM customer WHERE phone = ?', (phone,)).fetchone() is not None

    def insert_customer(self, c, login_name, password_hash, full_name, phone, email, now):
        uid = c.execute('INSERT INTO users (login_name, password_hash, full_name, created_at) VALUES (?,?,?,?)',
                        (login_name, password_hash, full_name, now)).lastrowid
        c.execute('INSERT INTO customer (user_id, phone, email) VALUES (?,?,?)', (uid, phone, email))
        return uid

    def insert_staff(self, c, login_name, password_hash, full_name, staff_code, now):
        uid = c.execute('INSERT INTO users (login_name, password_hash, full_name, created_at) VALUES (?,?,?,?)',
                        (login_name, password_hash, full_name, now)).lastrowid
        c.execute('INSERT INTO staff (user_id, staff_code, active) VALUES (?,?,1)', (uid, staff_code))
        return uid


class ProductRepository:
    def _attach(self, c, products):
        if not products:
            return products
        by_id = {p.product_id: p for p in products}
        marks = ','.join('?' * len(by_id))
        for r in c.execute(f'SELECT * FROM sku WHERE product_id IN ({marks}) ORDER BY sku_id', list(by_id)):
            by_id[r['product_id']].skus.append(_sku_from_row(r))
        for r in c.execute(f'SELECT * FROM product_image WHERE product_id IN ({marks}) ORDER BY display_order',
                           list(by_id)):
            by_id[r['product_id']].images.append(dict(r))
        return products

    def find_all(self, c, on_sale_only=True):
        where = " WHERE p.sale_status = 'ON_SALE'" if on_sale_only else ''
        rows = c.execute(PRODUCT_SELECT + where + ' ORDER BY p.product_id').fetchall()
        return self._attach(c, [_product_from_row(r) for r in rows])

    def find_by_id(self, c, product_id):
        r = c.execute(PRODUCT_SELECT + ' WHERE p.product_id = ?', (product_id,)).fetchone()
        return self._attach(c, [_product_from_row(r)])[0] if r else None

    def find_current(self, c, product_ids):
        if not product_ids:
            return []
        marks = ','.join('?' * len(product_ids))
        rows = c.execute(PRODUCT_SELECT + f" WHERE p.product_id IN ({marks}) AND p.sale_status = 'ON_SALE'",
                         list(product_ids)).fetchall()
        return self._attach(c, [_product_from_row(r) for r in rows])

    def save_description(self, c, product, now):
        c.execute('UPDATE product SET description = ?, updated_at = ? WHERE product_id = ?',
                  (product.description, now, product.product_id))

    def insert_shoe(self, c, name, brand, description, cut, cushioning, court_type, signature_player, now):
        pid = c.execute("INSERT INTO product (name, brand, description, sale_status, updated_at) VALUES (?,?,?,'ON_SALE',?)",
                        (name, brand, description, now)).lastrowid
        c.execute('INSERT INTO shoe VALUES (?,?,?,?,?)', (pid, cut, cushioning, court_type, signature_player))
        return pid

    def insert_accessory(self, c, name, brand, description, accessory_type, material, compatibility, now):
        pid = c.execute("INSERT INTO product (name, brand, description, sale_status, updated_at) VALUES (?,?,?,'ON_SALE',?)",
                        (name, brand, description, now)).lastrowid
        c.execute('INSERT INTO accessory VALUES (?,?,?,?)', (pid, accessory_type, material, compatibility))
        return pid

    def insert_sku(self, c, product_id, code, color, size, price, quantity):
        c.execute('INSERT INTO sku (product_id, sku_code, color, size, current_price, available_quantity) VALUES (?,?,?,?,?,?)',
                  (product_id, code, color, size, price, quantity))

    def insert_image(self, c, product_id, url, order):
        c.execute('INSERT INTO product_image (product_id, image_url, display_order) VALUES (?,?,?)', (product_id, url, order))


class InventoryRepository:
    def lock_skus(self, c, sku_ids):
        """Inside BEGIN IMMEDIATE the database write lock is already held, so these reads are current."""
        if not sku_ids:
            return {}
        marks = ','.join('?' * len(sku_ids))
        rows = c.execute(f"""SELECT k.*, p.name AS product_name, p.sale_status FROM sku k
                             JOIN product p ON p.product_id = k.product_id WHERE k.sku_id IN ({marks})""",
                         list(sku_ids)).fetchall()
        return {r['sku_id']: r for r in rows}

    def find_sku(self, c, sku_id):
        r = c.execute('SELECT * FROM sku WHERE sku_id = ?', (sku_id,)).fetchone()
        return _sku_from_row(r) if r else None

    def decrease(self, c, sku_id, quantity):
        cur = c.execute('UPDATE sku SET available_quantity = available_quantity - ?, version = version + 1 '
                        'WHERE sku_id = ? AND available_quantity >= ?', (quantity, sku_id, quantity))
        return cur.rowcount == 1

    def save(self, c, sku, expected_version):
        cur = c.execute('UPDATE sku SET current_price = ?, available_quantity = ?, version = version + 1 '
                        'WHERE sku_id = ? AND version = ?',
                        (sku.current_price, sku.available_quantity, sku.sku_id, expected_version))
        return cur.rowcount == 1

    def add_movement(self, c, sku_id, delta, reason, source, now, staff_id=None, order_id=None):
        c.execute('INSERT INTO inventory_movement (sku_id, staff_id, order_id, delta, reason, source, occurred_at) '
                  'VALUES (?,?,?,?,?,?,?)', (sku_id, staff_id, order_id, delta, reason, source, now))

    def movements(self, c, limit=40):
        return [dict(r) for r in c.execute(
            """SELECT m.occurred_at, m.source, m.delta, m.reason, k.sku_code, o.order_code, u.login_name AS staff
               FROM inventory_movement m JOIN sku k ON k.sku_id = m.sku_id
               LEFT JOIN orders o ON o.order_id = m.order_id LEFT JOIN users u ON u.user_id = m.staff_id
               ORDER BY m.movement_id DESC LIMIT ?""", (limit,))]


class ChangeLogRepository:
    def add(self, c, staff_id, product_id, sku_id, field, old, new, now):
        c.execute('INSERT INTO product_change_log (staff_id, product_id, sku_id, changed_field, old_value, new_value, changed_at) '
                  'VALUES (?,?,?,?,?,?,?)', (staff_id, product_id, sku_id, field, str(old), str(new), now))

    def recent(self, c, limit=40):
        return [dict(r) for r in c.execute(
            """SELECT l.changed_at, l.changed_field, l.old_value, l.new_value, p.name AS product, k.sku_code,
                      u.login_name AS staff FROM product_change_log l JOIN product p ON p.product_id = l.product_id
               LEFT JOIN sku k ON k.sku_id = l.sku_id JOIN users u ON u.user_id = l.staff_id
               ORDER BY l.log_id DESC LIMIT ?""", (limit,))]


class CartRepository:
    def find_or_create(self, c, session_ref, customer_id, now):
        cart = None
        if customer_id:
            cart = c.execute('SELECT * FROM cart WHERE customer_id = ?', (customer_id,)).fetchone()
        if not cart:
            cart = c.execute('SELECT * FROM cart WHERE session_ref = ?', (session_ref,)).fetchone()
            if cart and customer_id and cart['customer_id'] is None:
                c.execute('UPDATE cart SET customer_id = ? WHERE cart_id = ?', (customer_id, cart['cart_id']))
        if not cart:
            cid = c.execute('INSERT INTO cart (customer_id, session_ref, updated_at) VALUES (?,?,?)',
                            (customer_id, session_ref, now)).lastrowid
            cart = c.execute('SELECT * FROM cart WHERE cart_id = ?', (cid,)).fetchone()
        return cart['cart_id']

    def find_id(self, c, session_ref, customer_id):
        if customer_id:
            r = c.execute('SELECT cart_id FROM cart WHERE customer_id = ?', (customer_id,)).fetchone()
            if r:
                return r['cart_id']
        r = c.execute('SELECT cart_id FROM cart WHERE session_ref = ?', (session_ref,)).fetchone()
        return r['cart_id'] if r else None

    def load_items(self, c, cart_id):
        return [dict(r) for r in c.execute(
            """SELECT ci.cart_item_id, ci.sku_id, ci.quantity, k.sku_code, k.color, k.size, k.current_price,
                      k.available_quantity, p.product_id, p.name, p.brand, p.sale_status,
                      (SELECT image_url FROM product_image i WHERE i.product_id = p.product_id ORDER BY display_order LIMIT 1) AS image
               FROM cart_item ci JOIN sku k ON k.sku_id = ci.sku_id JOIN product p ON p.product_id = k.product_id
               WHERE ci.cart_id = ? ORDER BY ci.cart_item_id""", (cart_id,))]

    def quantity_of(self, c, cart_id, sku_id):
        r = c.execute('SELECT quantity FROM cart_item WHERE cart_id = ? AND sku_id = ?', (cart_id, sku_id)).fetchone()
        return r['quantity'] if r else 0

    def set_quantity(self, c, cart_id, sku_id, quantity, now):
        if quantity <= 0:
            c.execute('DELETE FROM cart_item WHERE cart_id = ? AND sku_id = ?', (cart_id, sku_id))
        else:
            c.execute('INSERT INTO cart_item (cart_id, sku_id, quantity, added_at) VALUES (?,?,?,?) '
                      'ON CONFLICT (cart_id, sku_id) DO UPDATE SET quantity = excluded.quantity', (cart_id, sku_id, quantity, now))
        c.execute('UPDATE cart SET updated_at = ? WHERE cart_id = ?', (now, cart_id))

    def remove_items(self, c, cart_id, sku_ids):
        marks = ','.join('?' * len(sku_ids))
        c.execute(f'DELETE FROM cart_item WHERE cart_id = ? AND sku_id IN ({marks})', [cart_id, *sku_ids])


class OrderRepository:
    def find_by_request_id(self, c, request_id):
        return c.execute('SELECT * FROM orders WHERE request_id = ?', (request_id,)).fetchone()

    def insert(self, c, customer_id, order_code, request_id, now, total, lines, delivery):
        oid = c.execute("INSERT INTO orders (customer_id, order_code, request_id, created_at, status, total_amount) "
                        "VALUES (?,?,?,?,'RECORDED',?)", (customer_id, order_code, request_id, now, total)).lastrowid
        for ln in lines:
            c.execute('INSERT INTO order_item (order_id, sku_id, product_name_snapshot, color_snapshot, size_snapshot, '
                      'unit_price, quantity) VALUES (?,?,?,?,?,?,?)',
                      (oid, ln['sku_id'], ln['name'], ln['color'], ln['size'], ln['price'], ln['quantity']))
        c.execute('INSERT INTO delivery_info (order_id, recipient_name, phone, address_snapshot) VALUES (?,?,?,?)',
                  (oid, delivery['name'], delivery['phone'], delivery['address']))
        return oid

    def _full(self, c, o):
        d = dict(o)
        d['items'] = [dict(r) for r in c.execute(
            'SELECT oi.product_name_snapshot AS name, oi.color_snapshot AS color, oi.size_snapshot AS size, '
            'oi.unit_price AS price, oi.quantity, k.product_id, '
            '(SELECT pi.image_url FROM product_image pi WHERE pi.product_id = k.product_id '
            ' ORDER BY pi.display_order LIMIT 1) AS image '
            'FROM order_item oi JOIN sku k ON k.sku_id = oi.sku_id WHERE oi.order_id = ?', (o['order_id'],))]
        d['delivery'] = dict(c.execute('SELECT recipient_name, phone, address_snapshot FROM delivery_info WHERE order_id = ?',
                                       (o['order_id'],)).fetchone())
        return d

    def find_for_tracking(self, c, order_code, phone):
        o = c.execute('SELECT o.* FROM orders o JOIN delivery_info d ON d.order_id = o.order_id '
                      'WHERE o.order_code = ? AND d.phone = ?', (order_code, phone)).fetchone()
        return self._full(c, o) if o else None

    def find_by_customer(self, c, customer_id):
        return [self._full(c, o) for o in c.execute('SELECT * FROM orders WHERE customer_id = ? ORDER BY order_id DESC',
                                                    (customer_id,))]


class EmbeddingRepository:
    def find_by_model_version(self, c, model_version):
        return [(r['image_id'], r['product_id'], json.loads(r['vector_json'])) for r in c.execute(
            """SELECT e.image_id, i.product_id, e.vector_json FROM image_embedding e
               JOIN product_image i ON i.image_id = e.image_id WHERE e.model_version = ?""", (model_version,))]

    def find_index(self, c, model_version):
        """(image_id, product_id, display_order, vector) for one encoder version."""
        return [(r['image_id'], r['product_id'], r['display_order'], json.loads(r['vector_json'])) for r in c.execute(
            """SELECT e.image_id, i.product_id, i.display_order, e.vector_json FROM image_embedding e
               JOIN product_image i ON i.image_id = e.image_id WHERE e.model_version = ?""", (model_version,))]

    def images(self, c):
        return [dict(r) for r in c.execute('SELECT image_id, product_id, image_url FROM product_image ORDER BY image_id')]

    def upsert(self, c, image_id, vector, model_version, index_version, now):
        c.execute('INSERT INTO image_embedding (image_id, vector_json, model_version, index_version, indexed_at) '
                  'VALUES (?,?,?,?,?) ON CONFLICT (image_id, model_version) DO UPDATE SET vector_json = excluded.vector_json, '
                  'index_version = excluded.index_version, indexed_at = excluded.indexed_at',
                  (image_id, json.dumps(vector), model_version, index_version, now))

    def rows(self, c, model_version):
        return [dict(r) for r in c.execute('SELECT image_id, vector_json, index_version, indexed_at FROM image_embedding '
                                           'WHERE model_version = ?', (model_version,))]

    def count(self, c, model_version):
        return c.execute('SELECT COUNT(*) FROM image_embedding WHERE model_version = ?', (model_version,)).fetchone()[0]
