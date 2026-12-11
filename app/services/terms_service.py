"""Terms & Conditions storage with cross-PC sync.

Local copy : <data>/custom_terms.json
Cloud copy : Google Sheet "Terms" via Apps Script
             (POST action=save_terms, GET action=get_terms)

The local file is authoritative while offline; saving pushes the full
ordered list to the sheet, and every PC refreshes its local copy from
the sheet, so an edit on one PC appears on the others.
"""

from __future__ import annotations

import json
import os
import tempfile
import threading
import time
from pathlib import Path

from app.services.paths import get_data_dir

TERMS_FILE = get_data_dir() / "custom_terms.json"

_CACHE_TTL = 60.0
_cache_lock = threading.Lock()
_cache = {"at": 0.0, "terms": None}


def _path():
    return Path(TERMS_FILE)


def _normalize(items):
    """Return a clean list of (title, value) tuples."""
    out = []
    for item in items or []:
        if isinstance(item, dict):
            title = str(item.get("title") or "").strip()
            value = str(item.get("value") or "").strip()
        elif isinstance(item, (list, tuple)) and len(item) >= 2:
            title = str(item[0] or "").strip()
            value = str(item[1] or "").strip()
        else:
            continue
        if title and value:
            out.append((title, value))
    return out


def load_local():
    try:
        data = json.loads(_path().read_text(encoding="utf-8"))
    except Exception:
        return []
    if isinstance(data, list):
        return _normalize(data)
    if isinstance(data, dict):
        terms = data.get("terms")
        if isinstance(terms, dict):
            return _normalize([{"title": k, "value": v}
                               for k, v in terms.items()])
        if isinstance(terms, list):
            return _normalize(terms)
    return []


def save_local(terms):
    path = _path()
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = [{"title": t, "value": v} for t, v in _normalize(terms)]
    fd, tmp = tempfile.mkstemp(dir=str(path.parent),
                               prefix=".terms-", suffix=".json")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, ensure_ascii=False)
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return True


def fetch_from_cloud(force=False, timeout=6):
    """Cloud terms, or None when unreachable / script not redeployed.

    An empty deployed list returns [] — that is a real state (all terms
    removed); None means "could not ask".
    """
    now = time.monotonic()
    with _cache_lock:
        if not force and now - _cache["at"] < _CACHE_TTL:
            cached = _cache["terms"]
            if cached is not None:
                return list(cached)
    try:
        import requests
        from app.services.cloud_sync import APPS_SCRIPT_URL
        resp = requests.get(
            APPS_SCRIPT_URL,
            params={"action": "get_terms"},
            timeout=timeout,
        )
        if resp.status_code != 200:
            return None
        data = resp.json()
        if not isinstance(data, dict) or data.get("status") != "ok":
            return None
        terms = data.get("terms")
        if not isinstance(terms, list):
            # Older deployment answers "alive" without a terms list.
            return None
        result = _normalize(terms)
        with _cache_lock:
            _cache["terms"] = result
            _cache["at"] = now
        return result
    except Exception as e:
        print(f"[terms] cloud fetch failed: {e}")
        return None


def get_terms():
    """Local copy first; cloud only when there is no local copy yet."""
    local = load_local()
    if local:
        return local
    cloud = fetch_from_cloud()
    if cloud:
        try:
            save_local(cloud)
        except Exception:
            pass
        return cloud
    return []


def save_terms(terms, push=True):
    """Save locally and push the full list to the sheet."""
    save_local(terms)
    normalized = _normalize(terms)
    with _cache_lock:
        _cache["terms"] = list(normalized)
        _cache["at"] = time.monotonic()
    if push:
        threading.Thread(
            target=_push, args=(normalized,), daemon=True).start()
    return True


def _push(terms):
    try:
        from app.services.google_sheet_service import send_to_sheet
        send_to_sheet({
            "action": "save_terms",
            "terms": [{"title": t, "value": v} for t, v in terms],
        })
    except Exception as e:
        print(f"[terms] cloud push failed: {e}")
