"""Typed central decision contract with provisional signals gated on market-data quality."""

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
    "version": "astra-decision-v1.2",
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


class BreakoutScenario(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    state: Literal["confirmed", "near", "not_triggered", "unavailable"]
    level: float | None = None
    condition: str
    relative_volume: float | None = None
    volume_confirmed: bool | None = None
    probability_percent: float | None = Field(default=None, ge=0, le=100)
    probability_note: str


class TechnicalScenario(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    method_version: Literal["atr-range-v1"] = "atr-range-v1"
    state: Literal["available", "watching", "unavailable"]
    direction: Literal["BULLISH", "BEARISH", "MIXED", "NONE"]
    evidence_count: int = Field(ge=0)
    entry_reference: float | None = None
    stop_reference: float | None = None
    target_1: float | None = None
    target_2: float | None = None
    risk_reward_to_target_2: float | None = None
    atr14: float | None = None
    upside_breakout: BreakoutScenario
    downside_breakout: BreakoutScenario
    explanation: str
    limitation: str


class NextCandleOutlook(BaseModel):
    """Transparent next-bar direction bias from active completed-candle rules."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    method_version: Literal["completed-candle-rules-v1"] = "completed-candle-rules-v1"
    state: Literal["available", "unavailable"]
    horizon: Literal["next 15-minute candle", "next daily candle"]
    bias: Literal["UP BIAS", "DOWN BIAS", "NEUTRAL", "UNAVAILABLE"]
    bullish_rules: int = Field(ge=0)
    bearish_rules: int = Field(ge=0)
    evidence_count: int = Field(ge=0)
    as_of: str | None
    last_close: float | None
    range_reference_low: float | None
    range_reference_high: float | None
    range_method: str
    evidence: list[str] = Field(default_factory=list)
    explanation: str
    limitation: str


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
    technical_scenario: TechnicalScenario
    next_candle_outlook: NextCandleOutlook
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
    """Summarize evidence; issue provisional directions only from fresh, validated market rules."""
    quality_raw = row.get("quality") if isinstance(row.get("quality"), dict) else {}
    reasons = [str(value) for value in quality_raw.get("reasons", []) if value]
    simulated = bool(row.get("simulated"))
    usable = bool(quality_raw.get("usable"))
    stale = bool(quality_raw.get("stale"))
    price = row.get("price")
    price_ready = isinstance(price, (int, float)) and not isinstance(price, bool) and price > 0
    as_of = row.get("data_timestamp")

    report = fundamental_report if isinstance(fundamental_report, dict) else {}
    activity = market_activity if isinstance(market_activity, dict) else {}
    summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
    fundamental_complete = summary.get("state") == "complete"
    missing = list(dict.fromkeys(str(value) for value in summary.get("missing_checks", []) if value))
    if not as_of or not price_ready:
        missing.append("A timestamped, positive market price is unavailable.")
    if simulated:
        missing.append("Verified exchange market data is unavailable; the selected feed is simulated.")
    if not usable or stale:
        missing.extend(reasons or ["Market candles did not pass the data-quality checks."])
    if not fundamental_complete:
        missing.append("Company fundamentals are incomplete; any displayed direction uses technical rules only.")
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
    technical_scenario = _build_technical_scenario(
        row=row,
        signals=signals,
        usable=usable,
        stale=stale,
        simulated=simulated,
        timeframe=timeframe,
    )
    directional_signals = [
        item for item in signals
        if isinstance(item, dict)
        and item.get("technical_direction", item.get("direction")) in {"BULLISH", "BEARISH"}
    ]
    positive = [
        f"{item.get('strategy_name', 'A technical rule')} found a bullish setup: {item.get('explanation', '')}"
        for item in directional_signals
        if item.get("technical_direction", item.get("direction")) == "BULLISH" and item.get("explanation")
    ][:3]
    negative = [
        f"{item.get('strategy_name', 'A technical rule')} found a bearish setup: {item.get('explanation', '')}"
        for item in directional_signals
        if item.get("technical_direction", item.get("direction")) == "BEARISH" and item.get("explanation")
    ][:3]
    for finding in (report.get("findings") if isinstance(report.get("findings"), list) else []):
        if len(negative) >= 3:
            break
        if isinstance(finding, str) and finding not in negative:
            negative.append(finding)
    if not positive and not negative:
        negative.append("No directional technical evidence is available from the selected data window.")

    technical_available = not simulated and usable and not stale and bool(as_of) and price_ready
    next_candle_outlook = _build_next_candle_outlook(
        timeframe=timeframe,
        available=technical_available,
        direction=technical_scenario.direction,
        signals=directional_signals,
        as_of=as_of,
        price=price,
        atr14=technical_scenario.atr14,
    )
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

    data_state = "available" if not simulated and usable and not stale and price_ready else "partial" if price_ready else "unavailable"
    verdict: Verdict = "INSUFFICIENT DATA"
    status: Literal["blocked", "research_only", "eligible"] = "blocked"
    explanation = (
        "ASTRA cannot issue a signal because the selected market data is missing, simulated, stale, or failed quality checks."
    )
    action = "Wait for fresh, verified market candles. ASTRA will not infer a direction from stale, simulated, or invalid data."

    if technical_available:
        status = "research_only"
        if technical_scenario.direction == "BULLISH":
            verdict = "BUY"
            bullish_count = sum(
                item.get("technical_direction", item.get("direction")) == "BULLISH"
                for item in directional_signals
            )
            bearish_count = sum(
                item.get("technical_direction", item.get("direction")) == "BEARISH"
                for item in directional_signals
            )
            disagreement = f" {bearish_count} bearish rule(s) disagree." if bearish_count else ""
            explanation = (
                f"Provisional technical BUY: {bullish_count} rule(s) currently point up.{disagreement} "
                "This is based on market rules only; the combined company, market, and risk review is incomplete or unvalidated."
            )
            action = (
                "Review the ATR scenario reference, target, and invalidation levels below. Check the open company and risk evidence before acting. "
                "This is research only; no order is placed."
            )
        elif technical_scenario.direction == "BEARISH":
            verdict = "SELL / EXIT"
            bearish_count = sum(
                item.get("technical_direction", item.get("direction")) == "BEARISH"
                for item in directional_signals
            )
            bullish_count = sum(
                item.get("technical_direction", item.get("direction")) == "BULLISH"
                for item in directional_signals
            )
            disagreement = f" {bullish_count} bullish rule(s) disagree." if bullish_count else ""
            explanation = (
                f"Provisional technical SELL / EXIT: {bearish_count} rule(s) currently point down.{disagreement} "
                "This uses market rules only; company, wider-market, and personalized risk checks are not combined into this call."
            )
            action = (
                "If you already hold this stock, review the ATR invalidation and target references below. SELL / EXIT is not a short-sale signal. "
                "This is research only; no order is placed."
            )
        elif technical_scenario.direction == "MIXED":
            verdict = "WAIT"
            explanation = (
                "Fresh market data is available, but ASTRA's technical rules are split between up and down. "
                "It is waiting for a clearer direction; incomplete company and risk checks remain visible below."
            )
            action = "Wait for the technical rules to align on a later completed candle. No directional call or order is issued."
        else:
            verdict = "WAIT"
            explanation = (
                "Fresh market data is available, but none of ASTRA's technical rules currently trigger a directional setup. "
                "Company and other research checks remain visible below."
            )
            action = "Wait for a technical setup to trigger on a completed candle. No directional call or order is issued."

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
        suggested_action=action,
        positive_factors=positive,
        negative_factors=negative,
        missing_evidence=missing,
        technical_scenario=technical_scenario,
        next_candle_outlook=next_candle_outlook,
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


def _build_next_candle_outlook(
    *,
    timeframe: Timeframe,
    available: bool,
    direction: Literal["BULLISH", "BEARISH", "MIXED", "NONE"],
    signals: list[Any],
    as_of: str | None,
    price: Any,
    atr14: Any,
) -> NextCandleOutlook:
    """Summarize active rule votes for one future bar; never imply calibrated odds."""
    horizon: Literal["next 15-minute candle", "next daily candle"] = (
        "next 15-minute candle" if timeframe == "intraday" else "next daily candle"
    )
    close = _finite_positive(price)
    atr_value = _finite_positive(atr14)
    bullish_rules = sum(
        item.get("technical_direction", item.get("direction")) == "BULLISH"
        for item in signals if isinstance(item, dict)
    ) if available else 0
    bearish_rules = sum(
        item.get("technical_direction", item.get("direction")) == "BEARISH"
        for item in signals if isinstance(item, dict)
    ) if available else 0
    evidence = [
        f"{item.get('strategy_name', 'Technical rule')}: {item.get('explanation', '')}"
        for item in signals
        if available
        and isinstance(item, dict)
        and item.get("technical_direction", item.get("direction")) in {"BULLISH", "BEARISH"}
        and item.get("explanation")
    ][:6]
    if not available or close is None or not as_of:
        return NextCandleOutlook(
            state="unavailable", horizon=horizon, bias="UNAVAILABLE",
            bullish_rules=0, bearish_rules=0, evidence_count=0,
            as_of=as_of, last_close=None, range_reference_low=None,
            range_reference_high=None,
            range_method="Unavailable until fresh, validated, non-simulated candles are available.",
            evidence=[],
            explanation="ASTRA cannot form a next-candle outlook from the current market data.",
            limitation="This is an experimental rule-based research view, not a calibrated prediction or trading instruction.",
        )

    bias: Literal["UP BIAS", "DOWN BIAS", "NEUTRAL", "UNAVAILABLE"] = (
        "UP BIAS" if direction == "BULLISH"
        else "DOWN BIAS" if direction == "BEARISH"
        else "NEUTRAL"
    )
    if bias == "UP BIAS":
        explanation = (
            f"Up-bias for the {horizon}: {bullish_rules} active completed-candle rule(s) point up "
            f"and {bearish_rules} point down."
        )
    elif bias == "DOWN BIAS":
        explanation = (
            f"Down-bias for the {horizon}: {bearish_rules} active completed-candle rule(s) point down "
            f"and {bullish_rules} point up."
        )
    elif bullish_rules or bearish_rules:
        explanation = (
            f"Neutral for the {horizon}: completed-candle rules are split "
            f"({bullish_rules} up, {bearish_rules} down)."
        )
    else:
        explanation = f"Neutral for the {horizon}: no directional rule triggered on the latest completed candle."

    range_low = max(0.0, close - 0.5 * atr_value) if atr_value is not None else None
    range_high = close + 0.5 * atr_value if atr_value is not None else None
    range_method = (
        "Reference band: last close ± 0.5 × ATR 14 (one ATR wide); this is not a predicted high/low."
        if atr_value is not None
        else "ATR 14 is unavailable, so no price-range reference is shown."
    )
    return NextCandleOutlook(
        state="available", horizon=horizon, bias=bias,
        bullish_rules=bullish_rules, bearish_rules=bearish_rules,
        evidence_count=bullish_rules + bearish_rules, as_of=as_of,
        last_close=close, range_reference_low=range_low,
        range_reference_high=range_high, range_method=range_method,
        evidence=evidence, explanation=explanation,
        limitation=(
            "Experimental rule-based outlook using completed candles; ASTRA has not walk-forward validated its accuracy. "
            "No probability is supplied, and the ATR band is a volatility reference rather than a forecast guarantee."
        ),
    )


def _build_technical_scenario(
    *,
    row: dict[str, Any],
    signals: list[Any],
    usable: bool,
    stale: bool,
    simulated: bool,
    timeframe: Timeframe,
) -> TechnicalScenario:
    """Describe ATR price paths and breakout triggers without issuing a trade verdict."""
    probability_note = "No calibrated, walk-forward-tested breakout probability is available; ASTRA will not guess a percentage."
    direction_items = [
        item for item in signals
        if isinstance(item, dict)
        and item.get("technical_direction", item.get("direction")) in {"BULLISH", "BEARISH"}
    ]
    bullish_count = sum(1 for item in direction_items if item.get("technical_direction", item.get("direction")) == "BULLISH")
    bearish_count = sum(1 for item in direction_items if item.get("technical_direction", item.get("direction")) == "BEARISH")
    direction: Literal["BULLISH", "BEARISH", "MIXED", "NONE"] = (
        "BULLISH" if bullish_count > bearish_count else "BEARISH" if bearish_count > bullish_count
        else "MIXED" if bullish_count else "NONE"
    )
    indicator_values: dict[str, Any] = {}
    for item in signals:
        if isinstance(item, dict) and isinstance(item.get("indicator_values"), dict):
            indicator_values = item["indicator_values"]
            break
    price = _finite_positive(row.get("price"))
    atr_value = _finite_positive(indicator_values.get("atr14"))
    resistance = _finite_positive(indicator_values.get("resistance"))
    support = _finite_positive(indicator_values.get("support"))
    relative_volume = _finite_positive(indicator_values.get("relative_volume"))
    data_ready = usable and not stale and not simulated and price is not None

    def breakout(level: float | None, side: Literal["up", "down"]) -> BreakoutScenario:
        if not data_ready or level is None or atr_value is None:
            return BreakoutScenario(
                state="unavailable", level=level,
                condition="A fresh, validated price, ATR, and prior range level are required.",
                relative_volume=relative_volume,
                volume_confirmed=(relative_volume >= 1.5) if relative_volume is not None else None,
                probability_percent=None,
                probability_note=probability_note,
            )
        confirmed = price > level if side == "up" else price < level
        gap = max(0.0, level - price) if side == "up" else max(0.0, price - level)
        near = not confirmed and gap <= 0.5 * atr_value
        if confirmed:
            state = "confirmed"
            volume_label = "met" if relative_volume is not None and relative_volume >= 1.5 else "not met" if relative_volume is not None else "unavailable"
            condition = f"The latest completed candle closed beyond the prior 20-candle {'resistance' if side == 'up' else 'support'} level; 1.5x volume confirmation is {volume_label}."
        elif near:
            state = "near"
            condition = f"Watch for a completed-candle close {'above' if side == 'up' else 'below'} {level:.2f}; 1.5x relative volume is the confirmation rule."
        else:
            state = "not_triggered"
            condition = f"A close {'above' if side == 'up' else 'below'} {level:.2f} is needed; the range break has not triggered."
        return BreakoutScenario(
            state=state, level=level, condition=condition,
            relative_volume=relative_volume,
            volume_confirmed=(relative_volume >= 1.5) if relative_volume is not None else None,
            probability_percent=None,
            probability_note=probability_note,
        )

    upside = breakout(resistance, "up")
    downside = breakout(support, "down")
    if not data_ready or atr_value is None:
        return TechnicalScenario(
            state="unavailable", direction="NONE", evidence_count=0,
            atr14=atr_value, upside_breakout=upside, downside_breakout=downside,
            explanation="No price projection is available until fresh, non-simulated candles pass validation.",
            limitation="Technical scenarios are research context only and never bypass ASTRA's fundamental Buy/Sell gate.",
        )

    distance = 1.5 * atr_value
    entry = stop = target_1 = target_2 = reward_risk = None
    if direction in {"BULLISH", "BEARISH"} and direction_items and atr_value > 0:
        if direction == "BULLISH":
            proposed_stop, proposed_target_1, proposed_target_2 = price - distance, price + distance, price + 3.0 * atr_value
        else:
            proposed_stop, proposed_target_1, proposed_target_2 = price + distance, price - distance, price - 3.0 * atr_value
        if proposed_stop > 0 and proposed_target_1 > 0 and proposed_target_2 > 0:
            entry, stop, target_1, target_2 = price, proposed_stop, proposed_target_1, proposed_target_2
            reward_risk = abs(target_2 - entry) / abs(entry - stop)

    scenario_state: Literal["available", "watching"] = "available" if entry is not None else "watching"
    if direction == "MIXED":
        explanation = "Technical rules are split between up and down signals. ASTRA has no single-direction price path."
    elif direction == "NONE":
        explanation = "No directional technical rule is active. Use the prior 20-candle levels as conditional breakout triggers."
    elif scenario_state == "available":
        explanation = f"{direction.title()} technical evidence gives ATR-based scenario levels for the selected {timeframe.replace('_', ' ')} review."
    elif direction in {"BULLISH", "BEARISH"}:
        explanation = "A technical direction exists, but the ATR levels would imply a nonpositive price. ASTRA has withheld those levels."
    else:
        explanation = "Technical rules are split or no directional rule has triggered; no single-direction price path is shown."
    return TechnicalScenario(
        state=scenario_state, direction=direction, evidence_count=len(direction_items),
        entry_reference=entry, stop_reference=stop, target_1=target_1, target_2=target_2,
        risk_reward_to_target_2=reward_risk, atr14=atr_value,
        upside_breakout=upside, downside_breakout=downside,
        explanation=explanation,
        limitation=(
            "ATR targets are mechanical technical scenarios, not analyst price targets or guaranteed highs/lows. "
            "A provisional technical signal does not include all company fundamentals, broader market context, or personalized risk settings."
        ),
    )


def _finite_positive(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        return None
    return float(value)
