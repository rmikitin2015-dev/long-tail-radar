# Long Tail Radar

A liquidity-quality radar for the long tail of Solana tokens. It combines **CoinGecko API** market data with **Solana onchain** supply and holder concentration, then ranks every token from 0 to 100 instead of showing another price table.

Built for the **Long Tail: Coingecko API Hackathon on Solana** (Analytics, Data & Media track).

![Long Tail Radar dashboard](docs/dashboard.png)

## Why

Market-cap tables treat a $4M token with $1M of daily volume the same as a $4M token that trades $2k a day. The long tail is where that difference matters most: thin liquidity, wash trading, unlock overhangs and a handful of wallets holding most of the supply are invisible in a simple ranking.

Long Tail Radar makes those risks explicit:

- **Liquidity quality** — turnover, trend, drawdown, FDV overhang, onchain concentration.
- **Risk flags** — `thin-liquidity`, `wash-risk`, `concentrated`, `fdv-overhang`, `heavy-drawdown`, `volatile-24h`.
- **Self-contained report** — one HTML file with search, tier filters, sortable columns, sparklines and CSV export. No server, no build step.
- **Zero third-party dependencies** — Python standard library only.

## Screenshots

| Full radar | Method and flags |
|---|---|
| ![Radar table](docs/radar-table.png) | ![Method](docs/method.png) |

## Quick start

Requirements: **Python 3.10+** (tested on 3.14) and an internet connection.

```bash
git clone https://github.com/rmikitin2015-dev/long-tail-radar.git
cd long-tail-radar

python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
# source .venv/bin/activate

copy .env.example .env      # Windows
# cp .env.example .env      # macOS / Linux
```

The tool works without any API key using the public CoinGecko API and the public Solana RPC. For a stable demo, put a free CoinGecko Demo key and a Solana RPC endpoint in `.env`:

```dotenv
COINGECKO_API_KEY=your_key_here
COINGECKO_PLAN=demo
SOLANA_RPC_URL=https://api.mainnet-beta.solana.com
```

Generate the report:

```bash
python -m longtail.cli
```

Open `dist/index.html` in a browser. The same run writes `dist/radar.csv` and `dist/radar.json`.

### CLI options

| Option | Default | Meaning |
|---|---|---|
| `--pages` | `2` | CoinGecko market pages of 250 coins (2 → up to 500) |
| `--max-rank` | `100` | Tokens ranked below this are treated as long tail |
| `--onchain` | `20` | How many top tokens get Solana RPC enrichment |
| `--limit` | `150` | Rows rendered in the HTML table |
| `--category` | `solana-ecosystem` | CoinGecko category slug |
| `--out` | `dist` | Output directory |
| `--refresh` | off | Ignore the on-disk cache |
| `--no-onchain` | off | Skip Solana RPC enrichment |
| `--json` | off | Print a machine-readable summary |

Examples:

```bash
# Fast run without RPC calls
python -m longtail.cli --no-onchain

# Deeper scan with 12 onchain-enriched tokens
python -m longtail.cli --pages 3 --onchain 12 --limit 200
```

## How CoinGecko API is used

The scanner calls `GET /api/v3/coins/markets` with:

- `vs_currency=usd`
- `category=solana-ecosystem`
- `order=market_cap_desc`, `per_page=250`, paginated by `--pages`
- `sparkline=true` and `price_change_percentage=24h,7d,30d`

From each row it uses price, market cap, FDV, 24h volume, ATH change, 7-day sparkline and the three change percentages. Tokens ranked in the top 100 by market cap and stablecoins are excluded; the rest are scored.

A second call, `GET /api/v3/coins/list?include_platform=true&status=active`, maps CoinGecko ids to Solana mint addresses. This mapping is cached for 12 hours so the big list is downloaded once.

With `COINGECKO_API_KEY` set, the client picks the right header automatically: `x-cg-demo-api-key` for `COINGECKO_PLAN=demo`, `x-cg-pro-api-key` for `pro` or `analyst`. Without a key it uses the public API and its stricter rate limits. Responses are cached on disk for 10 minutes, with retries and backoff for transient failures.

All market data is attributed to CoinGecko in the report footer and in this README, following the CoinGecko attribution guide.

## How Solana is used

Each top token is enriched with two RPC calls:

1. **`getAccountInfo`** on the mint (jsonParsed) returns the token program owner, decimals and raw supply. This distinguishes the original SPL Token program from Token-2022.
2. **`getProgramAccounts`** on the token program, filtered by mint (`memcmp` at offset 0), returns every token account. A `dataSlice` of 8 bytes at offset 64 keeps the response small: that is the little-endian `u64` amount in the SPL token account layout.
3. The top 10 accounts by amount are summed and divided by supply. The result is the **top-10 token-account share**, shown in the table and scored as concentration risk.

The public Solana RPC rate-limits `getTokenLargestAccounts`, so enumerating token accounts is both more portable and more transparent. For mints owned by Token-2022 the scanner uses the Token-2022 program and skips the fixed 165-byte size filter, because extension accounts are larger. Results are cached for 6 hours.

Limitations, stated plainly:

- Top-10 is measured over **token accounts**, not unique owners. One wallet can own several accounts.
- Liquidity pools and program-controlled accounts are included. The share is an upper bound on insider concentration, not proof of it.
- A failed RPC call leaves the concentration component neutral (7.5 / 15) and shows `—` in the table; the rest of the score still works.

## Scoring

| Component | Points | Signal |
|---|---:|---|
| Turnover (24h volume / market cap) | 30 | A live market; wash-trading extremes are penalised |
| 7-day trend | 20 | Momentum without chasing one candle |
| Distance from ATH | 20 | A token 95% below its high needs a reason to exist |
| FDV overhang | 15 | Fully diluted valuation vs today's market cap |
| Onchain concentration | 15 | Top-10 token accounts as a share of supply |

Tiers: **A** ≥ 70, **B** ≥ 55, **C** ≥ 40, **D** below 40. Flags are independent of the score, so a high-scoring token can still carry a warning.

The score is a screening tool, not investment advice and not a price prediction.

## Tests

```bash
python -m unittest discover -s tests -v
```

The suite covers number parsing, stablecoin detection, turnover, filtering, score bounds, concentration, ranking, summary aggregation, HTML escaping and CSV output.

## Project structure

```
longtail/
  cli.py         command line entry point, orchestration, scanning
  coingecko.py   market data and mint-address lookup
  solana.py      SPL / Token-2022 supply and top-account enumeration
  scoring.py     metrics, flags, tiers, summary
  report.py      self-contained HTML, CSV and JSON output
  http.py        retries, timeouts, on-disk cache
tests/
  test_longtail.py
docs/            screenshots used in this README
```

## What was built during the hackathon

This is a new project. Everything in the repository was written during the Long Tail build window (1–15 December 2026), starting on 6 December 2026:

- the CoinGecko client with pagination, key-header selection and caching;
- the Solana SPL/Token-2022 account enumeration and concentration calculation;
- the scoring model, risk flags and tiering;
- the self-contained HTML report with search, filters, sorting and sparklines;
- CSV/JSON exports, the CLI, tests and these screenshots.

No template, starter kit or pre-existing application was used.

## Demo

[Watch the 42-second demo on X](https://x.com/cryptonator1111/status/2129857474656354686) — a captioned walkthrough of the dashboard, tier filter, search and the onchain concentration signal. The same file is included as [docs/demo.mp4](docs/demo.mp4).

## License

MIT — see [LICENSE](LICENSE).

---

**Need this for your own data?** I build Python scrapers, Telegram bots and automated HTML/CSV reports as fixed-price projects — see [my Fiverr gig](https://www.fiverr.com/u_38c4531970ad/build-a-python-scraper-telegram-bot-or-automated-report) or write to r.mikitin2015@gmail.com.


## MCP demo

`mcp-demo/` contains a FastMCP server (`pipeline_stats`, `search_tokens`, `get_token_risk`, `top_risky`) over a 200-token sample from this pipeline's CoinGecko cache - connect it to Claude Desktop/Code or Cursor to query the data with an AI assistant.
