"""Provider contract and an explicitly simulated adapter for local development."""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from hashlib import sha256
from random import Random
from typing import Protocol

from app.market.models import Candle, CandleBatch, Instrument, ProviderHealth


# India does not observe daylight-saving time; a fixed IST offset avoids a system tzdata dependency.
MARKET_TIMEZONE = timezone(timedelta(hours=5, minutes=30), name="Asia/Kolkata")
SUPPORTED_INTERVALS = {"1d": None, "1h": 60, "15m": 15, "5m": 5}


class MarketDataProvider(Protocol):
    """Replaceable contract for a licensed source or a local demo adapter."""

    name: str
    simulated: bool

    def fetch_historical(self, instrument: Instrument, interval: str, limit: int) -> CandleBatch: ...

    def health(self) -> ProviderHealth: ...


class MockMarketDataProvider:
    """Deterministic synthetic candles. Never represents an exchange data feed."""

    name = "mock-simulated"
    simulated = True

    def health(self) -> ProviderHealth:
        return ProviderHealth(
            provider=self.name,
            state="simulated",
            simulated=True,
            message="Synthetic demo data only; no licensed exchange feed is connected.",
            checked_at=datetime.now(timezone.utc),
        )

    def fetch_historical(self, instrument: Instrument, interval: str = "1d", limit: int = 260) -> CandleBatch:
        if interval not in SUPPORTED_INTERVALS:
            raise ValueError(f"Unsupported interval: {interval}")
        if limit < 1 or limit > 1000:
            raise ValueError("limit must be between 1 and 1000")

        now = datetime.now(timezone.utc)
        seed_text = f"{instrument.symbol.upper()}:{interval}:astra-demo-v1".encode()
        seed = int.from_bytes(sha256(seed_text).digest()[:8], "big")
        rng = Random(seed)
        price = 40.0 + (seed % 32_000) / 40.0
        timestamps = _timestamps(interval, limit, now)
        candles: list[Candle] = []
        volatility = 0.004 if interval == "1d" else 0.0015

        for timestamp in timestamps:
            opening = price
            close = max(0.5, opening * (1 + rng.uniform(-volatility, volatility)))
            wick = volatility * rng.uniform(0.1, 0.9)
            high = max(opening, close) * (1 + wick)
            low = min(opening, close) * (1 - wick)
            volume = float(rng.randint(1_000, 250_000))
            candles.append(Candle(timestamp, opening, high, low, close, volume, complete=True))
            price = close

        return CandleBatch(
            instrument=instrument,
            interval=interval,
            candles=tuple(candles),
            provider=self.name,
            retrieved_at=now,
            simulated=True,
        )


def _timestamps(interval: str, limit: int, now: datetime) -> list[datetime]:
    local_now = now.astimezone(MARKET_TIMEZONE)
    result: list[datetime] = []

    if interval == "1d":
        cursor: date = local_now.date()
        close_time = time(15, 30)
        if local_now.timetz().replace(tzinfo=None) < close_time:
            cursor -= timedelta(days=1)
        while len(result) < limit:
            if cursor.weekday() < 5:
                local_stamp = datetime.combine(cursor, close_time).replace(tzinfo=MARKET_TIMEZONE)
                result.append(local_stamp.astimezone(timezone.utc))
            cursor -= timedelta(days=1)
        return list(reversed(result))

    minutes = SUPPORTED_INTERVALS[interval]
    assert minutes is not None
    step = timedelta(minutes=minutes)
    cursor = local_now.date()
    session_open = time(9, 15)
    session_close = time(15, 30)
    while len(result) < limit:
        if cursor.weekday() < 5:
            open_dt = datetime.combine(cursor, session_open).replace(tzinfo=MARKET_TIMEZONE)
            close_dt = datetime.combine(cursor, session_close).replace(tzinfo=MARKET_TIMEZONE)
            stamp = open_dt
            day_stamps: list[datetime] = []
            while stamp + step <= close_dt and stamp + step <= local_now:
                day_stamps.append(stamp.astimezone(timezone.utc))
                stamp += step
            result = day_stamps + result
        cursor -= timedelta(days=1)
    return result[-limit:]

