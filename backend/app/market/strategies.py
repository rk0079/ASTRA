"""Six deterministic V1 research strategies using only completed candles."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.market.models import Candle, CandleBatch, Instrument, QualityReport


STRATEGY_CATALOG = (
    {"key": "ema_crossover", "name": "EMA crossover", "intervals": ["1d", "1h", "15m", "5m"]},
    {"key": "rsi_momentum", "name": "RSI momentum", "intervals": ["1d", "1h", "15m", "5m"]},
    {"key": "macd_confirmation", "name": "MACD confirmation", "intervals": ["1d", "1h", "15m", "5m"]},
    {"key": "vwap_intraday", "name": "VWAP intraday", "intervals": ["1h", "15m", "5m"]},
    {"key": "volume_breakout", "name": "Volume breakout", "intervals": ["1d", "1h", "15m", "5m"]},
    {"key": "support_resistance_breakout", "name": "Support/resistance breakout", "intervals": ["1d", "1h", "15m", "5m"]},
)


def generate_signals(
    instrument: Instrument,
    batch: CandleBatch,
    candles: list[Candle],
    indicators: dict[str, Any],
    quality: QualityReport,
) -> list[dict[str, Any]]:
    """Return evidence scores (not probabilities) for each configured strategy."""
    results: list[dict[str, Any]] = []
    latest = candles[-1] if candles else None
    latest_timestamp = latest.timestamp if latest else None
    enough_data = bool(latest and latest.complete and all(candle.complete for candle in candles) and quality.usable)

    ema9 = indicators["ema9"]
    ema21 = indicators["ema21"]
    rsi14 = indicators["rsi14"]
    macd_values = indicators["macd"]
    vwap_values = indicators["vwap"]
    relative_volume = indicators["relative_volume"]
    support = indicators["support"]
    resistance = indicators["resistance"]

    def add(key: str, direction: str, score: int, explanation: str) -> None:
        results.append(_build_signal(
            key=key,
            instrument=instrument,
            batch=batch,
            candle=latest,
            direction=direction,
            score=score,
            explanation=explanation,
            indicators=indicators,
            enough_data=enough_data,
            latest_timestamp=latest_timestamp,
        ))

    if not enough_data:
        for strategy in STRATEGY_CATALOG:
            add(strategy["key"], "NO_TRADE", 0, "Candle quality failed or validated data is unavailable.")
        return results

    if _crossed_up(ema9, ema21):
        add("ema_crossover", "BULLISH", 72, "EMA 9 crossed above EMA 21 on the latest completed candle.")
    elif _crossed_down(ema9, ema21):
        add("ema_crossover", "BEARISH", 72, "EMA 9 crossed below EMA 21 on the latest completed candle.")
    else:
        add("ema_crossover", "HOLD", 0, "No new EMA 9/21 crossover on the latest completed candle.")

    current_rsi = _last(rsi14)
    current_ema21 = _last(ema21)
    if current_rsi is None or current_ema21 is None:
        add("rsi_momentum", "NO_TRADE", 0, "RSI 14 or EMA 21 is still in its warm-up period.")
    elif current_rsi >= 55 and latest.close > current_ema21:
        add("rsi_momentum", "BULLISH", 68, f"RSI 14 is {current_rsi:.1f} and close is above EMA 21.")
    elif current_rsi <= 45 and latest.close < current_ema21:
        add("rsi_momentum", "BEARISH", 68, f"RSI 14 is {current_rsi:.1f} and close is below EMA 21.")
    else:
        add("rsi_momentum", "HOLD", 0, "RSI and EMA conditions do not agree on momentum direction.")

    macd_line = _last(macd_values["line"])
    macd_signal = _last(macd_values["signal"])
    if macd_line is None or macd_signal is None or current_ema21 is None:
        add("macd_confirmation", "NO_TRADE", 0, "MACD or EMA 21 is still in its warm-up period.")
    elif macd_line > macd_signal and latest.close > current_ema21:
        add("macd_confirmation", "BULLISH", 70, "MACD is above its signal line and close is above EMA 21.")
    elif macd_line < macd_signal and latest.close < current_ema21:
        add("macd_confirmation", "BEARISH", 70, "MACD is below its signal line and close is below EMA 21.")
    else:
        add("macd_confirmation", "HOLD", 0, "MACD and EMA 21 do not confirm the same direction.")

    current_vwap = _last(vwap_values)
    if batch.interval == "1d":
        add("vwap_intraday", "NO_TRADE", 0, "VWAP strategy requires intraday candles.")
    elif current_vwap is None:
        add("vwap_intraday", "NO_TRADE", 0, "VWAP is unavailable for the current session.")
    elif latest.close > current_vwap:
        add("vwap_intraday", "BULLISH", 65, "Completed candle closed above session VWAP.")
    elif latest.close < current_vwap:
        add("vwap_intraday", "BEARISH", 65, "Completed candle closed below session VWAP.")
    else:
        add("vwap_intraday", "HOLD", 0, "Completed candle closed at session VWAP.")

    current_rvol = _last(relative_volume)
    prior_resistance = resistance[-1] if resistance else None
    prior_support = support[-1] if support else None
    if current_rvol is None or prior_resistance is None or prior_support is None:
        add("volume_breakout", "NO_TRADE", 0, "Relative volume or the prior range is still in its warm-up period.")
    elif current_rvol >= 1.5 and latest.close > prior_resistance:
        add("volume_breakout", "BULLISH", 78, f"Close broke prior resistance with relative volume {current_rvol:.2f}.")
    elif current_rvol >= 1.5 and latest.close < prior_support:
        add("volume_breakout", "BEARISH", 78, f"Close broke prior support with relative volume {current_rvol:.2f}.")
    else:
        add("volume_breakout", "HOLD", 0, "No range break with relative volume of at least 1.5.")

    if prior_resistance is None or prior_support is None:
        add("support_resistance_breakout", "NO_TRADE", 0, "Prior support/resistance is still in its warm-up period.")
    elif latest.close > prior_resistance:
        add("support_resistance_breakout", "BULLISH", 74, "Close moved above the prior 20-candle resistance level.")
    elif latest.close < prior_support:
        add("support_resistance_breakout", "BEARISH", 74, "Close moved below the prior 20-candle support level.")
    else:
        add("support_resistance_breakout", "HOLD", 0, "Close remains inside the prior 20-candle range.")

    return results


def _build_signal(
    *, key: str, instrument: Instrument, batch: CandleBatch, candle: Candle | None,
    direction: str, score: int, explanation: str, indicators: dict[str, Any],
    enough_data: bool, latest_timestamp: datetime | None,
) -> dict[str, Any]:
    strategy = next(item for item in STRATEGY_CATALOG if item["key"] == key)
    atr_series = indicators.get("atr14", [])
    atr_value = _last(atr_series)
    tradable = direction in {"BULLISH", "BEARISH"} and candle is not None and atr_value is not None and enough_data
    entry = candle.close if tradable and candle else None
    stop = target = reward_risk = None

    if tradable and entry is not None and atr_value is not None and atr_value > 0:
        distance = 1.5 * atr_value
        if direction == "BULLISH":
            stop = entry - distance
            target = entry + 3.0 * atr_value
        else:
            stop = entry + distance
            target = entry - 3.0 * atr_value
        reward_risk = abs(target - entry) / abs(entry - stop)
    elif direction in {"BULLISH", "BEARISH"}:
        direction = "NO_TRADE"
        score = 0
        explanation = "ATR 14 is unavailable; no entry, stop, or target reference is produced."

    indicator_values = {
        "ema9": _last(indicators.get("ema9", [])),
        "ema21": _last(indicators.get("ema21", [])),
        "ema50": _last(indicators.get("ema50", [])),
        "ema200": _last(indicators.get("ema200", [])),
        "rsi14": _last(indicators.get("rsi14", [])),
        "macd": _last(indicators.get("macd", {}).get("line", [])),
        "macd_signal": _last(indicators.get("macd", {}).get("signal", [])),
        "vwap": _last(indicators.get("vwap", [])),
        "atr14": atr_value,
        "relative_volume": _last(indicators.get("relative_volume", [])),
        "support": _last(indicators.get("support", [])),
        "resistance": _last(indicators.get("resistance", [])),
    }
    return {
        "id": f"{instrument.symbol}:{key}:{latest_timestamp.isoformat() if latest_timestamp else 'none'}:{direction}",
        "instrument": instrument.symbol,
        "exchange": instrument.exchange,
        "strategy_key": key,
        "strategy_name": strategy["name"],
        "direction": direction,
        "entry_reference": entry,
        "stop_reference": stop,
        "target_reference": target,
        "risk_reward_ratio": reward_risk,
        "indicator_values": indicator_values,
        "signal_timestamp": latest_timestamp.isoformat() if latest_timestamp else None,
        "data_timestamp": latest_timestamp.isoformat() if latest_timestamp else None,
        "retrieved_at": batch.retrieved_at.isoformat(),
        "evidence_score": score,
        "score_label": "rule evidence score; not probability of profit",
        "explanation": explanation,
        "simulated": batch.simulated,
        "source": batch.provider,
    }


def _last(values: list[float | None]) -> float | None:
    return values[-1] if values else None


def _crossed_up(left: list[float | None], right: list[float | None]) -> bool:
    return len(left) >= 2 and len(right) >= 2 and all(
        value is not None for value in (left[-2], left[-1], right[-2], right[-1])
    ) and left[-2] <= right[-2] and left[-1] > right[-1]


def _crossed_down(left: list[float | None], right: list[float | None]) -> bool:
    return len(left) >= 2 and len(right) >= 2 and all(
        value is not None for value in (left[-2], left[-1], right[-2], right[-1])
    ) and left[-2] >= right[-2] and left[-1] < right[-1]

