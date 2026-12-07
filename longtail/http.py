"""Small HTTP helper with retries, timeouts and an on-disk JSON cache."""

from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

USER_AGENT = "long-tail-radar/0.1 (+https://github.com/rmikitin2015-dev)"
DEFAULT_TIMEOUT = 30


class HttpError(RuntimeError):
    """Raised when an HTTP request fails after retries."""


def _cache_path(cache_dir: Path, key: str) -> Path:
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:24]
    return cache_dir / f"{digest}.json"


def read_cache(cache_dir: Path, key: str, ttl_seconds: int) -> Any | None:
    path = _cache_path(cache_dir, key)
    if not path.exists():
        return None
    if ttl_seconds <= 0:
        return None
    age = time.time() - path.stat().st_mtime
    if age > ttl_seconds:
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None


def write_cache(cache_dir: Path, key: str, value: Any) -> None:
    cache_dir.mkdir(parents=True, exist_ok=True)
    path = _cache_path(cache_dir, key)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def fetch_json(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    params: dict[str, Any] | None = None,
    timeout: int = DEFAULT_TIMEOUT,
    retries: int = 3,
    backoff: float = 1.5,
) -> Any:
    """GET a URL and decode JSON, retrying transient failures."""

    if params:
        clean = {k: v for k, v in params.items() if v is not None}
        url = f"{url}?{urllib.parse.urlencode(clean, doseq=True)}"

    request_headers = {"Accept": "application/json", "User-Agent": USER_AGENT}
    if headers:
        request_headers.update(headers)

    last_error: Exception | None = None
    for attempt in range(retries):
        request = urllib.request.Request(url, headers=request_headers)
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                payload = response.read()
            return json.loads(payload.decode("utf-8"))
        except urllib.error.HTTPError as exc:
            last_error = exc
            if exc.code in (400, 401, 403, 404):
                body = exc.read()[:300].decode("utf-8", "replace")
                raise HttpError(f"HTTP {exc.code} for {url}: {body}") from exc
            if exc.code == 429:
                wait = backoff * (attempt + 2)
            else:
                wait = backoff * (attempt + 1)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            last_error = exc
            wait = backoff * (attempt + 1)

        if attempt < retries - 1:
            time.sleep(wait)

    raise HttpError(f"Request failed for {url}: {last_error}")
