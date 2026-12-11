# Long Tail Radar MCP Demo

A small MCP (Model Context Protocol) server built with **FastMCP** that exposes
Long Tail Radar market data as tools any MCP client (Claude Desktop, Claude Code,
Cursor, and others) can call: search tokens, inspect one token's demo risk
flags, list the riskiest tokens, and get dataset stats.

Data: `sample_data.json` — 200 tokens slimmed from a real CoinGecko markets
cache captured by the Long Tail Radar pipeline (Dec 2026). Demo risk flags are
simple heuristics (low 24h volume, sharp 24h/30d drops, far below ATH) for
demonstration only — not financial advice. The production pipeline also uses
onchain concentration/decentralization signals and tiering:
https://github.com/rmikitin2015-dev/long-tail-radar

## Run it (stdio)

```
pip install fastmcp
python server.py
```

## Connect from Claude Desktop / Claude Code

Claude Desktop config (`claude_desktop_config.json`):

```json
{
  "mcpServers": {
    "long-tail-radar": {
      "command": "python",
      "args": ["C:/path/to/mcp-long-tail-demo/server.py"]
    }
  }
}
```

Claude Code:

```
claude mcp add long-tail-radar -- python C:/path/to/mcp-long-tail-demo/server.py
```

## Tools

| Tool | What it does |
|---|---|
| `pipeline_stats()` | Dataset size, coverage date, median 24h change, flagged count |
| `search_tokens(query, limit=10)` | Find tokens by symbol/name/id substring |
| `get_token_risk(symbol)` | One token with demo risk flags |
| `top_risky(limit=10)` | Riskiest tokens first (by flag count, then drop from ATH) |

## Test

```
python test_client.py
```

Lists tools and calls each of them against the bundled sample data.
