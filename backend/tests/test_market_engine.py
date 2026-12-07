import math
import unittest
from datetime import datetime, timedelta, timezone

from backend.app.market.indicators import atr, bollinger_bands, calculate_indicators, ema, macd, rsi, sma, support_resistance, vwap
from backend.app.market.models import Candle, CandleBatch, Instrument, QualityReport
from backend.app.market.provider import MockMarketDataProvider
from backend.app.market.quality import normalize_and_validate
from backend.app.market.risk import RiskSettings, evaluate_trade, market_session_status
from backend.app.market.service import DEMO_INSTRUMENTS, MarketDataService
from backend.app.market.strategies import generate_signals


def candle(timestamp, opening=10, high=12, low=8, close=10, volume=2, complete=True):
    return Candle(timestamp, opening, high, low, close, volume, complete)


class IndicatorTests(unittest.TestCase):
    def test_sma_and_sma_seeded_ema(self):
        self.assertEqual(sma([1.0, 2.0, 3.0, 4.0], 3), [None, None, 2.0, 3.0])
        values = ema([1.0, 2.0, 3.0, 4.0], 3)
        self.assertEqual(values[:3], [None, None, 2.0])
        self.assertAlmostEqual(values[3], 3.0)

    def test_rsi_wilder_seed_edge_cases(self):
        self.assertIsNone(rsi([1.0, 2.0], 2)[1])
        self.assertEqual(rsi([1.0, 2.0, 3.0], 2)[2], 100.0)
        self.assertEqual(rsi([4.0, 4.0, 4.0], 2)[2], 50.0)
        self.assertEqual(rsi([3.0, 2.0, 1.0], 2)[2], 0.0)

    def test_atr_uses_true_range_and_wilder_smoothing(self):
        candles = [
            candle(datetime(2026, 1, 1, tzinfo=timezone.utc), 10, 12, 8, 10),
            candle(datetime(2026, 1, 2, tzinfo=timezone.utc), 10, 14, 9, 13),
            candle(datetime(2026, 1, 3, tzinfo=timezone.utc), 13, 15, 12, 14),
        ]
        result = atr(candles, 2)
        self.assertIsNone(result[0])
        self.assertAlmostEqual(result[1], 4.5)
        self.assertAlmostEqual(result[2], 3.75)

    def test_vwap_resets_each_session_and_uses_typical_price(self):
        tz = timezone(timedelta(hours=5, minutes=30))
        candles = [
            candle(datetime(2026, 1, 5, 9, 15, tzinfo=tz), 9, 12, 9, 12, 2),
            candle(datetime(2026, 1, 5, 9, 20, tzinfo=tz), 12, 15, 12, 15, 1),
            candle(datetime(2026, 1, 6, 9, 15, tzinfo=tz), 18, 21, 18, 21, 1),
        ]
        result = vwap(candles, "5m")
        self.assertAlmostEqual(result[0], 11.0)
        self.assertAlmostEqual(result[1], (11.0 * 2 + 14.0) / 3)
        self.assertEqual(result[2], 20.0)
        self.assertEqual(vwap(candles, "1d"), [None, None, None])

    def test_macd_warmup_and_bollinger_population_deviation(self):
        macd_values = macd(list(map(float, range(1, 36))), fast_period=3, slow_period=5, signal_period=2)
        self.assertIsNone(macd_values["line"][3])
        self.assertIsNotNone(macd_values["line"][4])
        self.assertIsNotNone(macd_values["signal"][5])
        bands = bollinger_bands([1.0, 2.0, 3.0], period=3, deviations=2)
        self.assertEqual(bands["middle"], [None, None, 2.0])
        self.assertAlmostEqual(bands["upper"][2], 2 + 2 * math.sqrt(2 / 3))

    def test_support_resistance_excludes_current_candle(self):
        rows = [
            candle(datetime(2026, 1, day, tzinfo=timezone.utc), 10, high, low, 10)
            for day, high, low in [(1, 12, 8), (2, 14, 7), (3, 99, 1)]
        ]
        result = support_resistance(rows, lookback=2)
        self.assertIsNone(result["support"][1])
        self.assertEqual(result["support"][2], 7)
        self.assertEqual(result["resistance"][2], 14)

    def test_ema_resets_after_missing_observation(self):
        self.assertEqual(ema([1.0, 2.0, None, 4.0, 6.0], 2), [None, 1.5, None, None, 5.0])


class DataQualityTests(unittest.TestCase):
    def test_normalizes_timezone_and_rejects_invalid_duplicate_missing_stale(self):
        now = datetime(2026, 1, 5, 12, tzinfo=timezone.utc)
        a = datetime(2026, 1, 5, 9, 15)  # Naive source time is interpreted as Asia/Kolkata.
        candles = [
            candle(a),
            candle(a),
            candle(datetime(2026, 1, 5, 10, 15, tzinfo=timezone(timedelta(hours=5, minutes=30))), 10, 9, 8, 10),
            candle(datetime(2026, 1, 5, 10, 30, tzinfo=timezone.utc)),
        ]
        expected = [datetime(2026, 1, 5, 3, 50, tzinfo=timezone.utc)]
        normalized, report = normalize_and_validate(
            candles,
            expected_timestamps=expected,
            now=now,
            max_age=timedelta(minutes=10),
        )
        self.assertEqual(normalized[0].timestamp, datetime(2026, 1, 5, 3, 45, tzinfo=timezone.utc))
        self.assertEqual(report.duplicate_count, 1)
        self.assertEqual(report.invalid_count, 1)
        self.assertEqual(report.missing_count, 1)
        self.assertTrue(report.stale)
        self.assertFalse(report.usable)

    def test_zero_volume_is_valid_but_incomplete_candles_are_not_emitted(self):
        now = datetime(2026, 1, 5, 9, 16, tzinfo=timezone(timedelta(hours=5, minutes=30)))
        rows = [
            candle(datetime(2026, 1, 5, 9, 15, tzinfo=timezone(timedelta(hours=5, minutes=30))), volume=0),
            candle(datetime(2026, 1, 5, 9, 16, tzinfo=timezone(timedelta(hours=5, minutes=30))), volume=1, complete=False),
        ]
        normalized, report = normalize_and_validate(rows, now=now, max_age=timedelta(minutes=5))
        self.assertEqual(len(normalized), 1)
        self.assertEqual(normalized[0].volume, 0)
        self.assertTrue(report.usable)

    def test_future_timestamps_fail_quality_validation(self):
        now = datetime(2026, 1, 5, 9, 15, tzinfo=timezone(timedelta(hours=5, minutes=30)))
        rows = [candle(now + timedelta(minutes=5))]
        _, report = normalize_and_validate(rows, now=now, max_age=timedelta(minutes=10))
        self.assertFalse(report.usable)
        self.assertIn("future_candle_timestamp", report.reasons)


class ProviderAndStrategyTests(unittest.TestCase):
    def test_mock_provider_is_deterministic_and_explicitly_simulated(self):
        provider = MockMarketDataProvider()
        instrument = DEMO_INSTRUMENTS[0]
        first = provider.fetch_historical(instrument, "1d", 30)
        second = provider.fetch_historical(instrument, "1d", 30)
        self.assertTrue(first.simulated)
        self.assertEqual(first.provider, "mock-simulated")
        self.assertEqual([(item.open, item.close) for item in first.candles], [(item.open, item.close) for item in second.candles])

    def test_scanner_returns_six_completed_candle_rule_outputs_and_vetoes_risk(self):
        result = MarketDataService().scan(DEMO_INSTRUMENTS[:1], capital=100_000)
        self.assertTrue(result["simulated"])
        self.assertIn("SIMULATED", result["market_data_label"])
        self.assertEqual(len(result["rows"][0]["signals"]), 6)
        self.assertTrue(all(signal["simulated"] for signal in result["rows"][0]["signals"]))
        self.assertTrue(all("probability" in signal["score_label"] for signal in result["rows"][0]["signals"]))
        self.assertTrue(all(not check["eligible"] for check in result["rows"][0]["risk_checks"]))

    def test_repeated_signal_ids_are_vetoed_within_service_lifetime(self):
        service = MarketDataService()
        first = service.scan(DEMO_INSTRUMENTS[:1])
        repeated = service.scan(DEMO_INSTRUMENTS[:1])
        self.assertEqual(
            [signal["id"] for signal in first["rows"][0]["signals"]],
            [signal["id"] for signal in repeated["rows"][0]["signals"]],
        )
        self.assertTrue(all("duplicate_signal" in check["vetoes"] for check in repeated["rows"][0]["risk_checks"]))

    def test_strategy_engine_fails_closed_for_bad_quality_or_partial_candles(self):
        batch = MockMarketDataProvider().fetch_historical(DEMO_INSTRUMENTS[0], "1d", 260)
        candles = list(batch.candles)
        indicators = calculate_indicators(candles, "1d")
        usable = QualityReport(0, 0, 0, False, True, candles[-1].timestamp, ())
        bad_quality = QualityReport(0, 0, 0, False, False, candles[-1].timestamp, ("missing_candles_detected",))
        blocked = generate_signals(batch.instrument, batch, candles, indicators, bad_quality)
        self.assertEqual(len(blocked), 6)
        self.assertTrue(all(signal["direction"] == "NO_TRADE" for signal in blocked))
        partial = [*candles[:-1], Candle(**{**candles[-1].__dict__, "complete": False})]
        blocked_partial = generate_signals(batch.instrument, batch, partial, indicators, usable)
        self.assertTrue(all(signal["direction"] == "NO_TRADE" for signal in blocked_partial))

    def test_unverified_holiday_calendar_fails_closed(self):
        weekday_open = datetime(2026, 1, 5, 10, 0, tzinfo=timezone(timedelta(hours=5, minutes=30)))
        self.assertEqual(market_session_status(weekday_open)["state"], "unknown")
        holiday = market_session_status(weekday_open, holiday_dates=frozenset({"2026-01-05"}), calendar_verified=True)
        self.assertEqual(holiday["state"], "closed")
        self.assertEqual(holiday["reason"], "configured_exchange_holiday")


class RiskTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 1, 5, 10, 0, tzinfo=timezone(timedelta(hours=5, minutes=30)))
        self.signal = {
            "id": "DEMO:signal:1",
            "direction": "BULLISH",
            "entry_reference": 100.0,
            "stop_reference": 90.0,
            "target_reference": 120.0,
            "risk_reward_ratio": 2.0,
            "data_timestamp": self.now.isoformat(),
            "simulated": True,
        }
        self.quality = {"usable": True, "reasons": []}

    def evaluate(self, **overrides):
        values = dict(
            capital=100_000,
            session_state="open",
            quality=self.quality,
            now=self.now,
            settings=RiskSettings(max_data_age_seconds=300),
        )
        values.update(overrides)
        return evaluate_trade(self.signal, **values)

    def test_position_sizing_is_bounded_by_risk_and_exposure(self):
        result = self.evaluate()
        self.assertTrue(result["eligible"])
        self.assertEqual(result["quantity"], 50)
        self.assertEqual(result["risk_amount"], 500)
        self.assertEqual(result["live_execution"], "disabled")

    def test_duplicate_stale_daily_loss_and_bad_data_veto(self):
        duplicate = self.evaluate(seen_signal_ids=frozenset({self.signal["id"]}))
        self.assertIn("duplicate_signal", duplicate["vetoes"])
        stale_signal = dict(self.signal, data_timestamp=(self.now - timedelta(hours=1)).isoformat())
        stale = evaluate_trade(stale_signal, capital=100_000, session_state="open", quality=self.quality, now=self.now, settings=RiskSettings(max_data_age_seconds=300))
        self.assertIn("stale_or_invalid_data_timestamp", stale["vetoes"])
        daily_loss = self.evaluate(daily_loss=2_000)
        self.assertIn("maximum_daily_loss_reached", daily_loss["vetoes"])
        bad_quality = self.evaluate(quality={"usable": False, "reasons": ["missing_candles_detected"]})
        self.assertIn("missing_candles_detected", bad_quality["vetoes"])

    def test_live_execution_and_invalid_account_numbers_fail_closed(self):
        live = self.evaluate(execution_mode="live")
        self.assertIn("live_execution_disabled", live["vetoes"])
        invalid = self.evaluate(capital=float("nan"))
        self.assertIn("account_values_invalid", invalid["vetoes"])
        self.assertFalse(invalid["eligible"])


if __name__ == "__main__":
    unittest.main()
