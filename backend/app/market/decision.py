"""Typed, fail-closed central decision contract for ASTRA."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


Timeframe = Literal["intraday", "swing", "short_term", "long_term"]
Verdict = Literal["STRONG BUY", "BUY", "WAIT", "AVOID", "SELL / EXIT", "INSUFFICIENT DATA"]
EvidenceState = Literal["available", "partial", "unavailable"]


# Candidate v1 scoring configuration. It is deliberately disabled until the
# component inputs and final verdicts pass point-in-time out-of-sample review.
# Keep weights and thresholds here versioned with the methodology document.
DECISION_MODEL_CONFIG = {
    "version": "astra-decision-v1",
    "score_enabled": False,
    "dimension_weights": {
        "technical_strength": 0.25,
        "fundamental_quality": 0.30,
        "market_alignment": 0.15,
        "institutional_activity": 0.10,
        "risk_quality": 0.20,
    },
    "verdict_thresholds": {
        "strong_buy_min": 80,
        "buy_min": 65,
        "wait_min": 45,
        "avoid_below": 45,
    },
    "require_all_dimensions": True,
    "critical_overrides": (
        "missing_or_stale_market_data",
        "incomplete_fundamental_review",
        "critical_governance_or_audit_risk",
        "risk_limit_breach",
        "unvalidated_model",
    ),
}


def validate_decision_model_config(config: dict[str, Any] = DECISION_MODEL_CONFIG) -> None:
    """Fail fast if the versioned, currently inactive model config is edited incorrectly."""
    weights = config.get("dimension_weights", {})
    required = {
        "technical_strength", "fundamental_quality", "market_alignment",
        "institutional_activity", "risk_quality",
    }
    if set(weights) != required or any(not isinstance(weight, (int, float)) or weight < 0 for weight in weights.values()):
        raise ValueError("Decision model weights must define five non-negative dimensions.")
    if abs(sum(weights.values()) - 1.0) > 1e-9:
        raise ValueError("Decision model weights must sum to 1.0.")
    thresholds = config.get("verdict_thresholds", {})
    if not (0 <= thresholds.get("wait_min", -1) < thresholds.get("buy_min", -1) < thresholds.get("strong_buy_min", -1) <= 100):
        raise ValueError("Decision verdict score thresholds are out of order.")


validate_decision_model_config()


class ScoreComponent(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    score: int | None = Field(default=None, ge=0, le=100)
    state: EvidenceState
    explanation: str
    evidence: list[str] = Field(default_factory=list)
    missing_data: list[str] = Field(default_factory=list)


class DecisionDataQuality(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    state: EvidenceState
    provider: str
    simulated: bool
    usable: bool
    stale: bool
    as_of: str | None
    reasons: list[str] = Field(default_factory=list)


class DecisionSource(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str
    as_of: str | None = None
    reference: str | None = None


class DecisionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    instrument_id: str
    symbol: str
    company_name: str
    exchange: str
    timeframe: Timeframe
    verdict: Verdict
    latest_price: float | None = None
    daily_change_percent: float | None = None
    market_data_as_of: str | None = None
    decision_score: int | None = Field(default=None, ge=0, le=100)
    score_components: dict[str, ScoreComponent]
    explanation: str
    suggested_action: str
    positive_factors: list[str]
    negative_factors: list[str]
    missing_evidence: list[str]
    entry_zone: dict[str, float] | None = None
    targets: dict[str, float] | None = None
    stop_loss: float | None = None
    risk_reward: float | None = None
    suggested_holding_period: str | None = None
    invalidation_conditions: list[str]
    forecast_probabilities: dict[str, float] | None = None
    data_quality: DecisionDataQuality
    data_sources: list[DecisionSource]
    analysis_timestamp: datetime
    model_version: str
    validation_status: Literal["blocked", "research_only", "eligible"]


def build_decision(
    instrument: dict[str, Any],
    timeframe: Timeframe,
    row: dict[str, Any],
    fundamental_report: dict[str, Any] | None,
    market_activity: dict[str, Any] | None = None,
) -> DecisionResponse:
    """Summarize verified evidence without inventing a score or a trade plan."""
    quality_raw = row.get("quality") if isinstance(row.get("quality"), dict) else {}
    reasons = [str(value) for value in quality_raw.get("reasons", []) if value]
    simulated = bool(row.get("simulated"))
    usable = bool(quality_raw.get("usable"))
    stale = bool(quality_raw.get("stale"))
    price = row.get("price")
    as_of = row.get("data_timestamp")

    report = fundamental_report if isinstance(fundamental_report, dict) else {}
    activity = market_activity if isinstance(market_activity, dict) else {}
    summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
    fundamental_complete = summary.get("state") == "complete"
    missing = list(dict.fromkeys(str(value) for value in summary.get("missing_checks", []) if value))
    if not as_of or price is None:
        missing.append("A timestamped market price is unavailable.")
    if simulated:
        missing.append("Verified exchange market data is unavailable; the selected feed is simulated.")
    if not usable or stale:
        missing.extend(reasons or ["Market candles did not pass the data-quality checks."])
    if not fundamental_complete:
        missing.append("Required company fundamentals are not fully verified.")
    activity_missing = [str(value) for value in activity.get("missing_data", []) if value]
    if not activity or activity.get("state") != "available":
        missing.extend(activity_missing or ["Upstox institutional-flow and derivatives data is unavailable."])
    else:
        missing.extend(activity_missing)
    missing.append("Stock-specific delivery history and delivery percentage are unavailable.")
    # These dimensions remain unavailable until their sources and documented
    # scoring/calibration are connected.
    missing.extend([
        "Market breadth, sector strength, and macro alignment are unavailable.",
        "The combined decision-score model has not passed out-of-sample validation.",
    ])
    missing = list(dict.fromkeys(missing))

    signals = row.get("signals") if isinstance(row.get("signals"), list) else []
    technical_directions = {
        str(item.get("technical_direction", item.get("direction", ""))): item
        for item in signals if isinstance(item, dict)
    }
    positive = [
        f"{item.get('strategy_name', 'A technical rule')} found a bullish setup: {item.get('explanation', '')}"
        for direction, item in technical_directions.items()
        if direction == "BULLISH" and item.get("explanation")
    ][:3]
    negative = [
        f"{item.get('strategy_name', 'A technical rule')} found a bearish setup: {item.get('explanation', '')}"
        for direction, item in technical_directions.items()
        if direction == "BEARISH" and item.get("explanation")
    ][:3]
    for finding in (report.get("findings") if isinstance(report.get("findings"), list) else []):
        if len(negative) >= 3:
            break
        if isinstance(finding, str) and finding not in negative:
            negative.append(finding)
    if not positive and not negative:
        negative.append("No directional technical evidence is available from the selected data window.")

    technical_available = not simulated and usable and not stale and bool(as_of)
    fundamentals_state: EvidenceState = "available" if fundamental_complete else "partial" if report else "unavailable"
    components = {
        "technical_strength": ScoreComponent(
            score=None,
            state="partial" if technical_available else "unavailable",
            explanation="Timestamped technical evidence is shown, but it has no validated 0–100 component score yet.",
            evidence=positive[:2] + negative[:2],
            missing_data=[] if technical_available else ["A usable, non-simulated market series is required."],
        ),
        "fundamental_quality": ScoreComponent(
            score=None,
            state=fundamentals_state,
            explanation="Financial facts and evidence gaps are available in the Fundamental Analysis workspace; no validated score weights are configured.",
            evidence=[f"{summary.get('completed_checks', 0)} of {summary.get('total_checks', 0)} required checks complete."],
            missing_data=missing[:8],
        ),
        "market_alignment": ScoreComponent(score=None, state="unavailable", explanation="Market breadth, sector, and macro inputs are not connected.", missing_data=["NIFTY/sector/macro alignment"]),
        "institutional_activity": ScoreComponent(
            score=None,
            state=("available" if activity.get("state") == "available" else "partial" if activity.get("state") == "partial" else "unavailable"),
            explanation=(
                "Upstox market-wide FII/DII flows and the selected stock's nearest option-chain open interest are shown when available. "
                "These are context only and do not have a validated decision score."
                if activity else "Upstox institutional-flow and derivatives data has not been retrieved."
            ),
            evidence=[str(value) for value in activity.get("evidence", []) if value],
            missing_data=(activity_missing + ["Stock-specific delivery history is unavailable."] if activity else ["FII/DII flows and option-chain open interest"]),
        ),
        "risk_quality": ScoreComponent(
            score=None,
            state="partial" if usable and not stale and not simulated else "unavailable",
            explanation="Data quality is checked, but decision-level risk scoring and user-specific sizing are not validated.",
            evidence=reasons[:3],
            missing_data=["Validated risk model and user risk settings"],
        ),
    }

    data_state = "available" if not simulated and usable and not stale and price is not None else "partial" if price is not None else "unavailable"
    verdict: Verdict = "INSUFFICIENT DATA"
    explanation = (
        "ASTRA has some market or company evidence, but important required checks are still missing. "
        "It is not issuing a Buy or Sell signal."
    )
    status: Literal["blocked", "research_only", "eligible"] = "blocked"

    sources = [DecisionSource(
        name=str(row.get("provider", "Market data")),
        as_of=as_of,
        reference="https://upstox.com/developer/api-documentation/historical-data-v3/" if row.get("provider") == "upstox" else None,
    )]
    source_refs = report.get("sources") if isinstance(report.get("sources"), dict) else {}
    if report:
        for name, reference in source_refs.items():
            if isinstance(reference, str):
                sources.append(DecisionSource(name=f"Upstox {name.replace('_', ' ')}", as_of=report.get("retrieved_at"), reference=reference))
    if activity:
        for reference in activity.get("sources", []):
            if isinstance(reference, str):
                sources.append(DecisionSource(
                    name="Upstox FII/DII and options market data",
                    as_of=activity.get("retrieved_at"),
                    reference=reference,
                ))
    return DecisionResponse(
        instrument_id=str(instrument.get("isin") or instrument.get("provider_symbol") or instrument.get("symbol", "")),
        symbol=str(instrument.get("symbol", "")).upper(),
        company_name=str(instrument.get("name", instrument.get("symbol", ""))),
        exchange=str(instrument.get("exchange", "")).upper(),
        timeframe=timeframe,
        verdict=verdict,
        latest_price=price if isinstance(price, (int, float)) else None,
        daily_change_percent=row.get("daily_change_percent") if isinstance(row.get("daily_change_percent"), (int, float)) else None,
        market_data_as_of=as_of,
        decision_score=None,
        score_components=components,
        explanation=explanation,
        suggested_action=(
            "Wait for the required market, company, and risk evidence to be verified. "
            "ASTRA has not issued a Buy or Sell signal, and no trade levels are supported."
        ),
        positive_factors=positive,
        negative_factors=negative,
        missing_evidence=missing,
        entry_zone=None,
        targets=None,
        stop_loss=None,
        risk_reward=None,
        suggested_holding_period=None,
        invalidation_conditions=[
            "Reassess if market data becomes stale or fails validation.",
            "Reassess after material company filings, audit findings, or ownership changes are verified.",
        ],
        forecast_probabilities=None,
        data_quality=DecisionDataQuality(
            state=data_state,
            provider=str(row.get("provider", "unknown")),
            simulated=simulated,
            usable=usable,
            stale=stale,
            as_of=as_of,
            reasons=reasons,
        ),
        data_sources=sources,
        analysis_timestamp=datetime.now(timezone.utc),
        model_version=DECISION_MODEL_CONFIG["version"],
        validation_status=status,
    )
