"""Scoring and filtering for long-tail Solana tokens.

The goal is not to predict prices. It is to separate tokens with real
liquidity and a live market from dead or artificially inflated ones, and to
surface concentration risk that raw market-cap tables hide.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable

STABLECOIN_SYMBOLS = {
    "USDC",
    "USDT",
    "USDG",
    "PYUSD",
    "USDS",
    "DAI",
    "FDUSD",
    "TUSD",
    "USDE",
    "USDD",
    "USDY",
    "EURC",
    "EURT",
    "UXD",
    "UST",
}


def safe_float(value: Any, default: float | None = None) -> float | None:
    if value is None or isinstance(value, bool):
        return default
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if number != number:  # NaN
        return default
    return number


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def is_stablecoin(row: dict[str, Any]) -> bool:
    symbol = str(row.get("symbol", "")).upper()
    name = str(row.get("name", "")).upper()
    if symbol in STABLECOIN_SYMBOLS:
        return True
    if "USD" in symbol and symbol not in {"USDC", "USDT"}:
        return True
    price = safe_float(row.get("current_price"))
    if price is not None and 0.97 <= price <= 1.03 and ("USD" in symbol or "USD" in name):
        return True
    return False


def turnover_ratio(row: dict[str, Any]) -> float | None:
    volume = safe_float(row.get("total_volume"))
    market_cap = safe_float(row.get("market_cap"))
    if not volume or not market_cap or market_cap <= 0:
        return None
    return volume / market_cap


def fdv_overhang(row: dict[str, Any]) -> float | None:
    fdv = safe_float(row.get("fully_diluted_valuation"))
    market_cap = safe_float(row.get("market_cap"))
    if not fdv or not market_cap or market_cap <= 0:
        return None
    return fdv / market_cap


def drawdown_from_ath(row: dict[str, Any]) -> float | None:
    change = safe_float(row.get("ath_change_percentage"))
    if change is None:
        return None
    return max(0.0, -change)


def sparkline_prices(row: dict[str, Any]) -> list[float]:
    spark = row.get("sparkline_in_7d")
    if not isinstance(spark, dict):
        return []
    prices = spark.get("price")
    if not isinstance(prices, list):
        return []
    result: list[float] = []
    for value in prices:
        number = safe_float(value)
        if number is not None and number >= 0:
            result.append(number)
    return result


@dataclass
class TokenMetrics:
    id: str
    symbol: str
    name: str
    price: float | None
    market_cap: float | None
    market_cap_rank: int | None
    volume_24h: float | None
    change_24h: float | None
    change_7d: float | None
    change_30d: float | None
    turnover: float | None
    fdv_ratio: float | None
    drawdown: float | None
    sparkline: list[float] = field(default_factory=list)
    mint: str | None = None
    onchain_supply: float | None = None
    top10_share: float | None = None
    score: float = 0.0
    tier: str = "D"
    flags: list[str] = field(default_factory=list)
    components: dict[str, float] = field(default_factory=dict)


def score_token(row: dict[str, Any], onchain: Any | None = None) -> TokenMetrics:
    """Compute a 0-100 liquidity-quality score for one market row."""

    turnover = turnover_ratio(row)
    fdv_ratio = fdv_overhang(row)
    drawdown = drawdown_from_ath(row)
    change_7d = safe_float(row.get("price_change_percentage_7d_in_currency"))
    volume = safe_float(row.get("total_volume"))
    market_cap = safe_float(row.get("market_cap"))

    # 1) Turnover: healthy long-tail range ~0.15-1.0x per day.
    if turnover is None or turnover <= 0:
        turnover_points = 0.0
    else:
        turnover_points = min(turnover / 0.25, 1.0) * 25.0
        if 0.25 <= turnover <= 1.0:
            turnover_points += 5.0
        if turnover > 3.0:
            turnover_points -= 10.0
    turnover_points = clamp(turnover_points, 0.0, 30.0)

    # 2) 7-day trend, neutral when missing.
    if change_7d is None:
        trend_points = 8.0
    else:
        trend_points = clamp((change_7d + 40.0) / 80.0, 0.0, 1.0) * 20.0

    # 3) Distance from ATH: closer to ATH is healthier (but not the whole story).
    if drawdown is None:
        drawdown_points = 10.0
    else:
        drawdown_points = (1.0 - min(drawdown, 95.0) / 95.0) * 20.0

    # 4) FDV overhang: heavy unlocks dilute holders.
    if fdv_ratio is None or fdv_ratio <= 0:
        fdv_points = 7.5
    else:
        fdv_points = clamp(1.0 / max(fdv_ratio, 1.0), 0.0, 1.0) * 15.0

    # 5) Onchain concentration: top-10 share is a risk signal.
    top10 = safe_float(getattr(onchain, "top10_share", None)) if onchain is not None else None
    if top10 is None:
        concentration_points = 7.5
    else:
        concentration_points = (1.0 - clamp(top10, 0.0, 1.0)) * 15.0

    score = turnover_points + trend_points + drawdown_points + fdv_points + concentration_points
    score = round(clamp(score, 0.0, 100.0), 1)

    flags: list[str] = []
    if volume is None or volume < 10_000:
        flags.append("thin-liquidity")
    if turnover is not None and turnover > 3.0 and (market_cap or 0) < 5_000_000:
        flags.append("wash-risk")
    if (change_7d is not None and change_7d < -40) or (drawdown is not None and drawdown > 95):
        flags.append("heavy-drawdown")
    if top10 is not None and top10 >= 0.60:
        flags.append("concentrated")
    if fdv_ratio is not None and fdv_ratio >= 3.0:
        flags.append("fdv-overhang")
    change_24h = safe_float(row.get("price_change_percentage_24h"))
    if change_24h is not None and abs(change_24h) >= 25:
        flags.append("volatile-24h")
    if row.get("market_cap_rank") is None:
        flags.append("unranked")

    if score >= 70:
        tier = "A"
    elif score >= 55:
        tier = "B"
    elif score >= 40:
        tier = "C"
    else:
        tier = "D"

    return TokenMetrics(
        id=str(row.get("id", "")),
        symbol=str(row.get("symbol", "")).upper(),
        name=str(row.get("name", "")),
        price=safe_float(row.get("current_price")),
        market_cap=market_cap,
        market_cap_rank=row.get("market_cap_rank") if isinstance(row.get("market_cap_rank"), int) else None,
        volume_24h=volume,
        change_24h=change_24h,
        change_7d=change_7d,
        change_30d=safe_float(row.get("price_change_percentage_30d_in_currency")),
        turnover=turnover,
        fdv_ratio=fdv_ratio,
        drawdown=drawdown,
        sparkline=sparkline_prices(row)[-168:],
        mint=getattr(onchain, "mint", None) if onchain is not None else None,
        onchain_supply=safe_float(getattr(onchain, "supply", None)) if onchain is not None else None,
        top10_share=top10,
        score=score,
        tier=tier,
        flags=flags,
        components={
            "turnover": round(turnover_points, 1),
            "trend": round(trend_points, 1),
            "drawdown": round(drawdown_points, 1),
            "fdv": round(fdv_points, 1),
            "concentration": round(concentration_points, 1),
        },
    )


def filter_long_tail(
    rows: Iterable[dict[str, Any]],
    *,
    max_rank: int = 100,
    min_market_cap: float = 0.0,
    exclude_stables: bool = True,
) -> list[dict[str, Any]]:
    """Keep tokens outside the top `max_rank` of the market-cap table."""

    kept: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        if exclude_stables and is_stablecoin(row):
            continue
        rank = row.get("market_cap_rank")
        if isinstance(rank, int) and rank <= max_rank:
            continue
        market_cap = safe_float(row.get("market_cap"))
        if market_cap is None or market_cap < min_market_cap:
            continue
        kept.append(row)
    return kept


def rank_metrics(metrics: Iterable[TokenMetrics]) -> list[TokenMetrics]:
    return sorted(metrics, key=lambda item: (-item.score, -(item.volume_24h or 0), item.symbol))


def summarize(metrics: list[TokenMetrics]) -> dict[str, Any]:
    total_cap = sum(item.market_cap or 0 for item in metrics)
    total_volume = sum(item.volume_24h or 0 for item in metrics)
    turnovers = [item.turnover for item in metrics if item.turnover is not None]
    median_turnover = sorted(turnovers)[len(turnovers) // 2] if turnovers else None
    flagged = sum(1 for item in metrics if item.flags)
    tiers = {tier: sum(1 for item in metrics if item.tier == tier) for tier in "ABCD"}
    return {
        "count": len(metrics),
        "total_market_cap": total_cap,
        "total_volume": total_volume,
        "median_turnover": median_turnover,
        "flagged": flagged,
        "tiers": tiers,
    }
