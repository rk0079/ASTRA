"""Timestamp normalization and OHLCV integrity checks."""

from datetime import datetime, timedelta, timezone, tzinfo
from math import isfinite

from app.market.models import Candle, QualityReport
from app.market.provider import MARKET_TIMEZONE


def normalize_timestamp(value: datetime, source_timezone: tzinfo = MARKET_TIMEZONE) -> datetime:
    """Interpret naive provider timestamps in the source zone and return UTC."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=source_timezone)
    return value.astimezone(timezone.utc)


def validate_candle(candle: Candle) -> bool:
    prices = (candle.open, candle.high, candle.low, candle.close)
    if not all(isfinite(value) and value > 0 for value in prices):
        return False
    if not isfinite(candle.volume) or candle.volume < 0:
        return False
    return (
        candle.high >= candle.low
        and candle.high >= max(candle.open, candle.close)
        and candle.low <= min(candle.open, candle.close)
    )


def normalize_and_validate(
    candles: list[Candle] | tuple[Candle, ...],
    *,
    expected_timestamps: list[datetime] | tuple[datetime, ...] = (),
    now: datetime | None = None,
    max_age: timedelta = timedelta(minutes=15),
) -> tuple[list[Candle], QualityReport]:
    normalized: list[Candle] = []
    seen: set[datetime] = set()
    duplicate_count = 0
    invalid_count = 0

    for candle in candles:
        timestamp = normalize_timestamp(candle.timestamp)
        normalized_candle = Candle(
            timestamp=timestamp,
            open=candle.open,
            high=candle.high,
            low=candle.low,
            close=candle.close,
            volume=candle.volume,
            complete=candle.complete,
        )
        if timestamp in seen:
            duplicate_count += 1
            continue
        seen.add(timestamp)
        if not validate_candle(normalized_candle):
            invalid_count += 1
            continue
        if not normalized_candle.complete:
            continue
        normalized.append(normalized_candle)

    normalized.sort(key=lambda candle: candle.timestamp)
    expected = {normalize_timestamp(stamp) for stamp in expected_timestamps}
    missing_count = len(expected - {candle.timestamp for candle in normalized})
    reference = normalize_timestamp(now or datetime.now(timezone.utc))
    last_timestamp = normalized[-1].timestamp if normalized else None
    stale = last_timestamp is None or reference - last_timestamp > max_age
    future = last_timestamp is not None and last_timestamp > reference + timedelta(seconds=60)

    reasons: list[str] = []
    if duplicate_count:
        reasons.append("duplicate_candles_removed")
    if invalid_count:
        reasons.append("invalid_candles_removed")
    if missing_count:
        reasons.append("missing_candles_detected")
    if stale:
        reasons.append("latest_candle_stale_or_missing")
    if future:
        reasons.append("future_candle_timestamp")

    return normalized, QualityReport(
        duplicate_count=duplicate_count,
        invalid_count=invalid_count,
        missing_count=missing_count,
        stale=stale,
        usable=bool(normalized) and invalid_count == 0 and duplicate_count == 0 and missing_count == 0 and not stale and not future,
        last_timestamp=last_timestamp,
        reasons=tuple(reasons),
    )

