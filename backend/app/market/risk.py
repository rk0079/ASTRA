"""Deterministic risk controls. Live order execution is intentionally absent."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timezone
from math import floor, isfinite
from app.market.provider import MARKET_TIMEZONE


@dataclass(frozen=True)
class RiskSettings:
    risk_per_trade_fraction: float = 0.005
    max_open_positions: int = 5
    max_daily_loss_fraction: float = 0.02
    max_portfolio_exposure_fraction: float = 0.80
    minimum_risk_reward: float = 1.5
    max_data_age_seconds: int = 900


def market_session_status(
    now: datetime | None = None,
    *,
    holiday_dates: frozenset[str] = frozenset(),
    calendar_verified: bool = False,
) -> dict:
    """Fail closed when the exchange holiday calendar has not been verified."""
    local_now = (now or datetime.now(timezone.utc)).astimezone(MARKET_TIMEZONE)
    if local_now.weekday() >= 5:
        return {"state": "closed", "reason": "weekend"}
    if local_now.date().isoformat() in holiday_dates:
        return {"state": "closed", "reason": "configured_exchange_holiday"}
    if not calendar_verified:
        return {"state": "unknown", "reason": "exchange_holiday_calendar_unverified"}
    if time(9, 15) <= local_now.time().replace(tzinfo=None) < time(15, 30):
        return {"state": "open", "reason": None}
    return {"state": "closed", "reason": "outside_configured_session_hours"}


def evaluate_trade(
    signal: dict,
    *,
    capital: float,
    current_exposure: float = 0.0,
    open_positions: int = 0,
    daily_loss: float = 0.0,
    session_state: str = "unknown",
    session_reason: str = "exchange_holiday_calendar_unverified",
    quality: dict | None = None,
    seen_signal_ids: frozenset[str] = frozenset(),
    execution_mode: str = "paper",
    now: datetime | None = None,
    settings: RiskSettings = RiskSettings(),
) -> dict:
    """Return position sizing and vetoes. A passing result is paper-only."""
    vetoes: list[str] = []
    direction = signal.get("direction")
    entry = _positive(signal.get("entry_reference"))
    stop = _positive(signal.get("stop_reference"))
    target = _positive(signal.get("target_reference"))
    ratio = _positive(signal.get("risk_reward_ratio"))
    signal_id = str(signal.get("id") or "")
    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=timezone.utc)
    else:
        current_time = current_time.astimezone(timezone.utc)

    capital_value = _finite_number(capital)
    exposure_value = _finite_number(current_exposure)
    positions_value = _finite_number(open_positions)
    daily_loss_value = _finite_number(daily_loss)
    settings_valid = (
        isfinite(settings.risk_per_trade_fraction)
        and 0 < settings.risk_per_trade_fraction <= 1
        and settings.max_open_positions > 0
        and isfinite(settings.max_daily_loss_fraction)
        and 0 < settings.max_daily_loss_fraction <= 1
        and isfinite(settings.max_portfolio_exposure_fraction)
        and 0 < settings.max_portfolio_exposure_fraction <= 1
        and isfinite(settings.minimum_risk_reward)
        and settings.minimum_risk_reward > 0
        and settings.max_data_age_seconds > 0
    )
    if not settings_valid:
        vetoes.append("risk_configuration_invalid")
    if capital_value is None or capital_value < 0 or exposure_value is None or exposure_value < 0:
        vetoes.append("account_values_invalid")
    if positions_value is None or positions_value < 0 or daily_loss_value is None or daily_loss_value < 0:
        vetoes.append("account_values_invalid")

    if direction not in {"BULLISH", "BEARISH"}:
        vetoes.append("signal_is_not_actionable")
    if entry is None or stop is None or target is None:
        vetoes.append("entry_stop_or_target_missing")
    elif direction == "BULLISH" and not (stop < entry < target):
        vetoes.append("invalid_bullish_price_plan")
    elif direction == "BEARISH" and not (target < entry < stop):
        vetoes.append("invalid_bearish_price_plan")
    if ratio is None or ratio < settings.minimum_risk_reward:
        vetoes.append("risk_reward_below_minimum")
    if execution_mode != "paper":
        vetoes.append("live_execution_disabled")
    if session_state != "open":
        vetoes.append(session_reason or "market_session_not_validated")
    if signal_id and signal_id in seen_signal_ids:
        vetoes.append("duplicate_signal")

    quality = quality or {}
    if not quality.get("usable", False):
        vetoes.extend(quality.get("reasons") or ["market_data_quality_not_usable"])
    data_timestamp = _parse_time(signal.get("data_timestamp"))
    age_seconds = (current_time - data_timestamp).total_seconds() if data_timestamp else None
    if age_seconds is None or age_seconds < -60 or age_seconds > settings.max_data_age_seconds:
        vetoes.append("stale_or_invalid_data_timestamp")
    if signal.get("simulated") and execution_mode != "paper":
        vetoes.append("simulated_data_cannot_support_live_execution")
    if capital_value is None or capital_value <= 0:
        vetoes.append("capital_must_be_positive")
    if positions_value is not None and positions_value >= settings.max_open_positions:
        vetoes.append("maximum_open_positions_reached")
    if (
        capital_value is not None
        and daily_loss_value is not None
        and daily_loss_value >= capital_value * settings.max_daily_loss_fraction
    ):
        vetoes.append("maximum_daily_loss_reached")

    safe_capital = capital_value if capital_value is not None and capital_value >= 0 else 0.0
    safe_exposure = exposure_value if exposure_value is not None and exposure_value >= 0 else 0.0
    available_risk = max(0.0, safe_capital * settings.risk_per_trade_fraction) if settings_valid else 0.0
    available_exposure = max(
        0.0,
        safe_capital * settings.max_portfolio_exposure_fraction - safe_exposure,
    ) if settings_valid else 0.0
    risk_per_unit = abs(entry - stop) if entry is not None and stop is not None else 0.0
    size_by_risk = floor(available_risk / risk_per_unit) if risk_per_unit > 0 else 0
    size_by_exposure = floor(available_exposure / entry) if entry is not None and entry > 0 else 0
    quantity = max(0, min(size_by_risk, size_by_exposure))
    if quantity == 0:
        vetoes.append("position_size_is_zero")

    # A risk check never grants permission for live execution.
    eligible = not vetoes and execution_mode == "paper"
    return {
        "eligible": eligible,
        "execution_mode": "paper" if execution_mode == "paper" else "disabled",
        "live_execution": "disabled",
        "quantity": quantity,
        "risk_amount": quantity * risk_per_unit,
        "estimated_exposure": quantity * entry if entry is not None else 0.0,
        "risk_per_trade_limit": available_risk,
        "remaining_exposure_limit": available_exposure,
        "data_age_seconds": age_seconds,
        "vetoes": list(dict.fromkeys(vetoes)),
        "settings": {
            "risk_per_trade_fraction": settings.risk_per_trade_fraction,
            "max_open_positions": settings.max_open_positions,
            "max_daily_loss_fraction": settings.max_daily_loss_fraction,
            "max_portfolio_exposure_fraction": settings.max_portfolio_exposure_fraction,
            "minimum_risk_reward": settings.minimum_risk_reward,
            "max_data_age_seconds": settings.max_data_age_seconds,
        },
    }


def _positive(value: object) -> float | None:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return number if isfinite(number) and number > 0 else None


def _finite_number(value: object) -> float | None:
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None
    return number if isfinite(number) else None


def _parse_time(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(timezone.utc)

