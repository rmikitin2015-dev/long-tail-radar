"""Minimal Solana JSON-RPC client for SPL token onchain data.

The public Solana RPC rate-limits `getTokenLargestAccounts` aggressively, so
this module reads the same information from the token program accounts:

1. `getAccountInfo` with jsonParsed gives the mint owner (SPL Token or
   Token-2022), decimals and raw supply.
2. `getProgramAccounts` filtered by mint returns every token account. The
   base layout stores the amount as a little-endian u64 at offset 64, so a
   `dataSlice` of 8 bytes keeps the response small.
3. The top-10 accounts by amount are summed and divided by supply.

This is an upper bound on concentration: a single owner can control several
token accounts, and liquidity pools are included. The report says "token
accounts", not "holders", for that reason.
"""

from __future__ import annotations

import base64
import json
import os
import time
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from .http import read_cache, write_cache

DEFAULT_RPC = "https://api.mainnet-beta.solana.com"
TOKEN_PROGRAM_ID = "TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA"
TOKEN_2022_PROGRAM_ID = "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb"
USER_AGENT = "long-tail-radar/0.1"
ONCHAIN_TTL = 60 * 60 * 6


@dataclass(frozen=True)
class TokenOnchain:
    mint: str
    decimals: int | None
    supply: float | None
    top10_share: float | None
    token_accounts: int | None = None

    @property
    def ok(self) -> bool:
        return self.supply is not None


class SolanaError(RuntimeError):
    pass


def rpc_url() -> str:
    return os.environ.get("SOLANA_RPC_URL", DEFAULT_RPC).strip() or DEFAULT_RPC


def _call(method: str, params: list[Any], *, timeout: int = 60, retries: int = 3) -> Any:
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode("utf-8")
    last_error: Exception | None = None

    for attempt in range(retries):
        request = urllib.request.Request(
            rpc_url(),
            data=body,
            headers={"Content-Type": "application/json", "User-Agent": USER_AGENT},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                payload = json.loads(response.read().decode("utf-8"))
            if "error" in payload:
                raise SolanaError(str(payload["error"])[:300])
            return payload.get("result")
        except urllib.error.HTTPError as exc:
            last_error = exc
            try:
                exc.read()
            except Exception:  # noqa: BLE001 - body is already unusable
                pass
            wait = 5.0 * (attempt + 1) if exc.code == 429 else 1.5 * (attempt + 1)
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, SolanaError) as exc:
            last_error = exc
            wait = 1.5 * (attempt + 1)

        if attempt < retries - 1:
            time.sleep(wait)

    raise SolanaError(f"RPC {method} failed: {last_error}")


def _mint_info(mint: str) -> tuple[str | None, int | None, int | None]:
    """Return (owner program, decimals, raw supply) for a mint."""

    try:
        result = _call("getAccountInfo", [mint, {"encoding": "jsonParsed"}]) or {}
        value = result.get("value") or {}
        owner = value.get("owner")
        data = value.get("data")
        parsed = data.get("parsed") if isinstance(data, dict) else None
        info = parsed.get("info") if isinstance(parsed, dict) else None
        if isinstance(info, dict):
            decimals = int(info["decimals"]) if info.get("decimals") is not None else None
            raw = int(info["supply"]) if info.get("supply") is not None else None
            if raw is not None:
                return owner, decimals, raw
    except (SolanaError, TypeError, ValueError, KeyError):
        pass

    try:
        result = _call("getTokenSupply", [mint]) or {}
        value = result.get("value") or {}
        decimals = int(value["decimals"]) if value.get("decimals") is not None else None
        raw = int(value["amount"]) if value.get("amount") is not None else None
        return None, decimals, raw
    except (SolanaError, TypeError, ValueError, KeyError):
        return None, None, None


def _top10_from_accounts(mint: str, programs: list[str], supply_raw: int | None) -> tuple[float | None, int | None]:
    """Enumerate token accounts for `mint` and return top-10 share and count."""

    for program in programs:
        options: dict[str, Any] = {
            "encoding": "base64",
            "dataSlice": {"offset": 64, "length": 8},
            "filters": [{"memcmp": {"offset": 0, "bytes": mint}}],
        }
        if program == TOKEN_PROGRAM_ID:
            options["filters"].insert(0, {"dataSize": 165})
        try:
            accounts = _call("getProgramAccounts", [program, options], timeout=90, retries=2)
        except SolanaError:
            continue
        if not isinstance(accounts, list) or not accounts:
            continue

        amounts: list[int] = []
        for account in accounts:
            if not isinstance(account, dict):
                continue
            data = (account.get("account") or {}).get("data")
            if not isinstance(data, list) or not data or not data[0]:
                continue
            try:
                raw = base64.b64decode(data[0])
            except (ValueError, TypeError):
                continue
            if len(raw) >= 8:
                amounts.append(int.from_bytes(raw[:8], "little"))

        if not amounts:
            continue
        if supply_raw is None or supply_raw <= 0:
            return None, len(amounts)
        top10 = sum(sorted(amounts, reverse=True)[:10])
        share = max(0.0, min(1.0, top10 / supply_raw))
        return share, len(amounts)

    return None, None


def token_onchain(
    mint: str,
    *,
    cache_dir: Path | None = None,
    ttl: int = ONCHAIN_TTL,
    force: bool = False,
) -> TokenOnchain:
    """Return supply and top-10 token-account share for an SPL mint."""

    if cache_dir is not None and not force:
        cached = read_cache(cache_dir, f"onchain:{mint}", ttl)
        if isinstance(cached, dict) and cached.get("mint") == mint:
            try:
                return TokenOnchain(**cached)
            except TypeError:
                pass

    owner, decimals, supply_raw = _mint_info(mint)

    programs: list[str] = []
    if owner in {TOKEN_PROGRAM_ID, TOKEN_2022_PROGRAM_ID}:
        programs.append(owner)
    for program in (TOKEN_PROGRAM_ID, TOKEN_2022_PROGRAM_ID):
        if program not in programs:
            programs.append(program)

    top10_share, accounts = _top10_from_accounts(mint, programs, supply_raw)
    supply = supply_raw / (10**decimals) if supply_raw is not None and decimals is not None else None

    result = TokenOnchain(
        mint=mint,
        decimals=decimals,
        supply=supply,
        top10_share=top10_share,
        token_accounts=accounts,
    )
    if cache_dir is not None and result.supply is not None:
        write_cache(cache_dir, f"onchain:{mint}", asdict(result))
    return result
