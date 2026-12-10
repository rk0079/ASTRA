import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from backend.app.market.decision import DECISION_MODEL_CONFIG, build_decision, validate_decision_model_config
from backend.app.market.upstox import fetch_upstox_ltp_quotes, fetch_upstox_market_activity


class CentralDecisionTests(unittest.TestCase):
    def test_candidate_model_weights_are_documented_but_disabled_until_validation(self):
        validate_decision_model_config()
        self.assertFalse(DECISION_MODEL_CONFIG["score_enabled"])
        self.assertEqual(sum(DECISION_MODEL_CONFIG["dimension_weights"].values()), 1.0)
        self.assertEqual(DECISION_MODEL_CONFIG["verdict_thresholds"]["strong_buy_min"], 80)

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
        self.assertIn("Wait for required", result.suggested_action)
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

    def test_atr_targets_and_breakout_state_are_research_only_not_a_final_signal(self):
        scenario_row = {
            **self.row,
            "price": 1460.0,
            "signals": [{
                "direction": "NO_TRADE",
                "technical_direction": "BULLISH",
                "strategy_name": "Volume breakout",
                "explanation": "Prior resistance was exceeded on elevated volume.",
                "indicator_values": {
                    "atr14": 10.0,
                    "resistance": 1450.0,
                    "support": 1380.0,
                    "relative_volume": 1.8,
                },
            }],
        }
        result = build_decision(self.instrument, "swing", scenario_row, self.partial_report)
        self.assertEqual(result.verdict, "INSUFFICIENT DATA")
        self.assertEqual(result.technical_scenario.direction, "BULLISH")
        self.assertEqual(result.technical_scenario.entry_reference, 1460.0)
        self.assertEqual(result.technical_scenario.target_1, 1475.0)
        self.assertEqual(result.technical_scenario.target_2, 1490.0)
        self.assertEqual(result.technical_scenario.stop_reference, 1445.0)
        self.assertEqual(result.technical_scenario.upside_breakout.state, "confirmed")
        self.assertIsNone(result.technical_scenario.upside_breakout.probability_percent)
        self.assertIsNone(result.targets)
        self.assertIsNone(result.stop_loss)

    def test_price_timeframe_and_source_provenance_are_returned(self):
        result = build_decision(self.instrument, "intraday", self.row, self.partial_report)
        payload = result.model_dump(mode="json")
        self.assertEqual(payload["timeframe"], "intraday")
        self.assertEqual(payload["latest_price"], 1420.0)
        self.assertEqual(payload["daily_change_percent"], 1.2)
        self.assertEqual(payload["data_sources"][1]["reference"], "https://example.test/docs")
        self.assertEqual(len(payload["score_components"]), 5)

    def test_market_activity_flows_and_option_oi_are_explained_without_becoming_a_trade_signal(self):
        stamp = int(datetime.now(timezone.utc).timestamp() * 1000)
        activity = {
            "state": "available",
            "retrieved_at": "2026-12-08T05:00:00+00:00",
            "evidence": ["Market-wide FII cash flow showed net buying.", "Options PCR 1.65."],
            "missing_data": [],
            "sources": ["https://upstox.com/developer/api-documentation/get-fii-data/"],
        }
        result = build_decision(self.instrument, "swing", self.row, self.partial_report, activity)
        self.assertEqual(result.verdict, "INSUFFICIENT DATA")
        self.assertEqual(result.score_components["institutional_activity"].state, "available")
        self.assertEqual(result.score_components["institutional_activity"].evidence, activity["evidence"])
        self.assertEqual(result.score_components["institutional_activity"].score, None)
        self.assertIn("Stock-specific delivery history and delivery percentage are unavailable.", result.missing_evidence)
        self.assertTrue(any(source.reference == activity["sources"][0] for source in result.data_sources))


class UpstoxMarketActivityTests(unittest.TestCase):
    @patch("backend.app.market.upstox._upstox_get")
    def test_fii_dii_flows_and_nearest_option_chain_are_summarized(self, get):
        stamp = int(datetime.now(timezone.utc).timestamp() * 1000)
        responses = {
            "fii": {"status": "success", "data": {"NSE_EQ|CASH": [
                {"time_stamp": stamp - 86_400_000, "buy_amount": 2_000_000_000, "sell_amount": 1_000_000_000},
                {"time_stamp": stamp, "buy_amount": 3_000_000_000, "sell_amount": 1_000_000_000},
            ]}},
            "dii": {"status": "success", "data": {"NSE_EQ|CASH": [
                {"time_stamp": stamp, "buy_amount": 900_000_000, "sell_amount": 1_000_000_000},
            ]}},
            "option": {"status": "success", "data": [
                {"expiry": "2099-01-01", "strike_price": 100, "underlying_spot_price": 101, "call_options": {"market_data": {"oi": 100, "prev_oi": 90}}, "put_options": {"market_data": {"oi": 200, "prev_oi": 220}}},
                {"expiry": "2099-01-01", "strike_price": 105, "underlying_spot_price": 101, "call_options": {"market_data": {"oi": 70, "prev_oi": 70}}, "put_options": {"market_data": {"oi": 80, "prev_oi": 80}}},
            ]},
        }
        get.side_effect = lambda _token, path: responses["fii"] if "/market/fii?" in path else responses["dii"] if "/market/dii?" in path else responses["option"]

        result = fetch_upstox_market_activity("private-token", "NSE_EQ|INE002A01018")

        self.assertEqual(result["state"], "available")
        self.assertEqual(result["fii"]["latest_net_inr"], 2_000_000_000)
        self.assertEqual(result["dii"]["latest_net_inr"], -100_000_000)
        self.assertEqual(result["options"]["put_call_oi_ratio"], 1.6471)
        self.assertEqual(result["options"]["total_call_oi_change"], 10)
        self.assertEqual(result["options"]["total_put_oi_change"], -20)
        self.assertEqual(get.call_count, 3)

    @patch("backend.app.market.upstox._upstox_get")
    def test_invalid_underlying_never_calls_upstox(self, get):
        with self.assertRaises(ValueError):
            fetch_upstox_market_activity("private-token", "invalid/key")
        get.assert_not_called()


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
