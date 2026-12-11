"""Long Tail Radar MCP demo server.

Exposes a small, read-only slice of CoinGecko market data (200 tokens,
sample taken from the Long Tail Radar cache, Dec 2026) as MCP tools that
any MCP client (Claude Desktop, Claude Code, Cursor, ...) can call.

Demo heuristics only - not financial advice. The production Long Tail
Radar (github.com/rmikitin2015-dev/long-tail-radar) additionally uses
onchain concentration (top-10 holders, mint authority) and tiering.
"""

import json
from pathlib import Path

from fastmcp import FastMCP

mcp = FastMCP("long-tail-radar-demo")

DATA_PATH = Path(__file__).parent / "sample_data.json"
TOKENS = json.loads(DATA_PATH.read_text(encoding="utf-8"))


def _num(v):
    return v if isinstance(v, (int, float)) else 0


def demo_flags(t):
    flags = []
    if _num(t.get("total_volume")) < 10_000:
        flags.append("low_liquidity_24h_volume_lt_10000")
    if _num(t.get("price_change_percentage_24h")) < -20:
        flags.append("sharp_drop_24h")
    if _num(t.get("ath_change_percentage")) < -80:
        flags.append("far_below_ath")
    if _num(t.get("price_change_percentage_30d_in_currency")) < -50:
        flags.append("steep_drop_30d")
    return flags


@mcp.tool()
def pipeline_stats() -> dict:
    """Summary stats for the demo dataset: token count, coverage dates and medians."""
    changes = sorted(_num(t.get("price_change_percentage_24h")) for t in TOKENS)
    median = changes[len(changes) // 2] if changes else 0
    return {
        "total_tokens": len(TOKENS),
        "data_source": "CoinGecko markets cache sample (Long Tail Radar, Dec 2026)",
        "latest_update": max((t.get("last_updated") or "" for t in TOKENS), default=None),
        "median_price_change_24h_pct": median,
        "tokens_with_demo_flags": sum(1 for t in TOKENS if demo_flags(t)),
    }


@mcp.tool()
def search_tokens(query: str, limit: int = 10) -> list:
    """Search demo tokens by symbol, name or id substring (case-insensitive).

    Args:
        query: Text to match against symbol, name or id.
        limit: Maximum number of results (1-50).
    """
    q = query.strip().lower()
    out = []
    for t in TOKENS:
        hay = f"{t.get('symbol','')} {t.get('name','')} {t.get('id','')}".lower()
        if q in hay:
            out.append({
                "symbol": t.get("symbol"),
                "name": t.get("name"),
                "price_usd": t.get("current_price"),
                "market_cap": t.get("market_cap"),
                "change_24h_pct": t.get("price_change_percentage_24h"),
            })
        if len(out) >= max(1, min(limit, 50)):
            break
    return out


@mcp.tool()
def get_token_risk(symbol: str) -> dict:
    """Get one token by exact symbol with demo risk flags (low liquidity, sharp drops, far below ATH).

    Args:
        symbol: Exact token symbol, e.g. 'curr'. Use search_tokens if unsure.
    """
    s = symbol.strip().lower()
    for t in TOKENS:
        if (t.get("symbol") or "").lower() == s:
            return {
                "symbol": t.get("symbol"),
                "name": t.get("name"),
                "price_usd": t.get("current_price"),
                "market_cap": t.get("market_cap"),
                "rank": t.get("market_cap_rank"),
                "volume_24h": t.get("total_volume"),
                "change_24h_pct": t.get("price_change_percentage_24h"),
                "change_30d_pct": t.get("price_change_percentage_30d_in_currency"),
                "from_ath_pct": t.get("ath_change_percentage"),
                "demo_risk_flags": demo_flags(t),
                "note": "Demo heuristics on a 200-token sample. Not financial advice.",
            }
    return {
        "error": f"No token with symbol '{symbol}' in the demo sample.",
        "suggestion": "Call search_tokens with a partial name or symbol to find candidates first.",
    }


@mcp.tool()
def top_risky(limit: int = 10) -> list:
    """List the riskiest demo tokens by number of demo flags, then deepest drop from ATH.

    Args:
        limit: Maximum number of results (1-50).
    """
    ranked = sorted(
        TOKENS,
        key=lambda t: (-len(demo_flags(t)), _num(t.get("ath_change_percentage"))),
    )
    out = []
    for t in ranked:
        flags = demo_flags(t)
        if not flags:
            break
        out.append({
            "symbol": t.get("symbol"),
            "name": t.get("name"),
            "demo_risk_flags": flags,
            "from_ath_pct": t.get("ath_change_percentage"),
            "change_24h_pct": t.get("price_change_percentage_24h"),
        })
        if len(out) >= max(1, min(limit, 50)):
            break
    return out


if __name__ == "__main__":
    mcp.run()
