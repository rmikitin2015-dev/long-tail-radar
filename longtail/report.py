"""Self-contained HTML, CSV and JSON output for Long Tail Radar."""

from __future__ import annotations

import csv
import html
import json
from dataclasses import asdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from .scoring import TokenMetrics

GREEN = "#1dbf73"
RED = "#f87171"
AMBER = "#fbbf24"


def fmt_money(value: float | None, *, compact: bool = True) -> str:
    if value is None:
        return "—"
    number = float(value)
    sign = "-" if number < 0 else ""
    number = abs(number)
    if compact:
        for unit, size in (("B", 1e9), ("M", 1e6), ("K", 1e3)):
            if number >= size:
                return f"{sign}${number / size:,.1f}{unit}"
        return f"{sign}${number:,.0f}"
    return f"{sign}${number:,.2f}"


def fmt_price(value: float | None) -> str:
    if value is None:
        return "—"
    if value >= 1000:
        return f"${value:,.0f}"
    if value >= 1:
        return f"${value:,.2f}"
    if value >= 0.01:
        return f"${value:,.4f}"
    return f"${value:,.6f}"


def fmt_pct(value: float | None) -> str:
    if value is None:
        return "—"
    return f"{value:+.1f}%"


def fmt_share(value: float | None) -> str:
    if value is None:
        return "—"
    return f"{value * 100:.1f}%"


def fmt_ratio(value: float | None) -> str:
    if value is None:
        return "—"
    return f"{value:.2f}×"


def pct_class(value: float | None) -> str:
    if value is None:
        return "flat"
    return "up" if value > 0 else ("down" if value < 0 else "flat")


def sparkline_svg(prices: list[float], *, width: int = 128, height: int = 34) -> str:
    if len(prices) < 2:
        return '<svg class="spark" viewBox="0 0 128 34" aria-hidden="true"></svg>'
    low, high = min(prices), max(prices)
    span = high - low or 1.0
    step = width / (len(prices) - 1)
    points = []
    for index, price in enumerate(prices):
        x = index * step
        y = height - 3 - ((price - low) / span) * (height - 6)
        points.append(f"{x:.1f},{y:.1f}")
    color = GREEN if prices[-1] >= prices[0] else RED
    return (
        f'<svg class="spark" viewBox="0 0 {width} {height}" preserveAspectRatio="none" aria-hidden="true">'
        f'<polyline points="{" ".join(points)}" fill="none" stroke="{color}" stroke-width="1.6" '
        f'stroke-linecap="round" stroke-linejoin="round"/></svg>'
    )


def tier_class(tier: str) -> str:
    return f"tier tier-{tier.lower()}"


def flag_label(flag: str) -> str:
    return flag.replace("-", " ")


def _coin_link(metric: TokenMetrics) -> str:
    name = html.escape(metric.name)
    symbol = html.escape(metric.symbol)
    if metric.mint:
        url = f"https://solscan.io/token/{html.escape(metric.mint)}"
        return f'<a href="{url}" target="_blank" rel="noopener">{name} <span class="sym">{symbol}</span></a>'
    return f"{name} <span class=\"sym\">{symbol}</span>"


def _row(metric: TokenMetrics) -> str:
    flags = "".join(f'<span class="flag">{html.escape(flag_label(flag))}</span>' for flag in metric.flags)
    if not flags:
        flags = '<span class="flag flag-ok">clean</span>'
    rank = f"#{metric.market_cap_rank}" if metric.market_cap_rank else "unranked"
    search = html.escape(f"{metric.name} {metric.symbol} {metric.id}".lower(), quote=True)
    return f"""
    <tr data-search="{search}" data-score="{metric.score}" data-mcap="{metric.market_cap or 0}"
        data-volume="{metric.volume_24h or 0}" data-change="{metric.change_24h if metric.change_24h is not None else -999}"
        data-week="{metric.change_7d if metric.change_7d is not None else -999}"
        data-turnover="{metric.turnover if metric.turnover is not None else -1}"
        data-tier="{metric.tier}" data-flags="{1 if metric.flags else 0}">
      <td class="coin"><div class="coin-name">{_coin_link(metric)}</div><div class="rank">{rank}</div></td>
      <td class="num">{fmt_price(metric.price)}</td>
      <td class="num {pct_class(metric.change_24h)}">{fmt_pct(metric.change_24h)}</td>
      <td class="num {pct_class(metric.change_7d)}">{fmt_pct(metric.change_7d)}</td>
      <td class="num">{sparkline_svg(metric.sparkline)}</td>
      <td class="num">{fmt_money(metric.market_cap)}</td>
      <td class="num">{fmt_money(metric.volume_24h)}</td>
      <td class="num">{fmt_ratio(metric.turnover)}</td>
      <td class="num">{fmt_ratio(metric.fdv_ratio)}</td>
      <td class="num">{fmt_share(metric.top10_share)}</td>
      <td class="num">{fmt_pct(-metric.drawdown) if metric.drawdown is not None else "—"}</td>
      <td class="num"><span class="{tier_class(metric.tier)}">{metric.tier}</span>
          <strong>{metric.score:.0f}</strong><div class="scorebar"><i style="width:{metric.score:.0f}%"></i></div></td>
      <td class="flags">{flags}</td>
    </tr>"""


def _leader_card(metric: TokenMetrics, place: int) -> str:
    flags = "".join(f'<span class="flag">{html.escape(flag_label(flag))}</span>' for flag in metric.flags[:3])
    return f"""
    <article class="leader">
      <div class="leader-top"><span class="place">#{place}</span><span class="{tier_class(metric.tier)}">{metric.tier} · {metric.score:.0f}</span></div>
      <h3>{html.escape(metric.symbol)} <small>{html.escape(metric.name)}</small></h3>
      <div class="leader-metrics">
        <div><span>Price</span><strong>{fmt_price(metric.price)}</strong></div>
        <div><span>24h</span><strong class="{pct_class(metric.change_24h)}">{fmt_pct(metric.change_24h)}</strong></div>
        <div><span>7d</span><strong class="{pct_class(metric.change_7d)}">{fmt_pct(metric.change_7d)}</strong></div>
        <div><span>Turnover</span><strong>{fmt_ratio(metric.turnover)}</strong></div>
      </div>
      <div class="leader-flags">{flags or '<span class="flag flag-ok">no red flags</span>'}</div>
    </article>"""


def render_html(
    metrics: list[TokenMetrics],
    summary: dict[str, Any],
    *,
    generated_at: datetime | None = None,
    title: str = "Long Tail Radar",
    limit: int = 150,
) -> str:
    generated_at = generated_at or datetime.now(timezone.utc)
    shown = metrics[:limit]
    leaders = metrics[:6]
    rows = "\n".join(_row(item) for item in shown)
    cards = "\n".join(_leader_card(item, index + 1) for index, item in enumerate(leaders))
    median = summary.get("median_turnover")
    tiers = summary.get("tiers", {})

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)} — Long Tail Analytics</title>
<meta name="description" content="A liquidity-quality radar for long-tail Solana tokens, built with CoinGecko API and Solana RPC.">
<style>
:root {{
  --bg:#0b1220; --panel:#121c2e; --panel2:#16233a; --line:#24324d;
  --text:#f5f7fa; --muted:#94a3b8; --green:#1dbf73; --red:#f87171;
  --amber:#fbbf24; --blue:#60a5fa;
}}
* {{ box-sizing:border-box; }}
html {{ scroll-behavior:smooth; }}
body {{
  margin:0; background:
    radial-gradient(900px 500px at 85% -10%, rgba(29,191,115,.14), transparent 60%),
    radial-gradient(700px 400px at -10% 10%, rgba(96,165,250,.12), transparent 55%),
    var(--bg);
  color:var(--text); font:15px/1.55 "Segoe UI", system-ui, -apple-system, sans-serif;
  -webkit-font-smoothing:antialiased;
}}
a {{ color:inherit; text-decoration:none; }}
a:hover {{ color:var(--green); }}
.wrap {{ max-width:1280px; margin:0 auto; padding:28px 22px 60px; }}
header.hero {{ display:flex; flex-wrap:wrap; gap:18px; align-items:flex-end; justify-content:space-between; padding:8px 0 26px; }}
.brand {{ display:flex; gap:14px; align-items:center; }}
.logo {{ width:46px; height:46px; border-radius:14px; background:linear-gradient(145deg,#1dbf73,#0f7a4a);
  display:grid; place-items:center; font-weight:800; font-size:20px; color:#04140c; box-shadow:0 8px 30px rgba(29,191,115,.35); }}
h1 {{ margin:0; font-size:30px; letter-spacing:-.02em; }}
.tag {{ margin:4px 0 0; color:var(--muted); font-size:14px; }}
.meta {{ color:var(--muted); font-size:13px; text-align:right; }}
.pill {{ display:inline-flex; gap:6px; align-items:center; padding:6px 12px; border:1px solid var(--line);
  border-radius:999px; background:rgba(18,28,46,.7); font-size:12px; color:var(--muted); }}
.grid {{ display:grid; grid-template-columns:repeat(5,1fr); gap:14px; margin:8px 0 34px; }}
.card {{ background:linear-gradient(180deg,var(--panel2),var(--panel)); border:1px solid var(--line);
  border-radius:16px; padding:16px 18px; }}
.card span {{ color:var(--muted); font-size:12px; text-transform:uppercase; letter-spacing:.08em; }}
.card strong {{ display:block; font-size:24px; margin-top:6px; letter-spacing:-.02em; }}
.card small {{ color:var(--muted); }}
h2 {{ font-size:19px; margin:34px 0 14px; letter-spacing:-.01em; }}
.leaders {{ display:grid; grid-template-columns:repeat(3,1fr); gap:14px; }}
.leader {{ background:linear-gradient(180deg,var(--panel2),var(--panel)); border:1px solid var(--line);
  border-radius:16px; padding:16px 18px; position:relative; overflow:hidden; }}
.leader::after {{ content:""; position:absolute; inset:auto -30% -60% auto; width:180px; height:180px;
  background:radial-gradient(circle,rgba(29,191,115,.18),transparent 65%); }}
.leader-top {{ display:flex; justify-content:space-between; align-items:center; }}
.place {{ color:var(--muted); font-size:12px; }}
.leader h3 {{ margin:10px 0 12px; font-size:22px; }}
.leader h3 small {{ display:block; font-size:12px; color:var(--muted); font-weight:400; margin-top:2px; }}
.leader-metrics {{ display:grid; grid-template-columns:repeat(4,1fr); gap:8px; }}
.leader-metrics span {{ display:block; color:var(--muted); font-size:11px; }}
.leader-metrics strong {{ font-size:14px; }}
.leader-flags {{ margin-top:12px; display:flex; flex-wrap:wrap; gap:6px; }}
.controls {{ display:flex; flex-wrap:wrap; gap:10px; align-items:center; margin:0 0 12px; }}
.search {{ flex:1 1 260px; min-width:220px; background:var(--panel); border:1px solid var(--line);
  color:var(--text); border-radius:10px; padding:10px 14px; font-size:14px; outline:none; }}
.search:focus {{ border-color:var(--green); }}
.btn {{ background:var(--panel); border:1px solid var(--line); color:var(--text); border-radius:10px;
  padding:9px 14px; font-size:13px; cursor:pointer; }}
.btn:hover {{ border-color:var(--green); }}
.btn.active {{ background:rgba(29,191,115,.16); border-color:var(--green); color:var(--green); }}
.toggle {{ display:flex; gap:8px; align-items:center; color:var(--muted); font-size:13px; cursor:pointer; }}
.toggle input {{ accent-color:var(--green); }}
.tablewrap {{ border:1px solid var(--line); border-radius:14px; overflow:auto; max-height:760px; background:var(--panel); }}
table {{ border-collapse:collapse; width:100%; min-width:1080px; font-size:13px; }}
thead th {{ position:sticky; top:0; z-index:2; background:#0f1929; color:var(--muted); font-weight:600;
  text-align:right; padding:11px 12px; border-bottom:1px solid var(--line); white-space:nowrap; cursor:pointer; user-select:none; }}
thead th:first-child {{ text-align:left; }}
thead th:hover {{ color:var(--text); }}
tbody td {{ padding:10px 12px; border-bottom:1px solid rgba(36,50,77,.6); text-align:right; white-space:nowrap; }}
tbody tr:hover {{ background:rgba(29,191,115,.05); }}
td.coin {{ text-align:left; white-space:normal; min-width:170px; }}
.coin-name {{ font-weight:600; }}
.sym {{ color:var(--muted); font-size:11px; font-weight:500; margin-left:4px; }}
.rank {{ color:var(--muted); font-size:11px; }}
.num {{ font-variant-numeric:tabular-nums; }}
.up {{ color:var(--green); }}
.down {{ color:var(--red); }}
.flat {{ color:var(--muted); }}
.spark {{ width:110px; height:30px; display:block; }}
td.flags {{ text-align:left; white-space:normal; max-width:230px; }}
.flag {{ display:inline-block; font-size:10px; padding:2px 7px; border-radius:999px; margin:2px 3px 2px 0;
  background:rgba(251,191,36,.12); color:var(--amber); border:1px solid rgba(251,191,36,.25); }}
.flag-ok {{ background:rgba(29,191,115,.1); color:var(--green); border-color:rgba(29,191,115,.25); }}
.tier {{ display:inline-block; padding:2px 8px; border-radius:6px; font-size:11px; font-weight:700; margin-right:6px; }}
.tier-a {{ background:rgba(29,191,115,.16); color:var(--green); }}
.tier-b {{ background:rgba(96,165,250,.16); color:var(--blue); }}
.tier-c {{ background:rgba(251,191,36,.14); color:var(--amber); }}
.tier-d {{ background:rgba(248,113,113,.14); color:var(--red); }}
.scorebar {{ width:74px; height:4px; background:#0d1524; border-radius:99px; margin:5px 0 0 auto; overflow:hidden; }}
.scorebar i {{ display:block; height:100%; background:linear-gradient(90deg,#0f7a4a,var(--green)); }}
.method {{ margin-top:36px; display:grid; grid-template-columns:1.4fr 1fr; gap:18px; }}
.method .card {{ padding:20px 22px; }}
.method h3 {{ margin:0 0 8px; font-size:16px; }}
.method p, .method li {{ color:var(--muted); font-size:13px; }}
.method ul {{ margin:8px 0 0; padding-left:18px; }}
footer {{ margin-top:34px; color:var(--muted); font-size:12px; display:flex; flex-wrap:wrap; gap:10px 22px;
  justify-content:space-between; border-top:1px solid var(--line); padding-top:18px; }}
@media (max-width:1100px) {{ .grid {{ grid-template-columns:repeat(3,1fr); }} .leaders {{ grid-template-columns:repeat(2,1fr); }} }}
@media (max-width:720px) {{
  .grid, .leaders, .method {{ grid-template-columns:1fr; }}
  h1 {{ font-size:24px; }}
  .wrap {{ padding:18px 14px 40px; }}
  .meta {{ text-align:left; }}
}}
</style>
</head>
<body>
<div class="wrap">
  <header class="hero">
    <div class="brand">
      <div class="logo">LT</div>
      <div>
        <h1>{html.escape(title)}</h1>
        <p class="tag">Liquidity-quality radar for long-tail Solana tokens. CoinGecko market data × Solana onchain supply.</p>
      </div>
    </div>
    <div class="meta">
      <span class="pill">Generated {generated_at.strftime("%d %b %Y, %H:%M UTC")}</span><br>
      <span class="pill">Solana ecosystem · rank &gt; top 100</span>
    </div>
  </header>

  <section class="grid" aria-label="Summary">
    <div class="card"><span>Tokens scanned</span><strong>{summary.get("count", 0):,}</strong><small>{tiers.get("A", 0)} tier A · {tiers.get("B", 0)} tier B</small></div>
    <div class="card"><span>Long-tail market cap</span><strong>{fmt_money(summary.get("total_market_cap"))}</strong><small>outside the top 100</small></div>
    <div class="card"><span>24h volume</span><strong>{fmt_money(summary.get("total_volume"))}</strong><small>across scanned tokens</small></div>
    <div class="card"><span>Median turnover</span><strong>{fmt_ratio(median)}</strong><small>daily volume / market cap</small></div>
    <div class="card"><span>Risk-flagged</span><strong>{summary.get("flagged", 0):,}</strong><small>thin, concentrated or overheated</small></div>
  </section>

  <h2>Quality leaders</h2>
  <section class="leaders">{cards}</section>

  <h2>Full radar</h2>
  <div class="controls">
    <input class="search" id="search" type="search" placeholder="Search token, symbol or id…" aria-label="Search tokens">
    <button class="btn active" data-tier="all">All</button>
    <button class="btn" data-tier="A">A</button>
    <button class="btn" data-tier="B">B</button>
    <button class="btn" data-tier="C">C</button>
    <button class="btn" data-tier="D">D</button>
    <label class="toggle"><input type="checkbox" id="onlyFlags"> flagged only</label>
    <a class="btn" href="radar.csv" download>Download CSV</a>
  </div>
  <div class="tablewrap">
    <table id="radar">
      <thead>
        <tr>
          <th data-sort="search">Token</th>
          <th data-sort="price">Price</th>
          <th data-sort="change">24h</th>
          <th data-sort="week">7d</th>
          <th>7d chart</th>
          <th data-sort="mcap">Market cap</th>
          <th data-sort="volume">Volume 24h</th>
          <th data-sort="turnover">Turnover</th>
          <th>FDV / MC</th>
          <th>Top-10</th>
          <th>From ATH</th>
          <th data-sort="score">Score</th>
          <th>Flags</th>
        </tr>
      </thead>
      <tbody>{rows}</tbody>
    </table>
  </div>

  <section class="method">
    <div class="card">
      <h3>Method</h3>
      <p>The radar keeps Solana-ecosystem tokens outside the top 100 by market cap and scores each one from 0 to 100:</p>
      <ul>
        <li><b>Turnover, 30 pts</b> — 24h volume divided by market cap. Rewards a live market, penalises wash-trading extremes.</li>
        <li><b>7-day trend, 20 pts</b> — momentum without chasing a single candle.</li>
        <li><b>Distance from ATH, 20 pts</b> — a token 95% below its high needs a reason to exist.</li>
        <li><b>FDV overhang, 15 pts</b> — fully diluted valuation versus today's market cap.</li>
        <li><b>Onchain concentration, 15 pts</b> — top-10 token accounts as a share of supply, via Solana RPC.</li>
      </ul>
    </div>
    <div class="card">
      <h3>Flags</h3>
      <ul>
        <li><b>thin-liquidity</b> — under $10k of 24h volume.</li>
        <li><b>wash-risk</b> — turnover above 3× on a sub-$5M cap.</li>
        <li><b>concentrated</b> — top-10 accounts hold 60%+ of supply.</li>
        <li><b>fdv-overhang</b> — FDV at least 3× the circulating market cap.</li>
        <li><b>heavy-drawdown</b> — 7d below −40% or 95%+ below ATH.</li>
      </ul>
      <p>Not investment advice. Onchain supply and holder data are read from the public Solana RPC and cached; market data comes from CoinGecko.</p>
    </div>
  </section>

  <footer>
    <span>Market data by <a href="https://www.coingecko.com/en/api" target="_blank" rel="noopener">CoinGecko API</a>. Onchain data via Solana RPC. Built for the Long Tail hackathon.</span>
    <span>Not financial advice · {html.escape(generated_at.strftime("%Y-%m-%d"))}</span>
  </footer>
</div>
<script>
(function () {{
  const table = document.getElementById('radar');
  const tbody = table.tBodies[0];
  const rows = Array.from(tbody.rows);
  const search = document.getElementById('search');
  const onlyFlags = document.getElementById('onlyFlags');
  let tier = 'all';
  let sortKey = 'score';
  let sortDir = -1;

  function apply() {{
    const q = search.value.trim().toLowerCase();
    rows.forEach(row => {{
      const okText = !q || (row.dataset.search || '').includes(q);
      const okTier = tier === 'all' || row.dataset.tier === tier;
      const okFlags = !onlyFlags.checked || row.dataset.flags === '1';
      row.style.display = okText && okTier && okFlags ? '' : 'none';
    }});
  }}

  function sortBy(key) {{
    if (sortKey === key) sortDir *= -1; else {{ sortKey = key; sortDir = -1; }}
    const numeric = ['score','mcap','volume','change','week','turnover'].includes(key);
    rows.sort((a, b) => {{
      let av = a.dataset[key] ?? '', bv = b.dataset[key] ?? '';
      if (numeric) {{ av = parseFloat(av) || 0; bv = parseFloat(bv) || 0; }}
      if (av < bv) return -1 * sortDir;
      if (av > bv) return 1 * sortDir;
      return 0;
    }});
    rows.forEach(row => tbody.appendChild(row));
  }}

  document.querySelectorAll('[data-tier]').forEach(btn => {{
    btn.addEventListener('click', () => {{
      tier = btn.dataset.tier;
      document.querySelectorAll('[data-tier]').forEach(b => b.classList.toggle('active', b === btn));
      apply();
    }});
  }});

  document.querySelectorAll('th[data-sort]').forEach(th => {{
    th.addEventListener('click', () => sortBy(th.dataset.sort));
  }});

  search.addEventListener('input', apply);
  onlyFlags.addEventListener('change', apply);
}})();
</script>
</body>
</html>
"""


CSV_FIELDS = [
    "id", "symbol", "name", "price", "market_cap", "market_cap_rank",
    "volume_24h", "change_24h", "change_7d", "change_30d", "turnover",
    "fdv_ratio", "drawdown_from_ath", "top10_share", "onchain_supply",
    "mint", "score", "tier", "flags",
]


def write_csv(metrics: Iterable[TokenMetrics], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        writer.writeheader()
        for item in metrics:
            row = asdict(item)
            row["drawdown_from_ath"] = row.pop("drawdown", None)
            row["flags"] = "|".join(item.flags)
            row.pop("sparkline", None)
            row.pop("components", None)
            writer.writerow({key: row.get(key) for key in CSV_FIELDS})


def write_json(metrics: Iterable[TokenMetrics], path: Path, *, generated_at: datetime, summary: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "generated_at": generated_at.isoformat(),
        "summary": summary,
        "tokens": [asdict(item) for item in metrics],
    }
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
