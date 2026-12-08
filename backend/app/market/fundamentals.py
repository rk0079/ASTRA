"""Fail-closed official-filing review and signal alignment rules."""

from __future__ import annotations

from typing import Any, Iterable


REQUIRED_FUNDAMENTAL_CHECKS = (
    {"id": "filing_recency", "label": "Filing quality, reporting basis, recency, and restatements"},
    {"id": "income_trend", "label": "Income statement growth, margins, and per-share earnings"},
    {"id": "balance_sheet", "label": "Balance sheet leverage, liquidity, and solvency"},
    {"id": "cash_flow_quality", "label": "Cash flow, working capital, and earnings quality"},
    {"id": "profitability", "label": "Profitability, returns, and capital allocation"},
    {"id": "valuation_peers", "label": "Valuation scenarios and comparable companies"},
    {"id": "shareholding_dilution", "label": "Shareholding changes, pledges, and dilution"},
    {"id": "corporate_actions", "label": "Corporate actions and material exchange disclosures"},
    {"id": "auditor_governance", "label": "Auditor, governance, and accounting-quality flags"},
)

_REVIEW_WEIGHTS = {
    "income_trend": 1.0,
    "balance_sheet": 1.5,
    "cash_flow_quality": 1.5,
    "profitability": 1.0,
    "valuation_peers": 1.0,
    "shareholding_dilution": 1.0,
    "corporate_actions": 0.5,
    "auditor_governance": 1.5,
}
_CRITICAL_NEGATIVE_CHECKS = {"balance_sheet", "cash_flow_quality", "auditor_governance"}


def validate_review_row(row: dict[str, Any], available_filings: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """Revalidate a review and its citations against the caller's RLS-visible filings."""
    filing_ids = {
        str(filing.get("id"))
        for filing in available_filings
        if filing.get("extraction_status") == "extracted"
        and filing.get("official_source_confirmed") is True
        and str(filing.get("symbol", "")).upper() == str(row.get("symbol", "")).upper()
        and str(filing.get("exchange", "")).upper() == str(row.get("exchange", "")).upper()
    }
    checks = row.get("checks")
    check_results: dict[str, dict[str, Any]] = {}
    valid = row.get("review_state") == "complete" and bool(row.get("verified_at")) and isinstance(checks, dict)

    for check in REQUIRED_FUNDAMENTAL_CHECKS:
        check_id = check["id"]
        result = checks.get(check_id) if isinstance(checks, dict) else None
        if not isinstance(result, dict):
            valid = False
            continue
        citations = result.get("filing_ids")
        cited_ids = {str(item) for item in citations} if isinstance(citations, list) else set()
        evidence = result.get("evidence_excerpt")
        page_number = result.get("page_number")
        assessment = result.get("assessment")
        verified = (
            result.get("verified") is True
            and isinstance(assessment, str)
            and assessment in {"positive", "neutral", "negative"}
            and isinstance(evidence, str)
            and len(evidence.strip()) >= 10
            and isinstance(page_number, int)
            and page_number >= 1
            and bool(cited_ids & filing_ids)
        )
        if not verified:
            valid = False
        check_results[check_id] = {"verified": verified, "assessment": assessment}

    ratings = {
        check_id: item["assessment"]
        for check_id, item in check_results.items()
        if item["verified"] and check_id in _REVIEW_WEIGHTS
    }
    score = sum(
        _REVIEW_WEIGHTS[check_id] * (1 if rating == "positive" else -1 if rating == "negative" else 0)
        for check_id, rating in ratings.items()
    )
    critical_negative = any(ratings.get(check_id) == "negative" for check_id in _CRITICAL_NEGATIVE_CHECKS)
    bias = "pending" if not valid else "negative" if critical_negative or score <= -2.0 else "positive" if score >= 2.0 else "neutral"
    return {
        "symbol": str(row.get("symbol", "")).upper(),
        "exchange": str(row.get("exchange", "")).upper(),
        "state": "complete" if valid else "pending",
        "bias": bias,
        "score": round(score, 2) if valid else None,
        "positive_count": sum(1 for value in ratings.values() if value == "positive") if valid else 0,
        "negative_count": sum(1 for value in ratings.values() if value == "negative") if valid else 0,
        "neutral_count": sum(1 for value in ratings.values() if value == "neutral") if valid else 0,
        "verified_at": row.get("verified_at") if valid else None,
    }


def fundamental_review_status(
    reviews: dict[tuple[str, str], dict[str, Any]] | None = None,
    instruments: Iterable[dict[str, Any]] = (),
) -> dict[str, Any]:
    """Describe the review state for each scanned symbol without guessing missing facts."""
    review_map = reviews or {}
    symbols = list(instruments)
    items = []
    for instrument in symbols:
        symbol = str(instrument.get("symbol", "")).upper()
        exchange = str(instrument.get("exchange", "")).upper()
        review = review_map.get((symbol, exchange), {})
        items.append({
            "symbol": symbol,
            "exchange": exchange,
            "state": review.get("state", "pending"),
            "bias": review.get("bias", "pending"),
            "positive_count": review.get("positive_count", 0),
            "negative_count": review.get("negative_count", 0),
            "neutral_count": review.get("neutral_count", 0),
            "verified_at": review.get("verified_at"),
        })
    complete_count = sum(1 for item in items if item["state"] == "complete")
    state = "complete" if items and complete_count == len(items) else "partial" if complete_count else "pending"
    return {
        "state": state,
        "source": "official_filings",
        "complete": bool(items) and complete_count == len(items),
        "required_checks": list(REQUIRED_FUNDAMENTAL_CHECKS),
        "items": items,
        "message": (
            "All scanned symbols have a verified official-filing review."
            if state == "complete"
            else "Buy/Sell signals stay withheld until all nine checks are verified against official filings for each symbol."
        ),
    }


def withhold_directional_signals(
    signals: list[dict[str, Any]],
    review: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """Allow a directional output only when completed fundamentals agree with technical direction."""
    fundamental_state = (review or {}).get("state", "pending")
    fundamental_bias = (review or {}).get("bias", "pending")
    gated: list[dict[str, Any]] = []
    for signal in signals:
        item = dict(signal)
        technical_direction = str(item.get("direction", "NO_TRADE"))
        item["technical_direction"] = technical_direction
        item["fundamental_status"] = fundamental_state
        item["fundamental_bias"] = fundamental_bias

        aligned = (
            fundamental_state == "complete"
            and ((technical_direction == "BULLISH" and fundamental_bias == "positive")
                 or (technical_direction == "BEARISH" and fundamental_bias == "negative"))
        )
        if technical_direction in {"BULLISH", "BEARISH"} and not aligned:
            item["direction"] = "NO_TRADE"
            item["entry_reference"] = None
            item["stop_reference"] = None
            item["target_reference"] = None
            item["risk_reward_ratio"] = None
            if fundamental_state != "complete":
                item["explanation"] = (
                    f"Technical setup is {technical_direction}, but the official-filing review is incomplete. "
                    "No final Buy/Sell signal is issued."
                )
            elif fundamental_bias == "neutral":
                item["explanation"] = (
                    f"Technical setup is {technical_direction}, while the verified fundamental assessment is neutral. "
                    "No final Buy/Sell signal is issued."
                )
            else:
                item["explanation"] = (
                    f"Technical setup is {technical_direction}, but verified fundamentals do not align "
                    f"(fundamental bias: {fundamental_bias}). No final Buy/Sell signal is issued."
                )
        elif aligned:
            item["explanation"] = (
                f"Technical setup ({technical_direction}) aligns with the verified official-filing assessment "
                f"(fundamental bias: {fundamental_bias}). Research signal only; no order is placed."
            )

        gated.append(item)
    return gated

