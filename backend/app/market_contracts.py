"""Pure Phase 1 market availability contract; no provider means no prices."""

from datetime import datetime, timezone


INDEXES = (
    ("NIFTY 50", "NIFTY50"),
    ("SENSEX", "SENSEX"),
    ("BANK NIFTY", "BANKNIFTY"),
    ("INDIA VIX", "INDIAVIX"),
)


def market_overview_payload(
    *, provider_configured: bool = False, adapter_ready: bool = False
) -> dict:
    if adapter_ready:
        # A provider adapter must replace this function before any quote is exposed.
        raise NotImplementedError("No licensed market-data adapter is implemented")

    reason = (
        "market_data_adapter_not_implemented"
        if provider_configured
        else "market_data_provider_not_configured"
    )
    return {
        "as_of": datetime.now(timezone.utc).isoformat(),
        "provider_state": "unavailable",
        "provider_reason": reason,
        "indices": [
            {
                "name": name,
                "symbol": symbol,
                "price": None,
                "change_percent": None,
                "state": "unavailable",
                "reason": reason,
                "source": None,
                "as_of": None,
            }
            for name, symbol in INDEXES
        ],
    }


def system_status_payload(
    *, supabase_configured: bool = False, market_data_configured: bool = False,
    market_data_adapter_ready: bool = False, openai_configured: bool = False,
) -> dict:
    reasons = []
    if not supabase_configured:
        reasons.append("supabase_not_configured")
    if not market_data_adapter_ready:
        reasons.append(
            "market_data_adapter_not_implemented"
            if market_data_configured
            else "market_data_provider_not_configured"
        )
    if openai_configured:
        reasons.append("openai_access_unverified")
    else:
        reasons.append("openai_not_configured")
    if supabase_configured:
        reasons.append("database_connection_unverified")
    return {
        "api": "available",
        "database": "unavailable" if not supabase_configured else "degraded",
        "market_data": "available" if market_data_adapter_ready else "unavailable",
        "openai": "unavailable" if not openai_configured else "degraded",
        "live_execution": "disabled",
        "reasons": reasons,
    }

