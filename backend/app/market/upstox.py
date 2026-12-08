"""Personal-use Upstox candle history, instrument search, and feed helpers."""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta, timezone
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, quote
from urllib.request import Request, urlopen

from app.market.models import Candle, CandleBatch, Instrument, ProviderHealth
from app.market.provider import MARKET_TIMEZONE, SUPPORTED_INTERVALS


UPSTOX_API = "https://api.upstox.com"
ALLOWED_SEGMENTS = {"NSE_EQ", "BSE_EQ", "NSE_INDEX", "BSE_INDEX"}
INSTRUMENT_KEY_RE = re.compile(r"^(?:NSE|BSE)_(?:EQ|INDEX)\|[A-Za-z0-9 .&_-]{1,80}$")
INTERVAL_PATHS = {
    "1d": ("days", "1", 390),
    "1h": ("hours", "1", 60),
    "15m": ("minutes", "15", 15),
    "5m": ("minutes", "5", 5),
}


class UpstoxAPIError(RuntimeError):
    """Safe upstream failure metadata; never retains response text or credentials."""

    def __init__(self, status_code: int | None = None, error_code: str | None = None) -> None:
        self.status_code = status_code
        self.error_code = error_code
        super().__init__("Upstox market-data request failed")


class UpstoxMarketDataProvider:
    """Uses the owner's Upstox token. Never returns simulated values."""

    name = "upstox"
    simulated = False

    def __init__(self, access_token: str) -> None:
        self._access_token = access_token

    def health(self) -> ProviderHealth:
        return ProviderHealth(
            provider=self.name,
            state="available" if self._access_token else "unavailable",
            simulated=False,
            message="Upstox personal market data feed is configured." if self._access_token else "Upstox access token is not configured.",
            checked_at=datetime.now(timezone.utc),
        )

    def fetch_historical(self, instrument: Instrument, interval: str, limit: int) -> CandleBatch:
        if interval not in SUPPORTED_INTERVALS:
            raise ValueError(f"Unsupported interval: {interval}")
        if not 1 <= limit <= 1000:
            raise ValueError("limit must be between 1 and 1000")
        key = instrument.provider_symbol or instrument.instrument_token
        if not key or not INSTRUMENT_KEY_RE.fullmatch(key):
            raise ValueError("Select an NSE or BSE instrument from Upstox search first")

        unit, unit_interval, candle_minutes = INTERVAL_PATHS[interval]
        today = datetime.now(MARKET_TIMEZONE).date()
        trading_days = max(8, int((limit * candle_minutes / 375) * 1.55) + 8)
        calendar_days = min(730, int(trading_days * 1.45) + 7)
        from_date = today - timedelta(days=calendar_days)
        previous_day = today - timedelta(days=1)
        encoded_key = quote(key, safe="")

        historical = _upstox_get(
            self._access_token,
            f"/v3/historical-candle/{encoded_key}/{unit}/{unit_interval}/{previous_day.isoformat()}/{from_date.isoformat()}",
        )
        intraday = _upstox_get(
            self._access_token,
            f"/v3/historical-candle/intraday/{encoded_key}/{unit}/{unit_interval}",
        )

        by_timestamp: dict[datetime, Candle] = {}
        for row in historical.get("data", {}).get("candles", []):
            candle = _candle_from_row(row, interval, complete=True)
            by_timestamp[candle.timestamp] = candle
        for row in intraday.get("data", {}).get("candles", []):
            candle = _candle_from_row(row, interval, complete=True)
            by_timestamp[candle.timestamp] = candle

        candles = tuple(sorted(by_timestamp.values(), key=lambda candle: candle.timestamp)[-limit:])
        if not candles:
            raise RuntimeError("Upstox returned no candles for this instrument")
        return CandleBatch(
            instrument=instrument,
            interval=interval,
            candles=candles,
            provider=self.name,
            retrieved_at=datetime.now(timezone.utc),
            simulated=False,
        )


def search_upstox_instruments(access_token: str, query: str, exchange: str = "NSE") -> list[dict[str, str | None]]:
    """Return a small, filtered equity/index universe from Upstox instrument search."""
    clean_query = query.strip()
    clean_exchange = exchange.strip().upper()
    if not 2 <= len(clean_query) <= 50:
        raise ValueError("Search text must contain 2 to 50 characters")
    if clean_exchange not in {"NSE", "BSE"}:
        raise ValueError("exchange must be NSE or BSE")
    query_string = urlencode({
        "query": clean_query,
        "exchanges": clean_exchange,
        "segments": "EQ,INDEX",
        "page_number": 1,
        "records": 30,
    })
    payload = _upstox_get(access_token, f"/v2/instruments/search?{query_string}")
    results: list[dict[str, str | None]] = []
    for item in payload.get("data", []):
        segment = str(item.get("segment", ""))
        key = str(item.get("instrument_key", ""))
        trading_symbol = str(item.get("trading_symbol", "")).strip()
        if segment not in ALLOWED_SEGMENTS or not INSTRUMENT_KEY_RE.fullmatch(key) or not trading_symbol:
            continue
        symbol = re.sub(r"[^A-Z0-9._-]+", "-", trading_symbol.upper()).strip("-.")[:32]
        if not symbol:
            continue
        results.append({
            "symbol": symbol,
            "name": str(item.get("name") or trading_symbol)[:160],
            "exchange": clean_exchange,
            "provider_symbol": key,
            "instrument_token": key,
            "isin": str(item.get("isin") or "").strip().upper() or None,
            "source": "Upstox instrument search",
        })
    return results


def fetch_upstox_ltp_quotes(access_token: str, instrument_keys: list[str]) -> dict[str, dict[str, float | str | None]]:
    """Read last traded and previous-close values for a small private index universe."""
    clean_keys = list(dict.fromkeys(key.strip() for key in instrument_keys if key and INSTRUMENT_KEY_RE.fullmatch(key.strip())))
    if not clean_keys:
        return {}
    query = urlencode({"instrument_key": ",".join(clean_keys)})
    payload = _upstox_get(access_token, f"/v3/market-quote/ltp?{query}")
    data = payload.get("data") if isinstance(payload.get("data"), dict) else {}
    wanted = set(clean_keys)
    quotes: dict[str, dict[str, float | str | None]] = {}
    for response_key, item in data.items():
        if not isinstance(item, dict):
            continue
        raw_key = item.get("instrument_token")
        key = str(raw_key) if raw_key else str(response_key).replace(":", "|", 1)
        if key not in wanted:
            continue
        price = _finite_number(item.get("last_price"))
        previous_close = _finite_number(item.get("cp"))
        quotes[key] = {"price": price, "previous_close": previous_close}
    return quotes


def extract_live_update(message: Any, instrument_key: str) -> dict[str, Any] | None:
    """Reduce an SDK feed message to one instrument's current price and OHLC bars."""
    if not isinstance(message, dict):
        return None
    feeds = message.get("feeds")
    if not isinstance(feeds, dict):
        return None
    feed = feeds.get(instrument_key)
    if not isinstance(feed, dict):
        return None

    full_feed = feed.get("fullFeed") or feed.get("ff") or {}
    market_feed = full_feed.get("marketFF") or full_feed.get("indexFF") or {}
    if not isinstance(market_feed, dict):
        market_feed = {}
    ltpc = market_feed.get("ltpc") or feed.get("ltpc") or {}
    if not isinstance(ltpc, dict):
        return None
    try:
        price = float(ltpc["ltp"])
    except (KeyError, TypeError, ValueError):
        return None

    market_ohlc = market_feed.get("marketOHLC") or market_feed.get("market_ohlc") or {}
    ohlc = market_ohlc.get("ohlc", []) if isinstance(market_ohlc, dict) else []
    return {
        "type": "tick",
        "price": price,
        "timestamp": _millis_to_iso(message.get("currentTs") or ltpc.get("ltt")),
        "ohlc": [
            {
                "interval": str(item.get("interval", "")),
                "open": _finite_number(item.get("open")),
                "high": _finite_number(item.get("high")),
                "low": _finite_number(item.get("low")),
                "close": _finite_number(item.get("close")),
                "volume": _finite_number(item.get("vol")),
                "timestamp": _millis_to_iso(item.get("ts")),
            }
            for item in ohlc
            if isinstance(item, dict)
        ],
    }


def _upstox_get(access_token: str, path: str) -> dict[str, Any]:
    request = Request(
        UPSTOX_API + path,
        headers={
            "Content-Type": "application/json",
            "Accept": "application/json",
            # Upstox edge may block urllib's generic default User-Agent (403/1010).
            "User-Agent": "ASTRA/1.0",
            "Authorization": f"Bearer {access_token}",
        },
        method="GET",
    )
    try:
        with urlopen(request, timeout=12) as response:
            payload = json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        error_code = None
        try:
            error_payload = json.loads(error.read(16_384).decode("utf-8"))
            error_code = _upstox_error_code(error_payload)
        except (OSError, UnicodeDecodeError, ValueError):
            pass
        # Retain only the HTTP status and provider error code, never body text or headers.
        raise UpstoxAPIError(status_code=error.code, error_code=error_code) from None
    except (URLError, TimeoutError, OSError, ValueError):
        raise UpstoxAPIError() from None
    if not isinstance(payload, dict) or payload.get("status") != "success":
        raise UpstoxAPIError(error_code=_upstox_error_code(payload))
    return payload


def _upstox_error_code(payload: Any) -> str | None:
    if not isinstance(payload, dict):
        return None
    errors = payload.get("errors")
    if isinstance(errors, list):
        for item in errors:
            if isinstance(item, dict):
                code = item.get("errorCode") or item.get("error_code") or item.get("code")
                if code is not None:
                    return str(code)[:80]
    code = payload.get("errorCode") or payload.get("error_code") or payload.get("code")
    return str(code)[:80] if code is not None else None


def _candle_from_row(row: list[Any], interval: str, *, complete: bool) -> Candle:
    if len(row) < 6:
        raise RuntimeError("Upstox returned an invalid candle row")
    timestamp = datetime.fromisoformat(str(row[0]).replace("Z", "+00:00"))
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=MARKET_TIMEZONE)
    now = datetime.now(timezone.utc)
    unit, _, minutes = INTERVAL_PATHS[interval]
    if unit == "days":
        local = timestamp.astimezone(MARKET_TIMEZONE)
        local_now = now.astimezone(MARKET_TIMEZONE)
        complete = complete and (
            local_now.date() > local.date()
            or (local_now.date() == local.date() and local_now.hour * 60 + local_now.minute >= 15 * 60 + 30)
        )
    else:
        complete = complete and timestamp.astimezone(timezone.utc) + timedelta(minutes=minutes) <= now
    return Candle(
        timestamp=timestamp.astimezone(timezone.utc),
        open=float(row[1]),
        high=float(row[2]),
        low=float(row[3]),
        close=float(row[4]),
        volume=float(row[5]),
        complete=complete,
    )


def _millis_to_iso(value: Any) -> str | None:
    try:
        milliseconds = int(value)
        return datetime.fromtimestamp(milliseconds / 1000, tz=timezone.utc).isoformat()
    except (TypeError, ValueError, OSError):
        return None


def _finite_number(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number and abs(number) != float("inf") else None
