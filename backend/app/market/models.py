"""Validated domain contracts shared by providers and quantitative services."""

from dataclasses import dataclass
from datetime import datetime
from typing import Literal


ProviderState = Literal["available", "degraded", "unavailable", "simulated"]


@dataclass(frozen=True)
class Instrument:
    symbol: str
    name: str
    exchange: str
    provider_symbol: str | None = None
    instrument_token: str | None = None
    isin: str | None = None
    source: str = "user-entered"
    source_as_of: str | None = None

    def to_dict(self) -> dict:
        return {
            "symbol": self.symbol,
            "name": self.name,
            "exchange": self.exchange,
            "provider_symbol": self.provider_symbol or self.symbol,
            "instrument_token": self.instrument_token,
            "isin": self.isin,
            "source": self.source,
            "source_as_of": self.source_as_of,
        }


@dataclass(frozen=True)
class Candle:
    timestamp: datetime
    open: float
    high: float
    low: float
    close: float
    volume: float
    complete: bool = True

    def to_dict(self) -> dict:
        return {
            "timestamp": self.timestamp.isoformat(),
            "open": self.open,
            "high": self.high,
            "low": self.low,
            "close": self.close,
            "volume": self.volume,
            "complete": self.complete,
        }


@dataclass(frozen=True)
class CandleBatch:
    instrument: Instrument
    interval: str
    candles: tuple[Candle, ...]
    provider: str
    retrieved_at: datetime
    simulated: bool


@dataclass(frozen=True)
class ProviderHealth:
    provider: str
    state: ProviderState
    simulated: bool
    message: str
    checked_at: datetime

    def to_dict(self) -> dict:
        return {
            "provider": self.provider,
            "state": self.state,
            "simulated": self.simulated,
            "message": self.message,
            "checked_at": self.checked_at.isoformat(),
        }


@dataclass(frozen=True)
class QualityReport:
    duplicate_count: int
    invalid_count: int
    missing_count: int
    stale: bool
    usable: bool
    last_timestamp: datetime | None
    reasons: tuple[str, ...]

    def to_dict(self) -> dict:
        return {
            "duplicate_count": self.duplicate_count,
            "invalid_count": self.invalid_count,
            "missing_count": self.missing_count,
            "stale": self.stale,
            "usable": self.usable,
            "last_timestamp": self.last_timestamp.isoformat() if self.last_timestamp else None,
            "reasons": list(self.reasons),
        }

