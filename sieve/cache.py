"""Thread-safe LRU TTL cache keyed strictly by (url, account_hash)."""

from __future__ import annotations

import threading
import time
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any


@dataclass
class FetchedDoc:
    url: str
    final_url: str
    status_code: int
    content_type: str
    headers: dict[str, str]
    body_bytes: bytes
    text: str
    tier: str  # "http" | "auth_http" | "embedded_json" | "browser"
    login_blocked: bool = False
    warnings: list[dict[str, str]] | None = None


class DocCache:
    """Small bounded LRU cache so /inspect -> multiple /open calls finish in <5ms."""

    def __init__(self, max_items: int = 128, ttl_seconds: float = 300.0) -> None:
        self._max_items = max_items
        self._ttl = ttl_seconds
        self._lock = threading.Lock()
        self._store: OrderedDict[tuple[str, str], tuple[float, Any]] = OrderedDict()

    def get(self, key: tuple[str, str]) -> Any | None:
        now = time.monotonic()
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                return None
            expires_at, value = entry
            if now > expires_at:
                self._store.pop(key, None)
                return None
            self._store.move_to_end(key)
            return value

    def set(self, key: tuple[str, str], value: Any, ttl: float | None = None) -> None:
        expires_at = time.monotonic() + (self._ttl if ttl is None else ttl)
        with self._lock:
            self._store[key] = (expires_at, value)
            self._store.move_to_end(key)
            while len(self._store) > self._max_items:
                self._store.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._store.clear()


DOC_CACHE = DocCache(max_items=96, ttl_seconds=300.0)
PARSED_CACHE = DocCache(max_items=96, ttl_seconds=300.0)
FIND_CACHE = DocCache(max_items=128, ttl_seconds=180.0)
FACET_CACHE = DocCache(max_items=256, ttl_seconds=1800.0)
URL_ROLE_CACHE = DocCache(max_items=256, ttl_seconds=300.0)
SLICE_ID_CACHE = DocCache(max_items=2048, ttl_seconds=600.0)
_SLICE_SEQ_LOCK = threading.Lock()
_SLICE_SEQS: dict[str, int] = {}
_B62 = "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"


def next_short_slice_id(scope: str = "") -> str:
    with _SLICE_SEQ_LOCK:
        n = _SLICE_SEQS.get(scope, 0)
        _SLICE_SEQS[scope] = n + 1
        if n < 62:
            return _B62[n]
        out = ""
        x = n
        while x > 0:
            x, r = divmod(x, 62)
            out = _B62[r] + out
        return out
