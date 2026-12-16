# CLUTCH — web prototype for selling basketball shoes and accessories (v2)

Prototype for Le Duy Anh's minor thesis. Runs on Python 3.9+.

The shop, cart, orders and Staff pages use the standard library only. AI search (image with DINOv2, voice with Whisper, the text tagger) needs extra packages:

```bash
cd code_web
python3 -m pip install -r requirements.txt          # AI search (about 3 GB of models download on first use)
python3 -m pip install -r requirements-eval.txt     # only to rerun the experiments in tests/search_eval
```

The fine-tuned DINOv2 heads are in `tests/search_eval/data/models/`. The text tagger weights (0.5-2.3 GB) are not in git: copy `data/models/tagger-*` from the training machine or retrain it (see `docs/BAO_CAO_MODEL_TIM_KIEM.md`); without them text search uses the rule parser.

## Run

```bash
cd code_web
python3 server.py
```

Open **http://127.0.0.1:8000**. The first run creates `clutch.sqlite3` from the crawled catalogue in `data/giaybongro.json` (30 shoe models and 14 accessories; `CLUTCH_SEED=sample` loads the 15 sample products instead). After a new database, log in as Staff and press *Rebuild image index* once so image search has an index. To reset the data, stop the server, delete `clutch.sqlite3` and run it again. To change the port: `PORT=8001 python3 server.py`.

| Role | Username | Password |
| --- | --- | --- |
| Customer (demo) | `demo` | `demo123` |
| Staff | `staff` (page `#/staff`) | `clutch123` |

## Shoe advisor and compare (extra, outside the 18 use cases)

`#/compare` (menu *ADVISOR & COMPARE*): a chat where the customer describes how they play. The need goes through the same label reader as search, the shoes are re-ranked by cut, cushioning, court and the store review notes, and an LLM on NVIDIA NIM (`qwen/qwen4-35b-a3b`, change with `CLUTCH_LLM_MODEL`) picks 1–3 of the candidates and explains why. Put `NVIDIA_API_KEY=...` in `code_web/.env.local` (gitignored). Without a key, or if NIM fails, rule-based picks answer instead (`CLUTCH_LLM=0` forces this). Below the chat, a table compares 2–4 shoes, with a shoe picker in each column. Review notes come from `data/shoe_specs.json`: `python3 tools/crawl_details.py` (30 s between requests, per robots.txt), then `python3 tools/build_specs.py`.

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

Runs 38 checks on a temporary database (with the sample products):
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
