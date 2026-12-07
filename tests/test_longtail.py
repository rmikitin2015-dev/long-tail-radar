"""Tests for scoring, filtering and report rendering. Run: python -m unittest -v"""

from __future__ import annotations

import unittest
from datetime import datetime, timezone

from longtail.report import render_html, write_csv
from longtail.scoring import (
    filter_long_tail,
    is_stablecoin,
    rank_metrics,
    safe_float,
    score_token,
    summarize,
    turnover_ratio,
)


def token(**overrides):
    base = {
        "id": "example-token",
        "symbol": "EXM",
        "name": "Example Token",
        "current_price": 0.42,
        "market_cap": 8_000_000,
        "market_cap_rank": 850,
        "total_volume": 1_600_000,
        "price_change_percentage_24h": 3.2,
        "price_change_percentage_7d_in_currency": 12.0,
        "price_change_percentage_30d_in_currency": 30.0,
        "fully_diluted_valuation": 12_000_000,
        "ath_change_percentage": -65.0,
        "sparkline_in_7d": {"price": [0.30, 0.35, 0.40, 0.42]},
    }
    base.update(overrides)
    return base


class TestHelpers(unittest.TestCase):
    def test_safe_float_handles_garbage(self):
        self.assertIsNone(safe_float(None))
        self.assertIsNone(safe_float("not a number"))
        self.assertIsNone(safe_float(True))
        self.assertIsNone(safe_float(float("nan")))
        self.assertEqual(safe_float("1.5"), 1.5)

    def test_turnover(self):
        self.assertAlmostEqual(turnover_ratio(token()), 0.2)
        self.assertIsNone(turnover_ratio(token(total_volume=0)))
        self.assertIsNone(turnover_ratio(token(market_cap=None)))

    def test_stablecoins(self):
        self.assertTrue(is_stablecoin({"symbol": "USDC", "name": "USD Coin", "current_price": 1.0}))
        self.assertTrue(is_stablecoin({"symbol": "USDG", "name": "Global Dollar", "current_price": 1.0}))
        self.assertFalse(is_stablecoin(token()))


class TestScoring(unittest.TestCase):
    def test_score_is_bounded(self):
        metric = score_token(token())
        self.assertGreaterEqual(metric.score, 0)
        self.assertLessEqual(metric.score, 100)
        self.assertIn(metric.tier, {"A", "B", "C", "D"})
        self.assertGreater(metric.score, 40)

    def test_thin_liquidity_flagged(self):
        metric = score_token(token(total_volume=1_000))
        self.assertIn("thin-liquidity", metric.flags)
        self.assertLess(metric.score, 60)

    def test_concentration_lowers_score(self):
        class FakeOnchain:
            mint = "So11111111111111111111111111111111111111112"
            supply = 1_000_000_000.0
            top10_share = 0.9

        clean = score_token(token())
        concentrated = score_token(token(), FakeOnchain())
        self.assertIn("concentrated", concentrated.flags)
        self.assertLess(concentrated.components["concentration"], clean.components["concentration"])

    def test_filter_excludes_top_and_stables(self):
        rows = [
            token(id="top", market_cap_rank=50),
            token(id="stable", symbol="USDC", name="USD Coin", current_price=1.0, market_cap_rank=900),
            token(id="long", market_cap_rank=900),
            token(id="long2", market_cap_rank=None),
        ]
        kept = {row["id"] for row in filter_long_tail(rows)}
        self.assertEqual(kept, {"long", "long2"})

    def test_rank_and_summary(self):
        metrics = [score_token(token(id="a")), score_token(token(id="b", total_volume=100))]
        ranked = rank_metrics(metrics)
        self.assertEqual(ranked[0].id, "a")
        summary = summarize(ranked)
        self.assertEqual(summary["count"], 2)
        self.assertEqual(summary["flagged"], 1)
        self.assertEqual(sum(summary["tiers"].values()), 2)


class TestReport(unittest.TestCase):
    def test_render_contains_data_and_attribution(self):
        rows = [score_token(token())]
        summary = summarize(rows)
        page = render_html(rows, summary, generated_at=datetime(2026, 12, 6, tzinfo=timezone.utc))
        self.assertIn("Example Token", page)
        self.assertIn("CoinGecko API", page)
        self.assertIn("Not investment advice", page)
        self.assertIn("data-search=", page)

    def test_render_escapes_names(self):
        rows = [score_token(token(name="<script>alert(1)</script>"))]
        page = render_html(rows, summarize(rows))
        self.assertNotIn("<script>alert(1)</script>", page)
        self.assertIn("&lt;script&gt;", page)

    def test_write_csv(self):
        import tempfile
        from pathlib import Path

        rows = [score_token(token())]
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "radar.csv"
            write_csv(rows, path)
            text = path.read_text(encoding="utf-8")
        self.assertIn("id,symbol,name", text)
        self.assertIn("example-token", text)


if __name__ == "__main__":
    unittest.main()
