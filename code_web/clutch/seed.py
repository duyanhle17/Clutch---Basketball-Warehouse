"""Sample data. When data/giaybongro.json and its photos exist (tools/crawl_giaybongro.py), the
catalogue is the crawled one only (the built-in CLUTCH items have no real photos). Otherwise, or with CLUTCH_SEED=sample (used by the
tests, which need fixed stock), the small built-in sample is used."""
import os

from . import catalog_import
from .model import User
from .repository import ProductRepository, UserRepository
from .service import now

SHOES = [
    # name, brand, description, cut, cushioning, court, signature, price, colours, images
    ('CLUTCH AERO 01', 'CLUTCH', 'Light knit upper and a multi-directional outsole for quick changes of direction.', 'LOW', 'Forefoot air unit', 'INDOOR', None, 2490000, ['Red', 'Black'], ['shoe_1.jpg']),
    ('CLUTCH COURT 02', 'CLUTCH', 'Classic synthetic-leather silhouette, clean for both court and street.', 'LOW', 'EVA foam', 'BOTH', None, 2190000, ['White'], ['shoe_2.jpg']),
    ('FORCE CLASSIC', 'NIKE', 'A legendary design with soft cushioning for every landing.', 'LOW', 'Heel air unit', 'OUTDOOR', None, 2890000, ['White'], ['shoe_3.jpg']),
    ('AIR MOTION', 'NIKE', 'Breathable mesh and a rubber outsole for long sessions.', 'LOW', 'Full-length air unit', 'OUTDOOR', None, 3190000, ['White / Orange'], ['shoe_4.jpg']),
    ('CLUTCH TRAIL 03', 'CLUTCH', 'Stain-resistant suede with a thick padded collar that hugs the ankle.', 'MID', 'Dual-density foam', 'OUTDOOR', None, 2690000, ['Brown'], ['shoe_5.jpg']),
    ('KYRIE FLOW 7', 'NIKE', 'Curved outsole that grips the court for ball handling and cuts.', 'MID', 'Zoom Air', 'INDOOR', 'Kyrie Irving', 3490000, ['Black / White'], ['shoe_6.jpg']),
    ('CLUTCH PASTEL', 'CLUTCH', 'Soft pastel colourway with all-day cushioning.', 'LOW', 'EVA foam', 'BOTH', None, 2290000, ['Pastel'], ['shoe_7.jpg']),
    ('VOLT RUSH', 'NIKE', 'Bold volt colour with a flat outsole that grips the gym floor.', 'LOW', 'React foam', 'INDOOR', None, 2790000, ['Volt'], ['shoe_8.jpg']),
    ('CLUTCH NIGHT 04', 'CLUTCH', 'High cut that protects the ankle, in a deep black colourway for late games.', 'HIGH', 'Dual-density foam', 'INDOOR', None, 2990000, ['Black'], ['shoe_10.jpg']),
    ('NB 247 ARMY', 'NEW BALANCE', 'Sleek athletic shape with a soft lining for new players.', 'LOW', 'REVlite foam', 'BOTH', None, 2590000, ['Olive'], ['shoe_11.jpg']),
]
ACCESSORIES = [
    ('CLUTCH ELITE SOCKS', 'CLUTCH', 'Socks cushioned at heel and toe, sweat-wicking, keeping the foot from slipping.', 'SOCKS', 'Cotton-polyester blend', 'All basketball shoes', 150000, ['White', 'Black'], 'socks'),
    ('CLUTCH PRO INSOLE', 'CLUTCH', 'Arch-shaped insole that absorbs impact when jumping.', 'INSOLE', 'PU foam', 'Shoe sizes 39-46', 390000, ['Black'], 'insole'),
    ('CLUTCH ROUND LACES', 'CLUTCH', 'Round 140 cm laces, durable and slip-free when pulled tight.', 'LACES', 'Braided polyester', 'Shoes with 6-8 eyelets', 90000, ['White', 'Red', 'Black'], 'laces'),
    ('CLUTCH ARM SLEEVE', 'CLUTCH', 'Four-way stretch arm sleeve that supports muscles and keeps them warm during games.', 'SLEEVE', 'Nylon spandex', None, 180000, ['Black', 'White', 'Navy'], 'sleeve'),
    ('CLUTCH SHOE BAG', 'CLUTCH', 'Ventilated shoe bag that keeps shoes apart from your kit.', 'BAG', 'Water-resistant polyester', 'One pair up to size 46', 290000, ['Black', 'Navy'], 'bag'),
]
COLOR_FILE = {'White': 'white', 'Black': 'black', 'Red': 'red', 'Navy': 'navy'}
SHOE_SIZES = ['39', '40', '41', '42', '43', '44']
ACC_SIZES = {'SOCKS': ['S', 'M', 'L'], 'SLEEVE': ['S', 'M', 'L'], 'INSOLE': ['39-41', '42-44', '45-46'],
             'LACES': ['Free size'], 'BAG': ['Free size']}


def _code(name, color, size):
    letters = ''.join(w[0] for w in name.split() if w[0].isalnum())
    col = ''.join(ch for ch in color.upper() if ch.isascii() and ch.isalnum())[:3] or 'C'
    return f'{letters}-{col}-{size}'.replace(' ', '')


def seed(db):
    products, users = ProductRepository(), UserRepository()
    with db.transaction() as c:
        if c.execute('SELECT COUNT(*) FROM product').fetchone()[0]:
            return False
        t = now()
        crawled = os.environ.get('CLUTCH_SEED') != 'sample' and catalog_import.RAW.exists() and catalog_import.insert_all(c, products, t)[0] > 0
        for i, (name, brand, desc, cut, cush, court, sig, price, colors, images) in enumerate([] if crawled else SHOES):
            pid = products.insert_shoe(c, name, brand, desc, cut, cush, court, sig, t)
            for n, img in enumerate(images):
                products.insert_image(c, pid, '/img/' + img, n)
            for k, color in enumerate(colors):
                for size in SHOE_SIZES:
                    products.insert_sku(c, pid, _code(name, f'{k}{color}', size), color, size, price, 5)
        for name, brand, desc, atype, material, compat, price, colors, art in ([] if crawled else ACCESSORIES):
            pid = products.insert_accessory(c, name, brand, desc, atype, material, compat, t)
            for n, color in enumerate(colors):
                products.insert_image(c, pid, f'/img/acc_{art}_{COLOR_FILE.get(color, "black")}.svg', n)
            for k, color in enumerate(colors):
                for size in ACC_SIZES[atype]:
                    products.insert_sku(c, pid, _code(name, f'{k}{color}', size), color, size, price, 20)
        users.insert_staff(c, 'staff', User.hash_password('clutch123'), 'Clutch Staff', 'ST-001', t)
        users.insert_customer(c, 'demo', User.hash_password('demo123'), 'Demo Customer', '0900000000', None, t)
    return True
