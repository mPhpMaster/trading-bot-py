from __future__ import annotations

from app.indicators.technical import atr, ema
from app.models import Candle, Signal, SignalAction
from app.strategies.base import BaseStrategy


class EMACrossoverStrategy(BaseStrategy):
    strategy_id = "ema_crossover"
    name = "EMA Crossover + ATR Risk"
    description = (
        "Buys when Fast EMA crosses above Slow EMA; exits or shorts (if supported) "
        "on bearish crossover with ATR-based Stop Loss and Take Profit."
    )
    default_params = {
        "fast_period": 9,
        "slow_period": 21,
        "atr_period": 14,
        "sl_atr_mult": 1.8,
        "tp_atr_mult": 3.0,
    }

    def generate_signal(
        self,
        symbol: str,
        candles: list[Candle],
        allow_short: bool = False,
    ) -> Signal:
        fast_p = int(self.params["fast_period"])
        slow_p = int(self.params["slow_period"])
        atr_p = int(self.params["atr_period"])
        sl_mult = float(self.params["sl_atr_mult"])
        tp_mult = float(self.params["tp_atr_mult"])

        if len(candles) < max(slow_p, atr_p) + 2:
            price = candles[-1].close if candles else 0.0
            return Signal(action=SignalAction.HOLD, symbol=symbol, price=price, reason="Not enough candles")

        closes = [c.close for c in candles]
        fast = ema(closes, fast_p)
        slow = ema(closes, slow_p)
        atr_vals = atr(candles, atr_p)

        prev_f, curr_f = fast[-2], fast[-1]
        prev_s, curr_s = slow[-2], slow[-1]
        curr_atr = atr_vals[-1] or (closes[-1] * 0.01)
        price = closes[-1]

        if prev_f is None or curr_f is None or prev_s is None or curr_s is None:
            return Signal(action=SignalAction.HOLD, symbol=symbol, price=price, reason="Warming up EMAs")

        # Bullish crossover
        if prev_f <= prev_s and curr_f > curr_s:
            return Signal(
                action=SignalAction.BUY,
                symbol=symbol,
                price=price,
                confidence=0.82,
                reason=f"EMA({fast_p}) crossed above EMA({slow_p})",
                stop_loss=round(price - curr_atr * sl_mult, 5),
                take_profit=round(price + curr_atr * tp_mult, 5),
                metadata={"fast_ema": round(curr_f, 4), "slow_ema": round(curr_s, 4), "atr": round(curr_atr, 4)},
            )

        # Bearish crossover
        if prev_f >= prev_s and curr_f < curr_s:
            action = SignalAction.SELL if allow_short else SignalAction.CLOSE
            return Signal(
                action=action,
                symbol=symbol,
                price=price,
                confidence=0.80,
                reason=f"EMA({fast_p}) crossed below EMA({slow_p})",
                stop_loss=round(price + curr_atr * sl_mult, 5) if allow_short else None,
                take_profit=round(price - curr_atr * tp_mult, 5) if allow_short else None,
                metadata={"fast_ema": round(curr_f, 4), "slow_ema": round(curr_s, 4), "atr": round(curr_atr, 4)},
            )

        return Signal(
            action=SignalAction.HOLD,
            symbol=symbol,
            price=price,
            reason="No crossover on latest candle",
            metadata={"fast_ema": round(curr_f, 4), "slow_ema": round(curr_s, 4)},
        )
