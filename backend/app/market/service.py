"""Batch-oriented market data service with normalization, freshness, and retry telemetry."""

from __future__ import annotations

import logging
import re
import time
from dataclasses import replace
from datetime import datetime, time as clock_time, timedelta, timezone
from typing import Any, Iterable

from app.market.indicators import calculate_indicators
from app.market.fundamentals import fundamental_coverage_status, withhold_directional_signals
from app.market.models import Candle, CandleBatch, Instrument, QualityReport
from app.market.provider import MARKET_TIMEZONE, MockMarketDataProvider, SUPPORTED_INTERVALS, MarketDataProvider
from app.market.quality import normalize_and_validate
from app.market.risk import RiskSettings, evaluate_trade, market_session_status
from app.market.strategies import generate_signals
from app.market.upstox import UpstoxAPIError


logger = logging.getLogger("astra.market")
SYMBOL_RE = re.compile(r"^[A-Z0-9][A-Z0-9._-]{0,31}$")
MAX_SCAN_SYMBOLS = 100
DEMO_INSTRUMENTS = (
    Instrument("DEMO-ALPHA", "Simulated Alpha", "SIM", source="synthetic-demo-universe"),
    Instrument("DEMO-BETA", "Simulated Beta", "SIM", source="synthetic-demo-universe"),
    Instrument("DEMO-GAMMA", "Simulated Gamma", "SIM", source="synthetic-demo-universe"),
)

FRESHNESS_LIMITS = {
    "1d": timedelta(days=4),
    "1h": timedelta(hours=2),
    "15m": timedelta(minutes=30),
    "5m": timedelta(minutes=10),
}


class MarketDataService:
    def __init__(self, provider: MarketDataProvider | None = None, retry_attempts: int = 3) -> None:
        self.provider = provider or MockMarketDataProvider()
        self.retry_attempts = max(1, retry_attempts)
        self.request_count = 0
        self.retry_count = 0
        self.failure_count = 0
        self.last_success_at: datetime | None = None
        self.last_error: str | None = None
        self.seen_signal_ids: dict[str, datetime] = {}

    def health(self) -> dict[str, Any]:
        provider_health = self.provider.health().to_dict()
        return {
            **provider_health,
            "request_count": self.request_count,
            "retry_count": self.retry_count,
            "failure_count": self.failure_count,
            "last_successful_update": self.last_success_at.isoformat() if self.last_success_at else None,
            "last_error": self.last_error,
            "license_state": (
                "not_configured" if self.provider.simulated
                else "personal_use_only" if self.provider.name == "upstox"
                else "requires_provider_review"
            ),
            "live_execution": "disabled",
        }

    def fetch(self, instrument: Instrument, interval: str = "1d", limit: int = 260) -> dict[str, Any]:
        if interval not in SUPPORTED_INTERVALS:
            raise ValueError(f"Unsupported interval: {interval}")
        if not 1 <= limit <= 1000:
            raise ValueError("limit must be between 1 and 1000")
        self.request_count += 1
        batch = self._fetch_with_retry(instrument, interval, limit)
        now = datetime.now(timezone.utc)
        # Daily Upstox candles have provider-specific timestamps and exchange holidays;
        # without an exchange calendar, weekday gap inference would reject valid data.
        expected = (
            []
            if interval == "1d" and not batch.simulated
            else expected_candle_times(batch.candles, interval)
        )
        candles, quality = normalize_and_validate(
            batch.candles,
            expected_timestamps=expected,
            now=now,
            max_age=FRESHNESS_LIMITS[interval],
        )
        indicators = calculate_indicators(candles, interval)
        self.last_success_at = batch.retrieved_at
        self.last_error = None
        logger.info(
            "market batch provider=%s symbol=%s interval=%s rows=%d simulated=%s",
            batch.provider, instrument.symbol, interval, len(candles), batch.simulated,
        )

        latest = candles[-1] if candles else None
        return {
            "instrument": instrument.to_dict(),
            "interval": interval,
            "provider": batch.provider,
            "provider_state": "simulated" if batch.simulated else "available",
            "simulated": batch.simulated,
            "market_data_label": (
                "SIMULATED — not an exchange quote" if batch.simulated
                else "Upstox market data · personal use only" if batch.provider == "upstox"
                else "Licensed source"
            ),
            "retrieved_at": batch.retrieved_at.isoformat(),
            "last_candle_at": latest.timestamp.isoformat() if latest else None,
            "quality": quality.to_dict(),
            "candles": [candle.to_dict() for candle in candles],
            "indicators": _serializable_indicators(indicators),
            "latest": _latest_payload(latest),
        }

    def scan(
        self,
        instruments: Iterable[Instrument],
        *,
        fundamental_reports: dict[tuple[str, str], dict[str, Any]] | None = None,
        interval: str = "1d",
        capital: float = 0.0,
        current_exposure: float = 0.0,
        open_positions: int = 0,
        daily_loss: float = 0.0,
        risk_settings: RiskSettings | None = None,
    ) -> dict[str, Any]:
        selected = list(instruments)
        if not selected:
            if self.provider.simulated:
                selected = list(DEMO_INSTRUMENTS)
            else:
                raise ValueError("Add an Upstox instrument to your watchlist before scanning")
        if len(selected) > MAX_SCAN_SYMBOLS:
            raise ValueError(f"At most {MAX_SCAN_SYMBOLS} instruments may be scanned per request")

        session = market_session_status()
        now = datetime.now(timezone.utc)
        self.seen_signal_ids = {
            signal_id: seen_at
            for signal_id, seen_at in self.seen_signal_ids.items()
            if now - seen_at < timedelta(days=1)
        }
        rows: list[dict[str, Any]] = []
        for instrument in selected:
            market = self.fetch(instrument, interval=interval, limit=260 if interval == "1d" else 300)
            candles = [
                Candle(
                    timestamp=datetime.fromisoformat(row["timestamp"].replace("Z", "+00:00")),
                    open=row["open"], high=row["high"], low=row["low"], close=row["close"],
                    volume=row["volume"], complete=row["complete"],
                )
                for row in market["candles"]
            ]
            # The arrays used for the signals are recalculated from normalized complete candles.
            indicators = calculate_indicators(candles, interval)
            quality = _quality_from_payload(market["quality"])
            batch = CandleBatch(
                instrument=instrument,
                interval=interval,
                candles=tuple(candles),
                provider=market["provider"],
                retrieved_at=datetime.fromisoformat(market["retrieved_at"].replace("Z", "+00:00")),
                simulated=market["simulated"],
            )
            technical_signals = generate_signals(instrument, batch, candles, indicators, quality)
            report = (fundamental_reports or {}).get((instrument.symbol.upper(), instrument.exchange.upper()))
            signals = withhold_directional_signals(technical_signals, report)
            risk_checks = [
                {
                    "signal_id": signal["id"],
                    **evaluate_trade(
                        signal,
                        capital=capital,
                        current_exposure=current_exposure,
                        open_positions=open_positions,
                        daily_loss=daily_loss,
                        session_state=session["state"],
                        session_reason=session["reason"],
                        quality=market["quality"],
                        seen_signal_ids=frozenset(self.seen_signal_ids),
                        execution_mode="paper",
                        settings=replace(
                            risk_settings or RiskSettings(),
                            max_data_age_seconds=int(FRESHNESS_LIMITS[interval].total_seconds()),
                        ),
                    ),
                }
                for signal in signals
            ]
            for signal in signals:
                self.seen_signal_ids.setdefault(signal["id"], now)
            latest = market["latest"]
            previous_close = candles[-2].close if len(candles) > 1 else None
            change_percent = (
                (latest["close"] - previous_close) / previous_close * 100.0
                if latest and previous_close and previous_close > 0 else None
            )
            rows.append({
                "instrument": instrument.to_dict(),
                "price": latest["close"] if latest else None,
                "change_percent": change_percent,
                "volume": latest["volume"] if latest else None,
                "rsi14": _last(indicators["rsi14"]),
                "ema_alignment": _ema_alignment(indicators),
                "data_timestamp": latest["timestamp"] if latest else None,
                "quality": market["quality"],
                "simulated": market["simulated"],
                "provider": market["provider"],
                "signals": signals,
                "risk_checks": risk_checks,
                "fundamental_summary": (report or {}).get("summary", {
                    "state": "unavailable",
                    "bias": "incomplete",
                    "coverage_percent": 0,
                    "signal_gate": "blocked_incomplete_fundamentals",
                    "message": "Automatic fundamental data is unavailable for this instrument.",
                }),
            })

        return {
            "interval": interval,
            "provider": self.provider.name,
            "provider_state": "simulated" if self.provider.simulated else "available",
            "simulated": self.provider.simulated,
            "market_data_label": (
                "SIMULATED — not exchange prices; no live execution"
                if self.provider.simulated
                else "Upstox personal-use market data; no live execution" if self.provider.name == "upstox"
                else "Licensed provider data; no live execution"
            ),
            "session": session,
            "fundamental_review": fundamental_coverage_status(
                fundamental_reports,
                (instrument.to_dict() for instrument in selected),
            ),
            "scanned_at": datetime.now(timezone.utc).isoformat(),
            "rows": rows,
        }

    def _fetch_with_retry(self, instrument: Instrument, interval: str, limit: int) -> CandleBatch:
        last_exception: Exception | None = None
        for attempt in range(1, self.retry_attempts + 1):
            try:
                return self.provider.fetch_historical(instrument, interval, limit)
            except ValueError:
                raise
            except UpstoxAPIError as error:
                last_exception = error
                self.last_error = (
                    f"Upstox HTTP {error.status_code}"
                    + (f" code {error.error_code}" if error.error_code else "")
                    if error.status_code is not None
                    else "Upstox request unavailable"
                )
                retryable = (
                    error.status_code is None
                    or error.status_code == 429
                    or error.status_code >= 500
                )
                if not retryable:
                    break
                if attempt < self.retry_attempts:
                    self.retry_count += 1
                    logger.warning(
                        "market provider retry=%d/%d provider=%s symbol=%s upstream_status=%s upstream_code=%s",
                        attempt, self.retry_attempts, self.provider.name, instrument.symbol,
                        error.status_code, error.error_code or "unknown",
                    )
                    time.sleep(min(0.05 * (2 ** (attempt - 1)), 0.25))
            except Exception as error:  # Provider failures are surfaced with a bounded retry count.
                last_exception = error
                self.last_error = type(error).__name__
                if attempt < self.retry_attempts:
                    self.retry_count += 1
                    logger.warning(
                        "market provider retry=%d/%d provider=%s symbol=%s error=%s",
                        attempt, self.retry_attempts, self.provider.name, instrument.symbol, type(error).__name__,
                    )
                    time.sleep(min(0.05 * (2 ** (attempt - 1)), 0.25))
        self.failure_count += 1
        if isinstance(last_exception, UpstoxAPIError):
            logger.error(
                "market provider failed symbol=%s upstream_status=%s upstream_code=%s",
                instrument.symbol, last_exception.status_code, last_exception.error_code or "unknown",
            )
            raise last_exception
        logger.error(
            "market provider failed after retries symbol=%s error=%s",
            instrument.symbol,
            type(last_exception).__name__ if last_exception else "unknown",
        )
        raise RuntimeError("Market data provider request failed") from last_exception


def normalize_instrument(
    symbol: str,
    *,
    name: str | None = None,
    exchange: str | None = None,
    provider_symbol: str | None = None,
    instrument_token: str | None = None,
    isin: str | None = None,
    source: str = "user-entered",
    source_as_of: str | None = None,
) -> Instrument:
    normalized_symbol = symbol.strip().upper()
    if not SYMBOL_RE.fullmatch(normalized_symbol):
        raise ValueError(f"Invalid instrument symbol: {symbol}")
    normalized_exchange = (exchange or ("SIM" if normalized_symbol.startswith("DEMO-") else "USER")).strip().upper()
    if normalized_exchange not in {"NSE", "BSE", "SIM", "USER"}:
        raise ValueError("exchange must be NSE, BSE, or SIM")
    if name is not None and len(name.strip()) > 160:
        raise ValueError("instrument name must be 160 characters or fewer")
    if source_as_of is not None:
        try:
            datetime.strptime(source_as_of, "%Y-%m-%d")
        except ValueError as error:
            raise ValueError("source_as_of must use YYYY-MM-DD format") from error
    normalized_isin = isin.strip().upper() if isin and isin.strip() else None
    if normalized_isin is None and provider_symbol:
        candidate = provider_symbol.strip().split("|", 1)[-1].upper()
        if re.fullmatch(r"[A-Z]{2}[A-Z0-9]{10}", candidate):
            normalized_isin = candidate
    if normalized_isin is not None and not re.fullmatch(r"[A-Z]{2}[A-Z0-9]{10}", normalized_isin):
        raise ValueError("isin must be a 12-character ISIN")
    return Instrument(
        symbol=normalized_symbol,
        name=(name or normalized_symbol).strip(),
        exchange=normalized_exchange,
        provider_symbol=(provider_symbol or normalized_symbol).strip(),
        instrument_token=(instrument_token.strip() if instrument_token else None),
        isin=normalized_isin,
        source=(source.strip()[:120] or "user-entered"),
        source_as_of=source_as_of,
    )


def expected_candle_times(candles: tuple[Candle, ...], interval: str) -> list[datetime]:
    """Find gaps inside returned ranges. Daily gaps use weekdays in the demo adapter only."""
    if len(candles) < 2:
        return []
    ordered = sorted(candles, key=lambda candle: candle.timestamp)
    expected: list[datetime] = []
    if interval == "1d":
        first_local = ordered[0].timestamp.astimezone(MARKET_TIMEZONE).date()
        last_local = ordered[-1].timestamp.astimezone(MARKET_TIMEZONE).date()
        cursor = first_local + timedelta(days=1)
        while cursor < last_local:
            if cursor.weekday() < 5:
                expected.append(datetime.combine(cursor, clock_time(15, 30)).replace(tzinfo=MARKET_TIMEZONE).astimezone(timezone.utc))
            cursor += timedelta(days=1)
        return expected

    step = timedelta(minutes=SUPPORTED_INTERVALS[interval] or 1)
    actual = {candle.timestamp for candle in ordered}
    for previous, current in zip(ordered, ordered[1:]):
        stamp = previous.timestamp + step
        while stamp < current.timestamp and stamp.astimezone(MARKET_TIMEZONE).date() == previous.timestamp.astimezone(MARKET_TIMEZONE).date():
            expected.append(stamp)
            stamp += step
    return [stamp for stamp in expected if stamp not in actual]


def _serializable_indicators(indicators: dict[str, Any]) -> dict[str, Any]:
    return {
        key: _round_nested(value)
        for key, value in indicators.items()
    }


def _round_nested(value: Any) -> Any:
    if isinstance(value, dict):
        return {key: _round_nested(nested) for key, nested in value.items()}
    if isinstance(value, list):
        return [_round_nested(item) for item in value]
    if isinstance(value, float):
        return round(value, 6)
    return value


def _latest_payload(candle: Candle | None) -> dict[str, Any] | None:
    return candle.to_dict() if candle else None


def _quality_from_payload(payload: dict[str, Any]) -> QualityReport:
    timestamp = payload.get("last_timestamp")
    parsed = datetime.fromisoformat(timestamp.replace("Z", "+00:00")) if timestamp else None
    return QualityReport(
        duplicate_count=payload["duplicate_count"],
        invalid_count=payload["invalid_count"],
        missing_count=payload["missing_count"],
        stale=payload["stale"],
        usable=payload["usable"],
        last_timestamp=parsed,
        reasons=tuple(payload["reasons"]),
    )


def _last(values: list[float | None]) -> float | None:
    return values[-1] if values else None


def _ema_alignment(indicators: dict[str, Any]) -> str:
    values = [_last(indicators[key]) for key in ("ema9", "ema21", "ema50", "ema200")]
    if any(value is None for value in values):
        return "warming_up"
    return "bullish" if values[0] > values[1] > values[2] > values[3] else "bearish" if values[0] < values[1] < values[2] < values[3] else "mixed"

