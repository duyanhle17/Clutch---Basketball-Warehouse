"""Minimal technical log of search requests (FAI-08, NAI-05).

One JSON line per search / advisor request: time, path, HTTP status, error code, duration and the
model versions in use. Never the query text, the photo, the recording, a phone number or an address.
Files live in data/logs/tech-YYYYMMDD.log and are deleted after 7 days.
"""
import json
import threading
import time
from pathlib import Path

LOG_DIR = Path(__file__).resolve().parent.parent / 'data' / 'logs'
KEEP_DAYS = 7
_lock = threading.Lock()
_last_clean = [0.0]


def _clean():
    now = time.time()
    if now - _last_clean[0] < 3600:
        return
    _last_clean[0] = now
    for f in LOG_DIR.glob('tech-*.log'):
        if now - f.stat().st_mtime > KEEP_DAYS * 86400:
            f.unlink(missing_ok=True)


def write(path, status, ms, code=None, **versions):
    rec = {'t': time.strftime('%Y-%m-%dT%H:%M:%S'), 'path': path, 'status': status, 'ms': round(ms, 1)}
    if code:
        rec['error'] = code
    rec.update({k: v for k, v in versions.items() if v})
    try:
        with _lock:
            LOG_DIR.mkdir(parents=True, exist_ok=True)
            with open(LOG_DIR / time.strftime('tech-%Y%m%d.log'), 'a', encoding='utf-8') as f:
                f.write(json.dumps(rec) + '\n')
            _clean()
    except OSError:
        pass                                    # logging must never break a search
