"""Command line entry point for Long Tail Radar."""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .coingecko import fetch_markets, fetch_platforms, iter_unique
from .report import render_html, write_csv, write_json
from .scoring import TokenMetrics, filter_long_tail, rank_metrics, score_token, summarize
from .solana import token_onchain

ROOT = Path(__file__).resolve().parent.parent
CACHE_DIR = ROOT / ".cache"


def load_dotenv(path: Path) -> None:
    """Tiny .env loader so the tool works without python-dotenv."""

    if not path.exists():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="long-tail-radar",
        description="Liquidity-quality radar for long-tail Solana tokens.",
    )
    parser.add_argument("--pages", type=int, default=2, help="CoinGecko market pages of 250 coins (default: 2)")
    parser.add_argument("--max-rank", type=int, default=100, help="Treat tokens ranked below this as long tail (default: 100)")
    parser.add_argument("--onchain", type=int, default=20, help="How many top tokens to enrich with Solana RPC data (default: 20)")
    parser.add_argument("--limit", type=int, default=150, help="Rows rendered in the HTML table (default: 150)")
    parser.add_argument("--category", default="solana-ecosystem", help="CoinGecko category slug (default: solana-ecosystem)")
    parser.add_argument("--out", default="dist", help="Output directory (default: dist)")
    parser.add_argument("--refresh", action="store_true", help="Ignore the on-disk cache and refetch everything")
    parser.add_argument("--no-onchain", action="store_true", help="Skip Solana RPC enrichment")
    parser.add_argument("--json", action="store_true", help="Print a machine-readable summary to stdout")
    return parser


def enrich(
    rows: list[dict[str, Any]],
    metrics: list[TokenMetrics],
    *,
    count: int,
    platforms: dict[str, str],
    refresh: bool,
    cache_dir: Path,
) -> list[TokenMetrics]:
    """Re-score the top `count` tokens with onchain supply and holder data."""

    if count <= 0:
        return metrics
    by_id = {str(row.get("id", "")): row for row in rows}
    updated: list[TokenMetrics] = []
    for index, metric in enumerate(metrics):
        if index >= count:
            updated.append(metric)
            continue
        mint = platforms.get(metric.id)
        if not mint:
            updated.append(metric)
            continue
        onchain = token_onchain(mint, cache_dir=cache_dir, force=refresh)
        updated.append(score_token(by_id.get(metric.id, {}), onchain))
    return rank_metrics(updated)


def print_table(metrics: list[TokenMetrics], summary: dict[str, Any], out_dir: Path) -> None:
    print()
    print(f"Scanned {summary['count']} long-tail Solana tokens")
    print(f"Market cap ${summary['total_market_cap']:,.0f} | 24h volume ${summary['total_volume']:,.0f} | flagged {summary['flagged']}")
    print()
    print(f"{'#':>2}  {'TIER':<4} {'SCORE':>5}  {'SYMBOL':<10} {'PRICE':>12} {'24H':>8} {'MCAP':>12}  FLAGS")
    for index, metric in enumerate(metrics[:15], start=1):
        price = f"${metric.price:,.6f}" if metric.price is not None and metric.price < 0.01 else (
            f"${metric.price:,.2f}" if metric.price is not None else "—"
        )
        change = f"{metric.change_24h:+.1f}%" if metric.change_24h is not None else "—"
        mcap = f"${metric.market_cap:,.0f}" if metric.market_cap is not None else "—"
        flags = ",".join(metric.flags) or "clean"
        print(f"{index:>2}  {metric.tier:<4} {metric.score:>5.1f}  {metric.symbol[:10]:<10} {price:>12} {change:>8} {mcap:>12}  {flags}")
    print()
    print(f"Report: {out_dir / 'index.html'}")


def main(argv: list[str] | None = None) -> int:
    load_dotenv(ROOT / ".env")
    args = build_parser().parse_args(argv)

    cache_dir = CACHE_DIR
    out_dir = Path(args.out)
    if not out_dir.is_absolute():
        out_dir = ROOT / out_dir

    try:
        rows = iter_unique(
            fetch_markets(
                pages=args.pages,
                category=args.category,
                cache_dir=cache_dir,
                force=args.refresh,
            )
        )
    except Exception as exc:  # noqa: BLE001 - CLI must explain failures plainly
        print(f"Failed to fetch CoinGecko market data: {exc}", file=sys.stderr)
        print("Check your connection, COINGECKO_API_KEY or try again later.", file=sys.stderr)
        return 1

    long_tail = filter_long_tail(rows, max_rank=args.max_rank)
    if not long_tail:
        print(
            f"No tokens matched: category={args.category!r}, max_rank={args.max_rank}. "
            "Try a larger --pages value or a lower --max-rank.",
            file=sys.stderr,
        )
        return 2

    metrics = rank_metrics(score_token(row) for row in long_tail)

    if not args.no_onchain:
        try:
            platforms = fetch_platforms(cache_dir=cache_dir, force=args.refresh)
        except Exception as exc:  # noqa: BLE001 - enrichment is best effort
            print(f"Warning: could not load Solana mint addresses ({exc}); continuing without onchain data.", file=sys.stderr)
            platforms = {}
        if platforms:
            metrics = enrich(
                long_tail,
                metrics,
                count=args.onchain,
                platforms=platforms,
                refresh=args.refresh,
                cache_dir=cache_dir,
            )

    summary = summarize(metrics)
    generated_at = datetime.now(timezone.utc)

    out_dir.mkdir(parents=True, exist_ok=True)
    html_text = render_html(metrics, summary, generated_at=generated_at, limit=args.limit)
    (out_dir / "index.html").write_text(html_text, encoding="utf-8")
    write_csv(metrics, out_dir / "radar.csv")
    write_json(metrics, out_dir / "radar.json", generated_at=generated_at, summary=summary)

    if args.json:
        print(json.dumps({"summary": summary, "generated_at": generated_at.isoformat()}, indent=2))
    else:
        print_table(metrics, summary, out_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
