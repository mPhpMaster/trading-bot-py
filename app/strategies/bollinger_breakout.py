from __future__ import annotations

from app.indicators.technical import atr, bollinger_bands
from app.models import Candle, Signal, SignalAction
from app.strategies.base import BaseStrategy


class BollingerBreakoutStrategy(BaseStrategy):
    strategy_id = "bollinger_breakout"
    name = "Bollinger Volatility Breakout"
    description = (
        "Enters on confirmed candle closes outside Bollinger Bands to capture "
        "momentum breakouts with ATR-sized Stop Loss and Take Profit."
    )
    default_params = {
        "bb_period": 20,
        "std_mult": 2.0,
        "atr_period": 14,
        "sl_atr_mult": 1.5,
        "tp_atr_mult": 2.8,
    }

    def generate_signal(
        self,
        symbol: str,
        candles: list[Candle],
        allow_short: bool = False,
    ) -> Signal:
        bb_p = int(self.params["bb_period"])
        std_m = float(self.params["std_mult"])
        atr_p = int(self.params["atr_period"])
        sl_mult = float(self.params["sl_atr_mult"])
        tp_mult = float(self.params["tp_atr_mult"])

        if len(candles) < max(bb_p, atr_p) + 2:
            price = candles[-1].close if candles else 0.0
            return Signal(action=SignalAction.HOLD, symbol=symbol, price=price, reason="Warming up Bollinger Bands")

        closes = [c.close for c in candles]
        upper, mid, lower = bollinger_bands(closes, bb_p, std_m)
        atr_vals = atr(candles, atr_p)

        prev_c, curr_c = closes[-2], closes[-1]
        prev_u, curr_u = upper[-2], upper[-1]
        prev_l, curr_l = lower[-2], lower[-1]
        curr_atr = atr_vals[-1] or (curr_c * 0.01)

        if prev_u is None or curr_u is None or prev_l is None or curr_l is None or mid[-1] is None:
            return Signal(action=SignalAction.HOLD, symbol=symbol, price=curr_c, reason="Bands initializing")

        # Bullish breakout above upper band
        if prev_c <= prev_u and curr_c > curr_u:
            return Signal(
                action=SignalAction.BUY,
                symbol=symbol,
                price=curr_c,
                confidence=0.80,
                reason=f"Breakout above Upper BB({bb_p}, {std_m})",
                stop_loss=round(curr_c - curr_atr * sl_mult, 5),
                take_profit=round(curr_c + curr_atr * tp_mult, 5),
                metadata={"upper_bb": round(curr_u, 4), "mid_bb": round(mid[-1], 4)},
            )

        # Bearish breakdown below lower band
        if prev_c >= prev_l and curr_c < curr_l:
            action = SignalAction.SELL if allow_short else SignalAction.CLOSE
            return Signal(
                action=action,
                symbol=symbol,
                price=curr_c,
                confidence=0.79,
                reason=f"Breakdown below Lower BB({bb_p}, {std_m})",
                stop_loss=round(curr_c + curr_atr * sl_mult, 5) if allow_short else None,
                take_profit=round(curr_c - curr_atr * tp_mult, 5) if allow_short else None,
                metadata={"lower_bb": round(curr_l, 4), "mid_bb": round(mid[-1], 4)},
            )

        return Signal(
            action=SignalAction.HOLD,
            symbol=symbol,
            price=curr_c,
            reason="Price inside Bollinger channel",
            metadata={"upper_bb": round(curr_u, 4), "lower_bb": round(curr_l, 4)},
        )
