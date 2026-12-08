import unittest
from types import SimpleNamespace
from unittest.mock import patch

from fastapi.routing import APIRoute

from backend.app.main import (
    AnalysisRequest,
    DecisionAnalysisRequest,
    InstrumentInput,
    InstrumentListRequest,
    ScannerRequest,
    app,
    analysis_status,
    analyze_stock_decision,
    explain_research_context,
    market_overview,
)
from backend.app.market.provider import MockMarketDataProvider
from backend.app.market.service import MarketDataService


class ApiContractTests(unittest.TestCase):
    def handler(self, path):
        route = next(
            route for route in app.routes
            if isinstance(route, APIRoute) and route.path == path
        )
        return route.endpoint

    def test_health_endpoint(self):
        result = self.handler("/api/v1/health")()
        self.assertEqual(result["status"], "ok")
        self.assertEqual(result["service"], "astra-api")

    def test_market_overview_never_returns_sample_quotes(self):
        result = self.handler("/api/v1/market/overview")()
        self.assertEqual(result["provider_state"], "unavailable")
        self.assertEqual(result["provider_reason"], "market_data_provider_not_configured")
        self.assertEqual(len(result["indices"]), 4)
        self.assertTrue(all(row["price"] is None for row in result["indices"]))
        self.assertTrue(all(row["change_percent"] is None for row in result["indices"]))

    def test_market_overview_uses_private_upstox_quote_and_marks_retrieval_time(self):
        quotes = {"NSE_INDEX|Nifty 50": {"price": 25_000.0, "previous_close": 24_500.0}}
        configured = SimpleNamespace(upstox_configured=True, upstox_access_token="placeholder", market_data_configured=True)
        with patch("backend.app.main.settings", configured), patch("backend.app.main.fetch_upstox_ltp_quotes", return_value=quotes):
            result = market_overview(owner={"id": "owner"})
        nifty = next(item for item in result["indices"] if item["symbol"] == "NIFTY50")
        self.assertEqual(nifty["price"], 25_000.0)
        self.assertAlmostEqual(nifty["change_percent"], 500 / 24_500 * 100, places=4)
        self.assertEqual(nifty["source"], "Upstox LTP V3")
        self.assertIn("retrieved_at", result["as_of_basis"])
        self.assertEqual(result["breadth"]["state"], "unavailable")

    def test_central_decision_route_returns_typed_insufficient_data_for_simulated_provider(self):
        request = DecisionAnalysisRequest(instrument=InstrumentInput(
            symbol="DEMO-RELIANCE", name="Reliance Industries", exchange="SIM"), timeframe="swing")
        with patch("backend.app.main.market_service", MarketDataService(provider=MockMarketDataProvider())), \
             patch("backend.app.main.settings", SimpleNamespace(upstox_configured=False)):
            coroutine = analyze_stock_decision(request, owner=None)
            with self.assertRaises(StopIteration) as completed:
                coroutine.send(None)
            result = completed.exception.value
        self.assertEqual(result.verdict, "INSUFFICIENT DATA")
        self.assertIsNone(result.decision_score)
        self.assertTrue(result.data_quality.simulated)
        self.assertEqual(result.validation_status, "blocked")

    def test_readiness_does_not_enable_trading_or_claim_a_feed(self):
        result = self.handler("/api/v1/system/status")()
        self.assertEqual(result["market_data"], "unavailable")
        self.assertEqual(result["live_execution"], "disabled")
        self.assertNotIn("MARKET_DATA_API_KEY", str(result))

    def test_instruments_endpoint_only_returns_fictional_demo_universe(self):
        result = self.handler("/api/v1/market/instruments")()
        self.assertTrue(result["simulated"])
        self.assertEqual(result["universe"], "synthetic-demo-universe")
        self.assertTrue(all(item["exchange"] == "SIM" for item in result["instruments"]))
        self.assertTrue(all(item["symbol"].startswith("DEMO-") for item in result["instruments"]))

    def test_candle_endpoint_labels_synthetic_data(self):
        result = self.handler("/api/v1/market/candles/{symbol}")(symbol="DEMO-ALPHA")
        self.assertTrue(result["simulated"])
        self.assertIn("SIMULATED", result["market_data_label"])
        self.assertGreater(len(result["candles"]), 200)
        self.assertIn("ema200", result["indicators"])
        self.assertIsNone(result["indicators"]["ema200"][198])
        self.assertIsNotNone(result["indicators"]["ema200"][-1])

    def test_scanner_exposes_six_rules_and_fail_closed_risk(self):
        with patch("backend.app.main.market_service", MarketDataService(provider=MockMarketDataProvider())), \
             patch("backend.app.main.settings", SimpleNamespace(upstox_configured=False)):
            # With the provider disabled, this endpoint's optional await is skipped.
            coroutine = self.handler("/api/v1/market/scanner")(ScannerRequest(capital=100_000), owner=None)
            with self.assertRaises(StopIteration) as completed:
                coroutine.send(None)
            result = completed.exception.value
        self.assertTrue(result["simulated"])
        self.assertIn("SIMULATED", result["market_data_label"])
        self.assertEqual(len(result["rows"]), 3)
        self.assertEqual(len(result["rows"][0]["signals"]), 6)
        self.assertTrue(all(not check["eligible"] for check in result["rows"][0]["risk_checks"]))
        self.assertTrue(all(check["live_execution"] == "disabled" for check in result["rows"][0]["risk_checks"]))

    def test_import_validation_reports_user_declared_provenance_only(self):
        result = self.handler("/api/v1/market/instruments/validate")(
            InstrumentListRequest(instruments=[
                InstrumentInput(symbol="ABC", name="Example Co", exchange="NSE", source="declared.csv", source_as_of="2026-12-01"),
                InstrumentInput(symbol="ABC", name="Duplicate", exchange="NSE"),
            ])
        )
        self.assertFalse(result["valid"])
        self.assertEqual(result["validated_count"], 1)
        self.assertEqual(result["errors"][0]["error"], "duplicate_symbol")
        self.assertIn("user-declared", result["provenance_note"])

    def test_data_health_keeps_real_indices_unavailable(self):
        result = self.handler("/api/v1/market/data-status")()
        self.assertTrue(result["simulated"])
        self.assertEqual(result["real_market_feed"], "not_configured")
        self.assertEqual(result["index_quotes"], "unavailable")

    def test_ai_analysis_contract_fails_closed_for_simulated_and_unconfigured_sources(self):
        self.assertEqual(analysis_status()["state"], "unavailable")
        base = dict(
            instrument="DEMO-ALPHA",
            data_source="mock-simulated",
            data_timestamp="2026-12-07T10:00:00+05:30",
            quality_usable=True,
            evidence=["close above EMA 21"],
        )
        simulated = explain_research_context(AnalysisRequest(**base, simulated=True))
        self.assertFalse(simulated["available"])
        self.assertEqual(simulated["reason"], "simulated_market_data_is_not_eligible_for_ai_analysis")
        unconfigured = explain_research_context(AnalysisRequest(**{**base, "instrument": "ABC", "data_source": "licensed-provider"}, simulated=False))
        self.assertFalse(unconfigured["available"])
        self.assertIsNone(unconfigured["analysis"])
        self.assertEqual(unconfigured["reason"], "analysis_provider_not_configured")


if __name__ == "__main__":
    unittest.main()
