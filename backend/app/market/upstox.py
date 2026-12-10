"""Personal-use Upstox candle history, instrument search, and feed helpers."""

from __future__ import annotations

import json
import re
import copy
import hashlib
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, quote
from urllib.request import Request, urlopen

from app.market.models import Candle, CandleBatch, Instrument, ProviderHealth
from app.market.provider import MARKET_TIMEZONE, SUPPORTED_INTERVALS


UPSTOX_API = "https://api.upstox.com"
ALLOWED_SEGMENTS = {"NSE_EQ", "BSE_EQ", "NSE_INDEX", "BSE_INDEX"}
INSTRUMENT_KEY_RE = re.compile(r"^(?:NSE|BSE)_(?:EQ|INDEX)\|[A-Za-z0-9 .&_-]{1,80}$")
_MARKET_ACTIVITY_CACHE: dict[tuple[str, str], tuple[float, dict[str, Any]]] = {}
_MARKET_ACTIVITY_CACHE_LOCK = threading.Lock()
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
        requested_calendar_days = int(trading_days * 1.45) + 7
        # Upstox V3 limits historical ranges to one month for minute intervals
        # through 15m, one quarter for longer minute/hour intervals, and one
        # decade for daily candles. Stay a little inside the month/quarter edges.
        max_calendar_days = 30 if unit == "minutes" and candle_minutes <= 15 else (
            89 if unit in {"minutes", "hours"} else 3650
        )
        calendar_days = min(max_calendar_days, requested_calendar_days)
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


def fetch_upstox_market_activity(access_token: str, instrument_key: str) -> dict[str, Any]:
    """Fetch documented Upstox FII/DII cash flows and, when listed, an option-chain snapshot."""
    if not instrument_key or not INSTRUMENT_KEY_RE.fullmatch(instrument_key):
        raise ValueError("Select an NSE or BSE instrument from Upstox search first")

    cache_key = (hashlib.sha256(access_token.encode("utf-8")).hexdigest()[:20], instrument_key)
    now_monotonic = time.monotonic()
    with _MARKET_ACTIVITY_CACHE_LOCK:
        cached = _MARKET_ACTIVITY_CACHE.get(cache_key)
        if cached and now_monotonic - cached[0] < 300:
            return copy.deepcopy(cached[1])

    retrieved_at = datetime.now(timezone.utc)
    from_date = (datetime.now(MARKET_TIMEZONE).date() - timedelta(days=45)).isoformat()
    data: dict[str, Any] = {
        "provider": "Upstox Market Information API",
        "retrieved_at": retrieved_at.isoformat(),
        "state": "unavailable",
        "evidence": [],
        "missing_data": [],
        "fii": None,
        "dii": None,
        "options": None,
        "sources": [],
    }

    fii_query = urlencode([
        ("data_type", "NSE_EQ|CASH"),
        ("data_type", "NSE_FO|STOCK_FUTURES"),
        ("data_type", "NSE_FO|INDEX_FUTURES"),
        ("interval", "1D"),
        ("from", from_date),
    ])
    dii_query = urlencode({"data_type": "NSE_EQ|CASH", "interval": "1D", "from": from_date})
    option_query = urlencode({"instrument_key": instrument_key, "expiry_date": "current_month"})
    with ThreadPoolExecutor(max_workers=3, thread_name_prefix="astra-upstox-context") as pool:
        requests = {
            "fii": pool.submit(_upstox_get, access_token, f"/v2/market/fii?{fii_query}"),
            "dii": pool.submit(_upstox_get, access_token, f"/v2/market/dii?{dii_query}"),
            "options": pool.submit(_upstox_get, access_token, f"/v2/option/chain?{option_query}"),
        }
        for key, label in (("fii", "FII"), ("dii", "DII")):
            try:
                payload = requests[key].result()
                records = payload.get("data", {}).get("NSE_EQ|CASH", []) if isinstance(payload.get("data"), dict) else []
                summary = _summarize_institutional_flow(records)
                if summary:
                    data[key] = summary
                    data["evidence"].append(_flow_explanation(label, summary))
                else:
                    data["missing_data"].append(f"Recent {label} cash-flow records were not returned.")
            except UpstoxAPIError:
                data["missing_data"].append(f"Upstox {label} cash-flow data could not be retrieved.")
        try:
            chain_payload = requests["options"].result()
            chain = chain_payload.get("data", [])
            first_expiry = next((str(row.get("expiry")) for row in chain if isinstance(row, dict) and row.get("expiry")), "current month") if isinstance(chain, list) else "current month"
            options = _summarize_option_chain(chain, first_expiry)
            if options:
                data["options"] = options
                data["evidence"].append(_option_chain_explanation(options))
            else:
                data["missing_data"].append("Upstox returned no usable option-chain open interest for the current month.")
        except UpstoxAPIError:
            data["missing_data"].append("Option-chain data is unavailable for this instrument or Upstox request.")

    data["sources"].extend([
        "https://upstox.com/developer/api-documentation/get-fii-data/",
        "https://upstox.com/developer/api-documentation/get-dii-data/",
        "https://upstox.com/developer/api-documentation/get-pc-option-chain/",
    ])

    available = sum(data[key] is not None for key in ("fii", "dii", "options"))
    data["state"] = "available" if available == 3 else "partial" if available else "unavailable"
    with _MARKET_ACTIVITY_CACHE_LOCK:
        expired = [key for key, value in _MARKET_ACTIVITY_CACHE.items() if time.monotonic() - value[0] >= 300]
        for key in expired:
            _MARKET_ACTIVITY_CACHE.pop(key, None)
        _MARKET_ACTIVITY_CACHE[cache_key] = (time.monotonic(), copy.deepcopy(data))
    return data


def _summarize_institutional_flow(records: Any) -> dict[str, Any] | None:
    if not isinstance(records, list):
        return None
    valid = []
    for item in records:
        if not isinstance(item, dict):
            continue
        stamp = _finite_number(item.get("time_stamp"))
        buy = _finite_number(item.get("buy_amount"))
        sell = _finite_number(item.get("sell_amount"))
        if stamp is None or buy is None or sell is None:
            continue
        valid.append((int(stamp), buy - sell))
    if not valid:
        return None
    valid.sort(key=lambda item: item[0])
    recent = valid[-5:]
    return {
        "latest_net_inr": round(recent[-1][1], 2),
        "recent_five_session_net_inr": round(sum(value for _, value in recent), 2),
        "latest_timestamp": _millis_to_iso(recent[-1][0]),
        "sessions": len(recent),
    }


def _flow_explanation(label: str, summary: dict[str, Any]) -> str:
    net = summary["latest_net_inr"]
    direction = "net buying" if net > 0 else "net selling" if net < 0 else "flat net flow"
    crores = abs(net) / 10_000_000
    day = str(summary.get("latest_timestamp", ""))[:10] or "date unavailable"
    return f"Market-wide {label} cash flow showed {direction} of ₹{crores:.2f} crore on {day}; it is not stock-specific."


def _summarize_option_chain(chain: Any, expiry: str) -> dict[str, Any] | None:
    if not isinstance(chain, list) or not chain:
        return None
    calls = puts = previous_calls = previous_puts = 0.0
    strikes = 0
    spot = None
    for row in chain:
        if not isinstance(row, dict):
            continue
        call = row.get("call_options", {}).get("market_data", {}) if isinstance(row.get("call_options"), dict) else {}
        put = row.get("put_options", {}).get("market_data", {}) if isinstance(row.get("put_options"), dict) else {}
        call_oi = _finite_number(call.get("oi"))
        put_oi = _finite_number(put.get("oi"))
        if call_oi is None and put_oi is None:
            continue
        calls += call_oi or 0.0
        puts += put_oi or 0.0
        previous_calls += _finite_number(call.get("prev_oi")) or 0.0
        previous_puts += _finite_number(put.get("prev_oi")) or 0.0
        spot = spot or _finite_number(row.get("underlying_spot_price"))
        strikes += 1
    if strikes == 0:
        return None
    return {
        "expiry": expiry,
        "strike_count": strikes,
        "total_call_oi": int(calls),
        "total_put_oi": int(puts),
        "total_call_oi_change": int(calls - previous_calls),
        "total_put_oi_change": int(puts - previous_puts),
        "put_call_oi_ratio": round(puts / calls, 4) if calls > 0 else None,
        "spot_price": spot,
    }


def _option_chain_explanation(summary: dict[str, Any]) -> str:
    ratio = summary.get("put_call_oi_ratio")
    ratio_text = f"put/call open-interest ratio {ratio:.2f}" if isinstance(ratio, (int, float)) else "put/call ratio unavailable"
    return f"Nearest options expiry {summary['expiry']} has {summary['strike_count']} strikes and {ratio_text}; options data is context, not a standalone stock signal."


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

