# CLUTCH — web prototype for selling basketball shoes and accessories (v2)

Prototype for Le Duy Anh's minor thesis. Runs on Python 3.9+ with the standard library only; nothing else to install.

## Run

```bash
cd code_web
python3 server.py
```

Open **http://127.0.0.1:8000**. The first run creates `clutch.sqlite3` with 10 shoes and 5 accessories. To reset the data, stop the server, delete `clutch.sqlite3` and run it again. To change the port: `PORT=8001 python3 server.py`.

| Role | Username | Password |
| --- | --- | --- |
| Customer (demo) | `demo` | `demo123` |
| Staff | `staff` (page `#/staff`) | `clutch123` |

## Architecture (matches Chapters 4–5)

```
server.py                 start-up, builds the App
clutch/controller.py      Controller: REST/JSON routes, authentication, session and cart cookies
clutch/service.py         Service: Auth, Catalog, Search (+ranking), Cart, Order, CatalogInventory, Index
clutch/repository.py      Repository: User, Product (table per subclass), Cart, Order, Inventory, ChangeLog, Embedding
clutch/model.py           Entities: User/Customer/Staff, Product/Shoe/Accessory (get_specification), SKU, DomainError
clutch/db.py              the 16 tables of Chapter 4 on SQLite + BEGIN IMMEDIATE/COMMIT/ROLLBACK transactions
clutch/seed.py            sample data
static/                   user interface (index.html, style.css, app.js) and product images
```

- **Inheritance:** `product` + `shoe` / `accessory`, `users` + `customer` / `staff`. The primary key of each subclass table is also a foreign key to its parent table.
- **Cart:** stored on the server (`cart`, `cart_item`) by session cookie. Shoes and accessories share one cart; the same SKU is merged into one line, and no stock is reserved.
- **Order:** placed in one transaction. It checks `request_id` (no duplicate orders), re-reads price and stock, writes `orders`, `order_item` (snapshot) and `delivery_info`, decreases `sku`, writes `inventory_movement`, then clears the cart lines.
- **Staff:** change description (`product_change_log`), change price (`product_change_log` + `version` check), adjust quantity (`inventory_movement`).
- **Search:**
  - Keyword search ignores accents.
  - Voice search uses the browser's Web Speech API. The customer edits and confirms the text before the search runs.
  - Image search uses a baseline *4×4×4 colour histogram* (64 dimensions) computed in the browser; the server compares it by cosine with `image_embedding`. Staff press **Rebuild image index** before the first image search. This is a simple baseline, not CLIP, so the results are "similar products".

Main API: `GET /api/products`, `POST /api/search`, `POST /api/search/image`, `GET|POST|PUT /api/cart[/items]`, `POST /api/orders`, `GET /api/orders/track`, `POST /api/auth/*`, `/api/staff/*` (see the top of `clutch/controller.py`).

## Tests

```bash
python3 tests/check_http.py
```

Runs 36 checks on a temporary database:
- the 16 tables, with exactly one subclass row per product, and polymorphic `get_specification`;
- accent-insensitive search and the kind filter;
- cart merging with no stock held;
- atomic orders and duplicate submission;
- a price change before ordering, and old orders keeping their price;
- Staff authorisation, version conflicts, non-negative quantities and history;
- the image index;
- four orders competing for the last pair.

## Limitations

- Learning prototype; it listens on `127.0.0.1` only.
- Login sessions are kept in memory.
- No payment, shipping or SMS.
- Shoe photos come from Unsplash and accessory images are SVG illustrations; brands and store addresses are illustrative only.
- Image search by colour histogram only distinguishes colours and has not been evaluated with Hit@5/MRR.
- Voice search depends on the browser (Chrome/Edge work best).

Version 1 is saved in `../code_web_v1_backup.zip`.
