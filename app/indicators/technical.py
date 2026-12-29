from __future__ import annotations

import math
from typing import Optional

from app.models import Candle


def sma(values: list[float], period: int) -> list[Optional[float]]:
    if period <= 0:
        raise ValueError("SMA period must be > 0")
    out: list[Optional[float]] = []
    window_sum = 0.0
    for i, val in enumerate(values):
        window_sum += val
        if i >= period:
            window_sum -= values[i - period]
        if i >= period - 1:
            out.append(window_sum / period)
        else:
            out.append(None)
    return out


def ema(values: list[float], period: int) -> list[Optional[float]]:
    if period <= 0:
        raise ValueError("EMA period must be > 0")
    out: list[Optional[float]] = [None] * len(values)
    if len(values) < period:
        return out
    seed = sum(values[:period]) / period
    out[period - 1] = seed
    k = 2.0 / (period + 1)
    prev = seed
    for i in range(period, len(values)):
        prev = values[i] * k + prev * (1.0 - k)
        out[i] = prev
    return out


def rsi(values: list[float], period: int = 14) -> list[Optional[float]]:
    if period <= 0:
        raise ValueError("RSI period must be > 0")
    out: list[Optional[float]] = [None] * len(values)
    if len(values) <= period:
        return out

    gains: list[float] = []
    losses: list[float] = []
    for i in range(1, period + 1):
        diff = values[i] - values[i - 1]
        gains.append(max(diff, 0.0))
        losses.append(max(-diff, 0.0))

    avg_gain = sum(gains) / period
    avg_loss = sum(losses) / period

    def _calc(g: float, l: float) -> float:
        if l == 0:
            return 100.0
        rs = g / l
        return 100.0 - (100.0 / (1.0 + rs))

    out[period] = _calc(avg_gain, avg_loss)
    for i in range(period + 1, len(values)):
        diff = values[i] - values[i - 1]
        gain = max(diff, 0.0)
        loss = max(-diff, 0.0)
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period
        out[i] = _calc(avg_gain, avg_loss)
    return out


def atr(candles: list[Candle], period: int = 14) -> list[Optional[float]]:
    if period <= 0:
        raise ValueError("ATR period must be > 0")
    out: list[Optional[float]] = [None] * len(candles)
    if len(candles) <= period:
        return out

    true_ranges: list[float] = [candles[0].high - candles[0].low]
    for i in range(1, len(candles)):
        prev_close = candles[i - 1].close
        tr = max(
            candles[i].high - candles[i].low,
            abs(candles[i].high - prev_close),
            abs(candles[i].low - prev_close),
        )
        true_ranges.append(tr)

    prev_atr = sum(true_ranges[1 : period + 1]) / period
    out[period] = prev_atr
    for i in range(period + 1, len(candles)):
        prev_atr = (prev_atr * (period - 1) + true_ranges[i]) / period
        out[i] = prev_atr
    return out


def bollinger_bands(
    values: list[float],
    period: int = 20,
    std_mult: float = 2.0,
) -> tuple[list[Optional[float]], list[Optional[float]], list[Optional[float]]]:
    mid = sma(values, period)
    upper: list[Optional[float]] = [None] * len(values)
    lower: list[Optional[float]] = [None] * len(values)
    for i in range(period - 1, len(values)):
        m = mid[i]
        if m is None:
            continue
        window = values[i - period + 1 : i + 1]
        variance = sum((x - m) ** 2 for x in window) / period
        std = math.sqrt(variance)
        upper[i] = m + std_mult * std
        lower[i] = m - std_mult * std
    return upper, mid, lower
