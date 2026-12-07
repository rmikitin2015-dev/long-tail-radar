"""CoinGecko API client (REST v3).

Uses the public API when no key is configured. With a key, the correct
header is chosen from COINGECKO_PLAN: `demo` -> x-cg-demo-api-key,
`pro`/`analyst` -> x-cg-pro-api-key.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Iterable

from .http import HttpError, fetch_json, read_cache, write_cache

BASE_URL = "https://api.coingecko.com/api/v3"
MARKETS_TTL = 60 * 10
PLATFORMS_TTL = 60 * 60 * 12
MAX_PER_PAGE = 250


def api_headers() -> dict[str, str]:
    key = os.environ.get("COINGECKO_API_KEY", "").strip()
    if not key:
        return {}
    plan = os.environ.get("COINGECKO_PLAN", "demo").strip().lower()
    header = "x-cg-pro-api-key" if plan in {"pro", "analyst"} else "x-cg-demo-api-key"
    return {header: key}


def markets_url() -> str:
    return f"{BASE_URL}/coins/markets"


def markets_params(page: int, *, category: str = "solana-ecosystem", max_rank: int = 600) -> dict[str, Any]:
    return {
        "vs_currency": "usd",
        "category": category,
        "order": "market_cap_desc",
        "per_page": MAX_PER_PAGE,
        "page": page,
        "sparkline": "true",
        "price_change_percentage": "24h,7d,30d",
        "locale": "en",
    }


def fetch_markets(
    *,
    pages: int = 2,
    category: str = "solana-ecosystem",
    cache_dir: Path | None = None,
    ttl: int = MARKETS_TTL,
    force: bool = False,
) -> list[dict[str, Any]]:
    """Fetch one or more pages of Solana-ecosystem market data."""

    rows: list[dict[str, Any]] = []
    for page in range(1, max(1, pages) + 1):
        key = f"markets:{category}:{page}"
        cached = None if force or cache_dir is None else read_cache(cache_dir, key, ttl)
        if cached is not None:
            payload = cached
        else:
            payload = fetch_json(markets_url(), params=markets_params(page, category=category), headers=api_headers())
            if cache_dir is not None and isinstance(payload, list):
                write_cache(cache_dir, key, payload)
        if not isinstance(payload, list):
            raise HttpError(f"Unexpected markets payload for page {page}: {type(payload).__name__}")
        if not payload:
            break
        rows.extend(payload)
    return rows


def platforms_url() -> str:
    return f"{BASE_URL}/coins/list"


def fetch_platforms(
    *,
    cache_dir: Path | None = None,
    ttl: int = PLATFORMS_TTL,
    force: bool = False,
) -> dict[str, str]:
    """Map CoinGecko coin id -> Solana mint address.

    `/coins/list?include_platform=true` returns every coin; we keep only the
    Solana platform addresses to avoid re-querying each coin individually.
    """

    key = "coins:list:platforms"
    cached = None if force or cache_dir is None else read_cache(cache_dir, key, ttl)
    if cached is not None:
        rows = cached
    else:
        rows = fetch_json(
            platforms_url(),
            params={"include_platform": "true", "status": "active"},
            headers=api_headers(),
            timeout=60,
        )
        if cache_dir is not None and isinstance(rows, list):
            write_cache(cache_dir, key, rows)

    if not isinstance(rows, list):
        raise HttpError("Unexpected /coins/list payload")

    mapping: dict[str, str] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        platforms = row.get("platforms") or {}
        mint = platforms.get("solana") if isinstance(platforms, dict) else None
        if mint and isinstance(mint, str) and mint.strip():
            mapping[str(row.get("id", "")).strip()] = mint.strip()
    return mapping


def iter_unique(rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """De-duplicate market rows by id while preserving order."""

    seen: set[str] = set()
    result: list[dict[str, Any]] = []
    for row in rows:
        coin_id = str(row.get("id", "")).strip()
        if not coin_id or coin_id in seen:
            continue
        seen.add(coin_id)
        result.append(row)
    return result
