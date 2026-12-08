import unittest
from unittest.mock import patch

from backend.app.market.decision import build_decision
from backend.app.market.upstox import fetch_upstox_ltp_quotes


class CentralDecisionTests(unittest.TestCase):
    def setUp(self):
        self.instrument = {
            "symbol": "RELIANCE",
            "name": "Reliance Industries Limited",
            "exchange": "NSE",
            "isin": "INE002A01018",
            "provider_symbol": "NSE_EQ|INE002A01018",
        }
        self.row = {
            "price": 1420.0,
            "change_percent": 0.8,
            "daily_change_percent": 1.2,
            "data_timestamp": "2026-12-08T10:00:00+05:30",
            "provider": "upstox",
            "simulated": False,
            "quality": {"usable": True, "stale": False, "reasons": []},
            "signals": [{
                "direction": "NO_TRADE",
                "technical_direction": "BULLISH",
                "strategy_name": "EMA crossover",
                "explanation": "Completed candles show a bullish crossover.",
            }],
        }
        self.partial_report = {
            "provider": "Upstox Fundamentals API",
            "retrieved_at": "2026-12-08T05:00:00+00:00",
            "summary": {"state": "partial", "completed_checks": 3, "total_checks": 9,
                        "missing_checks": ["Auditor and governance"]},
            "sources": {"income_statement": "https://example.test/docs"},
        }

    def test_missing_required_evidence_blocks_verdict_and_trade_plan(self):
        result = build_decision(self.instrument, "swing", self.row, self.partial_report)
        self.assertEqual(result.verdict, "INSUFFICIENT DATA")
        self.assertIsNone(result.decision_score)
        self.assertIsNone(result.entry_zone)
        self.assertIsNone(result.targets)
        self.assertIsNone(result.stop_loss)
        self.assertIsNone(result.forecast_probabilities)
        self.assertEqual(result.validation_status, "blocked")
        self.assertTrue(result.missing_evidence)
        self.assertEqual(result.positive_factors[0], "EMA crossover found a bullish setup: Completed candles show a bullish crossover.")

    def test_simulated_data_is_never_presented_as_verified(self):
        simulated_row = {**self.row, "simulated": True, "provider": "mock"}
        result = build_decision(self.instrument, "long_term", simulated_row, None)
        self.assertEqual(result.verdict, "INSUFFICIENT DATA")
        self.assertTrue(result.data_quality.simulated)
        self.assertIn("Verified exchange market data is unavailable; the selected feed is simulated.", result.missing_evidence)
        self.assertTrue(all(component.score is None for component in result.score_components.values()))

    def test_price_timeframe_and_source_provenance_are_returned(self):
        result = build_decision(self.instrument, "intraday", self.row, self.partial_report)
        payload = result.model_dump(mode="json")
        self.assertEqual(payload["timeframe"], "intraday")
        self.assertEqual(payload["latest_price"], 1420.0)
        self.assertEqual(payload["daily_change_percent"], 1.2)
        self.assertEqual(payload["data_sources"][1]["reference"], "https://example.test/docs")
        self.assertEqual(len(payload["score_components"]), 5)


class UpstoxIndexQuoteTests(unittest.TestCase):
    @patch("backend.app.market.upstox._upstox_get")
    def test_index_last_price_and_previous_close_are_parsed(self, get):
        get.return_value = {"status": "success", "data": {
            "NSE_INDEX:Nifty 50": {
                "instrument_token": "NSE_INDEX|Nifty 50",
                "last_price": 25_000.0,
                "cp": 24_500.0,
            },
        }}
        result = fetch_upstox_ltp_quotes("private-token", ["NSE_INDEX|Nifty 50"])
        self.assertEqual(result["NSE_INDEX|Nifty 50"]["price"], 25_000.0)
        self.assertEqual(result["NSE_INDEX|Nifty 50"]["previous_close"], 24_500.0)
        self.assertIn("/v3/market-quote/ltp?", get.call_args.args[1])

    @patch("backend.app.market.upstox._upstox_get")
    def test_invalid_index_keys_are_never_sent_upstream(self, get):
        self.assertEqual(fetch_upstox_ltp_quotes("private-token", ["invalid/key"]), {})
        get.assert_not_called()


if __name__ == "__main__":
    unittest.main()
