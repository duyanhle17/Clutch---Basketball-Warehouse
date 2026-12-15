"""Data layer: the 16 tables of Chapter 4 (Table 4.2, Listings 4.1-4.2) translated to SQLite.

MySQL types map as follows: bigint -> INTEGER, varchar(n) -> TEXT with a length CHECK where it
matters, decimal(12,0) -> INTEGER (VND has no decimals), datetime -> TEXT (ISO 8601),
json -> TEXT holding a JSON array. Inheritance uses Table per subclass: the primary key of
customer, staff, shoe and accessory is also a foreign key to users / product.
"""
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
  user_id        INTEGER PRIMARY KEY AUTOINCREMENT,
  login_name     TEXT NOT NULL UNIQUE CHECK (length(login_name) <= 100),
  password_hash  TEXT NOT NULL,
  full_name      TEXT NOT NULL CHECK (length(full_name) <= 100),
  created_at     TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS customer (
  user_id  INTEGER PRIMARY KEY REFERENCES users (user_id),          -- customer_is_a
  phone    TEXT NOT NULL UNIQUE CHECK (length(phone) <= 15),
  email    TEXT UNIQUE CHECK (email IS NULL OR length(email) <= 255)
);
CREATE TABLE IF NOT EXISTS staff (
  user_id     INTEGER PRIMARY KEY REFERENCES users (user_id),       -- staff_is_a
  staff_code  TEXT NOT NULL UNIQUE,
  active      INTEGER NOT NULL CHECK (active IN (0, 1))
);
CREATE TABLE IF NOT EXISTS product (
  product_id   INTEGER PRIMARY KEY AUTOINCREMENT,
  name         TEXT NOT NULL CHECK (length(name) <= 200),
  brand        TEXT NOT NULL,
  description  TEXT NOT NULL CHECK (length(description) BETWEEN 1 AND 5000),
  sale_status  TEXT NOT NULL CHECK (sale_status IN ('ON_SALE', 'HIDDEN', 'DISCONTINUED')),
  updated_at   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS shoe (
  product_id        INTEGER PRIMARY KEY REFERENCES product (product_id),  -- shoe_is_a
  cut               TEXT NOT NULL CHECK (cut IN ('LOW', 'MID', 'HIGH')),
  cushioning        TEXT NOT NULL,
  court_type        TEXT NOT NULL CHECK (court_type IN ('INDOOR', 'OUTDOOR', 'BOTH')),
  signature_player  TEXT
);
CREATE TABLE IF NOT EXISTS accessory (
  product_id      INTEGER PRIMARY KEY REFERENCES product (product_id),    -- accessory_is_a
  accessory_type  TEXT NOT NULL CHECK (accessory_type IN ('SOCKS', 'INSOLE', 'LACES', 'SLEEVE', 'BAG')),
  material        TEXT NOT NULL,
  compatibility   TEXT
);
CREATE TABLE IF NOT EXISTS sku (
  sku_id              INTEGER PRIMARY KEY AUTOINCREMENT,
  product_id          INTEGER NOT NULL REFERENCES product (product_id),   -- has_variant
  sku_code            TEXT NOT NULL UNIQUE,
  color               TEXT NOT NULL,
  size                TEXT NOT NULL,
  current_price       INTEGER NOT NULL CHECK (current_price > 0),
  available_quantity  INTEGER NOT NULL CHECK (available_quantity >= 0),
  version             INTEGER NOT NULL DEFAULT 0,
  CONSTRAINT uq_sku_variant UNIQUE (product_id, color, size)
);
CREATE TABLE IF NOT EXISTS product_image (
  image_id       INTEGER PRIMARY KEY AUTOINCREMENT,
  product_id     INTEGER NOT NULL REFERENCES product (product_id),        -- has_image
  image_url      TEXT NOT NULL,
  display_order  INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS image_embedding (
  embedding_id   INTEGER PRIMARY KEY AUTOINCREMENT,
  image_id       INTEGER NOT NULL REFERENCES product_image (image_id),    -- is_encoded_as
  vector_json    TEXT NOT NULL,
  model_version  TEXT NOT NULL,
  index_version  TEXT NOT NULL,
  indexed_at     TEXT NOT NULL,
  UNIQUE (image_id, model_version)
);
CREATE TABLE IF NOT EXISTS cart (
  cart_id      INTEGER PRIMARY KEY AUTOINCREMENT,
  customer_id  INTEGER UNIQUE REFERENCES customer (user_id),              -- owns
  session_ref  TEXT NOT NULL UNIQUE,
  updated_at   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS cart_item (
  cart_item_id  INTEGER PRIMARY KEY AUTOINCREMENT,
  cart_id       INTEGER NOT NULL REFERENCES cart (cart_id),               -- contains_item
  sku_id        INTEGER NOT NULL REFERENCES sku (sku_id),                 -- selects
  quantity      INTEGER NOT NULL CHECK (quantity > 0),
  added_at      TEXT NOT NULL,
  CONSTRAINT uq_cart_line UNIQUE (cart_id, sku_id)
);
CREATE TABLE IF NOT EXISTS orders (
  order_id      INTEGER PRIMARY KEY AUTOINCREMENT,
  customer_id   INTEGER REFERENCES customer (user_id),                    -- places
  order_code    TEXT NOT NULL UNIQUE,
  request_id    TEXT NOT NULL UNIQUE,
  created_at    TEXT NOT NULL,
  status        TEXT NOT NULL,
  total_amount  INTEGER NOT NULL CHECK (total_amount > 0)
);
CREATE TABLE IF NOT EXISTS order_item (
  order_item_id          INTEGER PRIMARY KEY AUTOINCREMENT,
  order_id               INTEGER NOT NULL REFERENCES orders (order_id),   -- includes
  sku_id                 INTEGER NOT NULL REFERENCES sku (sku_id),        -- refers_to
  product_name_snapshot  TEXT NOT NULL,
  color_snapshot         TEXT NOT NULL,
  size_snapshot          TEXT NOT NULL,
  unit_price             INTEGER NOT NULL CHECK (unit_price > 0),
  quantity               INTEGER NOT NULL CHECK (quantity > 0)
);
CREATE TABLE IF NOT EXISTS delivery_info (
  delivery_id       INTEGER PRIMARY KEY AUTOINCREMENT,
  order_id          INTEGER NOT NULL UNIQUE REFERENCES orders (order_id), -- ships_to
  recipient_name    TEXT NOT NULL,
  phone             TEXT NOT NULL,
  address_snapshot  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS inventory_movement (
  movement_id  INTEGER PRIMARY KEY AUTOINCREMENT,
  sku_id       INTEGER NOT NULL REFERENCES sku (sku_id),                  -- moves
  staff_id     INTEGER REFERENCES staff (user_id),                        -- adjusts
  order_id     INTEGER REFERENCES orders (order_id),                      -- causes
  delta        INTEGER NOT NULL CHECK (delta <> 0),
  reason       TEXT NOT NULL,
  source       TEXT NOT NULL,
  occurred_at  TEXT NOT NULL,
  CONSTRAINT ck_movement_source CHECK (
    (source = 'ORDER' AND order_id IS NOT NULL AND staff_id IS NULL) OR
    (source = 'STAFF' AND staff_id IS NOT NULL AND order_id IS NULL))
);
CREATE TABLE IF NOT EXISTS product_change_log (
  log_id         INTEGER PRIMARY KEY AUTOINCREMENT,
  staff_id       INTEGER NOT NULL REFERENCES staff (user_id),             -- records
  product_id     INTEGER NOT NULL REFERENCES product (product_id),        -- has_history
  sku_id         INTEGER REFERENCES sku (sku_id),                         -- changes_price_of
  changed_field  TEXT NOT NULL CHECK (changed_field IN ('DESCRIPTION', 'PRICE')),
  old_value      TEXT NOT NULL,
  new_value      TEXT NOT NULL,
  changed_at     TEXT NOT NULL
);
"""

TABLES = ['users', 'customer', 'staff', 'product', 'shoe', 'accessory', 'sku', 'product_image',
          'image_embedding', 'cart', 'cart_item', 'orders', 'order_item', 'delivery_info',
          'inventory_movement', 'product_change_log']


class Database:
    """Opens connections and gives every write one commit point (one transaction per block)."""

    def __init__(self, path):
        self.path = str(Path(path))
        self._write_lock = threading.Lock()

    def connect(self):
        c = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        c.row_factory = sqlite3.Row
        c.execute('PRAGMA foreign_keys = ON')
        return c

    @contextmanager
    def read(self):
        c = self.connect()
        try:
            yield c
        finally:
            c.close()

    @contextmanager
    def transaction(self):
        """BEGIN IMMEDIATE ... COMMIT, or ROLLBACK on any exception (BR-03)."""
        with self._write_lock:
            c = self.connect()
            try:
                c.execute('BEGIN IMMEDIATE')
                yield c
                c.execute('COMMIT')
            except BaseException:
                c.execute('ROLLBACK')
                raise
            finally:
                c.close()

    def create_schema(self):
        c = self.connect()
        try:
            c.executescript(SCHEMA)
        finally:
            c.close()
