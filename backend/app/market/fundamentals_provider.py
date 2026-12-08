"""Automatic, private-use retrieval of Upstox company fundamentals."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from threading import Lock, RLock
from time import monotonic
from typing import Any
from urllib.parse import quote

from app.market.upstox import UpstoxAPIError, _upstox_get


FUNDAMENTALS_TTL_SECONDS = 60 * 60
_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_CACHE_LOCK = RLock()
_KEY_LOCKS: dict[str, Lock] = {}

FUNDAMENTAL_SOURCES = {
    "profile": "https://upstox.com/developer/api-documentation/get-company-profile/",
    "balance_sheet": "https://upstox.com/developer/api-documentation/get-balance-sheet/",
    "cash_flow": "https://upstox.com/developer/api-documentation/get-cash-flow/",
    "income_statement": "https://upstox.com/developer/api-documentation/get-income-statement/",
    "share_holdings": "https://upstox.com/developer/api-documentation/get-share-holdings/",
    "key_ratios": "https://upstox.com/developer/api-documentation/get-key-ratios/",
    "corporate_actions": "https://upstox.com/developer/api-documentation/get-corporate-actions/",
    "competitors": "https://upstox.com/developer/api-documentation/get-competitors/",
}


def fetch_upstox_fundamentals(
    access_token: str,
    isin: str,
    instrument_key: str,
    *,
    refresh: bool = False,
) -> dict[str, Any]:
    """Fetch the structured Upstox fundamentals suite, cached per ISIN for one hour."""
    clean_isin = isin.strip().upper()
    if len(clean_isin) != 12 or not clean_isin.isalnum():
        raise ValueError("A valid equity ISIN is required for company fundamentals")
    if not access_token:
        raise ValueError("Upstox fundamentals are not configured")

    with _CACHE_LOCK:
        key_lock = _KEY_LOCKS.setdefault(clean_isin, Lock())
    with key_lock:
        now = monotonic()
        with _CACHE_LOCK:
            cached = _CACHE.get(clean_isin)
            if not refresh and cached and now - cached[0] < FUNDAMENTALS_TTL_SECONDS:
                return cached[1]

        encoded_isin = quote(clean_isin, safe="")
        encoded_key = quote(instrument_key.strip(), safe="")
        paths = {
            "profile": f"/v2/fundamentals/{encoded_isin}/profile",
            "balance_sheet": f"/v2/fundamentals/{encoded_isin}/balance-sheet?type=consolidated&fs=true",
            "cash_flow": f"/v2/fundamentals/{encoded_isin}/cash-flow?type=consolidated&fs=true",
            "income_statement_yearly": f"/v2/fundamentals/{encoded_isin}/income-statement?type=consolidated&time_period=yearly&fs=true",
            "income_statement_quarterly": f"/v2/fundamentals/{encoded_isin}/income-statement?type=consolidated&time_period=quarterly&fs=true",
            "share_holdings": f"/v2/fundamentals/{encoded_isin}/share-holdings",
            "key_ratios": f"/v2/fundamentals/{encoded_isin}/key-ratios",
            "corporate_actions": f"/v2/fundamentals/{encoded_isin}/corporate-actions",
            "competitors": f"/v2/fundamentals/{encoded_key}/competitors",
        }
        endpoints: dict[str, dict[str, Any]] = {}

        def retrieve(item: tuple[str, str]) -> tuple[str, dict[str, Any]]:
            name, path = item
            try:
                payload = _upstox_get(access_token, path)
                data = payload.get("data")
                if not isinstance(data, (dict, list)):
                    return name, {"state": "unavailable", "data": None, "reason": "No structured data returned"}
                return name, {"state": "available", "data": data, "reason": None}
            except UpstoxAPIError as error:
                detail = f"HTTP {error.status_code}" if error.status_code else "Request failed"
                if error.error_code:
                    detail += f" · Upstox {error.error_code}"
                return name, {"state": "unavailable", "data": None, "reason": detail}
            except Exception:
                return name, {"state": "unavailable", "data": None, "reason": "Request failed"}

        with ThreadPoolExecutor(max_workers=9, thread_name_prefix="astra-fundamentals") as pool:
            futures = [pool.submit(retrieve, item) for item in paths.items()]
            for future in as_completed(futures):
                name, result = future.result()
                endpoints[name] = result

        payload = {
            "isin": clean_isin,
            "instrument_key": instrument_key,
            "retrieved_at": datetime.now(timezone.utc).isoformat(),
            "endpoints": endpoints,
            "source_urls": FUNDAMENTAL_SOURCES,
        }
        with _CACHE_LOCK:
            _CACHE[clean_isin] = (monotonic(), payload)
        return payload

