"""Pure, causal OHLCV indicators with explicit warm-up values."""

from __future__ import annotations

from datetime import date, datetime, tzinfo
from math import sqrt
from typing import Sequence

from app.market.models import Candle
from app.market.provider import MARKET_TIMEZONE


Number = float | None


def _period(period: int) -> None:
    if period < 1:
        raise ValueError("period must be at least 1")


def sma(values: Sequence[Number], period: int) -> list[Number]:
    _period(period)
    output: list[Number] = [None] * len(values)
    for index in range(period - 1, len(values)):
        window = values[index - period + 1 : index + 1]
        if all(value is not None for value in window):
            output[index] = sum(value for value in window if value is not None) / period
    return output


def ema(values: Sequence[Number], period: int) -> list[Number]:
    """EMA seeded by an SMA; the first value appears after `period` observations."""
    _period(period)
    output: list[Number] = [None] * len(values)
    seed: list[float] = []
    previous: float | None = None
    alpha = 2.0 / (period + 1.0)

    for index, value in enumerate(values):
        if value is None:
            seed.clear()
            previous = None
            continue
        if previous is None:
            seed.append(value)
            if len(seed) == period:
                previous = sum(seed) / period
                output[index] = previous
                seed.clear()
            continue
        previous = alpha * value + (1.0 - alpha) * previous
        output[index] = previous
    return output


def rsi(values: Sequence[float], period: int = 14) -> list[Number]:
    """Wilder RSI; first output requires `period + 1` closing prices."""
    _period(period)
    output: list[Number] = [None] * len(values)
    if len(values) <= period:
        return output

    changes = [values[index] - values[index - 1] for index in range(1, len(values))]
    gains = [max(change, 0.0) for change in changes]
    losses = [max(-change, 0.0) for change in changes]
    average_gain = sum(gains[:period]) / period
    average_loss = sum(losses[:period]) / period

    def value_for(gain: float, loss: float) -> float:
        if gain == 0 and loss == 0:
            return 50.0
        if loss == 0:
            return 100.0
        if gain == 0:
            return 0.0
        relative_strength = gain / loss
        return 100.0 - 100.0 / (1.0 + relative_strength)

    output[period] = value_for(average_gain, average_loss)
    for index in range(period + 1, len(values)):
        change_index = index - 1
        average_gain = ((period - 1) * average_gain + gains[change_index]) / period
        average_loss = ((period - 1) * average_loss + losses[change_index]) / period
        output[index] = value_for(average_gain, average_loss)
    return output


def macd(
    values: Sequence[float], fast_period: int = 12, slow_period: int = 26, signal_period: int = 9
) -> dict[str, list[Number]]:
    if fast_period >= slow_period:
        raise ValueError("fast_period must be less than slow_period")
    fast = ema(values, fast_period)
    slow = ema(values, slow_period)
    line: list[Number] = [
        fast[index] - slow[index] if fast[index] is not None and slow[index] is not None else None
        for index in range(len(values))
    ]
    signal = ema(line, signal_period)
    histogram = [
        line[index] - signal[index]
        if line[index] is not None and signal[index] is not None
        else None
        for index in range(len(values))
    ]
    return {"line": line, "signal": signal, "histogram": histogram}


def vwap(candles: Sequence[Candle], interval: str = "5m", timezone: tzinfo = MARKET_TIMEZONE) -> list[Number]:
    """Session VWAP for intraday bars; daily bars return unavailable values."""
    output: list[Number] = [None] * len(candles)
    if interval == "1d":
        return output

    current_session: date | None = None
    cumulative_value = 0.0
    cumulative_volume = 0.0
    for index, candle in enumerate(candles):
        session = candle.timestamp.astimezone(timezone).date()
        if session != current_session:
            current_session = session
            cumulative_value = 0.0
            cumulative_volume = 0.0
        typical = (candle.high + candle.low + candle.close) / 3.0
        cumulative_value += typical * candle.volume
        cumulative_volume += candle.volume
        if cumulative_volume > 0:
            output[index] = cumulative_value / cumulative_volume
    return output


def atr(candles: Sequence[Candle], period: int = 14) -> list[Number]:
    """Wilder ATR seeded with the first `period` true ranges."""
    _period(period)
    output: list[Number] = [None] * len(candles)
    if len(candles) < period:
        return output

    true_ranges: list[float] = []
    for index, candle in enumerate(candles):
        if index == 0:
            true_ranges.append(candle.high - candle.low)
        else:
            previous_close = candles[index - 1].close
            true_ranges.append(max(
                candle.high - candle.low,
                abs(candle.high - previous_close),
                abs(candle.low - previous_close),
            ))

    current = sum(true_ranges[:period]) / period
    output[period - 1] = current
    for index in range(period, len(candles)):
        current = ((period - 1) * current + true_ranges[index]) / period
        output[index] = current
    return output


def bollinger_bands(
    values: Sequence[Number], period: int = 20, deviations: float = 2.0
) -> dict[str, list[Number]]:
    _period(period)
    middle: list[Number] = [None] * len(values)
    upper: list[Number] = [None] * len(values)
    lower: list[Number] = [None] * len(values)
    for index in range(period - 1, len(values)):
        window = values[index - period + 1 : index + 1]
        if any(value is None for value in window):
            continue
        present = [value for value in window if value is not None]
        average = sum(present) / period
        standard_deviation = sqrt(sum((value - average) ** 2 for value in present) / period)
        middle[index] = average
        upper[index] = average + deviations * standard_deviation
        lower[index] = average - deviations * standard_deviation
    return {"middle": middle, "upper": upper, "lower": lower}


def support_resistance(candles: Sequence[Candle], lookback: int = 20) -> dict[str, list[Number]]:
    """Prior-window extremes. The current candle is excluded to avoid look-ahead."""
    _period(lookback)
    support: list[Number] = [None] * len(candles)
    resistance: list[Number] = [None] * len(candles)
    for index in range(lookback, len(candles)):
        prior = candles[index - lookback : index]
        support[index] = min(candle.low for candle in prior)
        resistance[index] = max(candle.high for candle in prior)
    return {"support": support, "resistance": resistance}


def calculate_indicators(candles: Sequence[Candle], interval: str = "1d") -> dict[str, object]:
    closes = [candle.close for candle in candles]
    volumes = [candle.volume for candle in candles]
    bands = bollinger_bands(closes, period=20, deviations=2.0)
    levels = support_resistance(candles, lookback=20)
    return {
        "ema9": ema(closes, 9),
        "ema21": ema(closes, 21),
        "ema50": ema(closes, 50),
        "ema200": ema(closes, 200),
        "rsi14": rsi(closes, 14),
        "macd": macd(closes),
        "vwap": vwap(candles, interval=interval),
        "atr14": atr(candles, 14),
        "bollinger": bands,
        "volume_sma20": sma(volumes, 20),
        "relative_volume": _relative_volume(volumes, 20),
        **levels,
    }


def _relative_volume(volumes: Sequence[float], period: int) -> list[Number]:
    averages = sma(volumes, period)
    return [
        volume / average if average is not None and average > 0 else None
        for volume, average in zip(volumes, averages, strict=True)
    ]

