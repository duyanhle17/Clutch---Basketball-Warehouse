#!/usr/bin/env python3
"""Clutch prototype entry point (Python 3.9+). The shop, cart, orders and Staff pages use the standard
library only; AI search needs requirements.txt and the advisor's LLM needs NVIDIA_API_KEY in .env.local.

Layers: clutch/controller.py -> clutch/controllers/ (Search, Cart, Order, StaffAdmin, Auth) -> clutch/service.py -> clutch/repository.py -> clutch/db.py
(SQLite with the 16 tables of Chapter 4). Entities live in clutch/model.py.
"""
import os
import sys
from http.server import ThreadingHTTPServer
from pathlib import Path

from clutch.advisor import load_env
from clutch.controller import App, make_handler
from clutch.db import Database
from clutch.seed import seed

ROOT = Path(__file__).resolve().parent


def build(db_path):
    db = Database(db_path)
    db.create_schema()
    seed(db)
    return App(db)


def main():
    load_env(ROOT / '.env.local')                  # NVIDIA_API_KEY for the advisor (gitignored file)
    db_path = os.environ.get('CLUTCH_DB', str(ROOT / 'clutch.sqlite3'))
    port = int(os.environ.get('PORT', '8000'))
    app = build(db_path)
    if hasattr(sys.stdout, 'reconfigure'):          # Windows consoles default to cp1252
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    print(f'Clutch đang chạy tại http://127.0.0.1:{port}  (Ctrl+C để dừng)', flush=True)
    try:
        ThreadingHTTPServer(('127.0.0.1', port), make_handler(app)).serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == '__main__':
    main()
