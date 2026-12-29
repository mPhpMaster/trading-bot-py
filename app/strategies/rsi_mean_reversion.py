from __future__ import annotations

from app.indicators.technical import atr, rsi
from app.models import Candle, Signal, SignalAction
from app.strategies.base import BaseStrategy


class RSIMeanReversionStrategy(BaseStrategy):
    strategy_id = "rsi_mean_reversion"
    name = "RSI Mean Reversion"
    description = (
        "Enters long when RSI rebounds from oversold territory and exits/shorts "
        "when RSI reverses from overbought levels."
    )
    default_params = {
        "rsi_period": 14,
        "oversold": 32.0,
        "overbought": 68.0,
        "atr_period": 14,
        "sl_atr_mult": 1.6,
        "tp_atr_mult": 2.6,
    }

    def generate_signal(
        self,
        symbol: str,
        candles: list[Candle],
        allow_short: bool = False,
    ) -> Signal:
        period = int(self.params["rsi_period"])
        oversold = float(self.params["oversold"])
        overbought = float(self.params["overbought"])
        atr_p = int(self.params["atr_period"])
        sl_mult = float(self.params["sl_atr_mult"])
        tp_mult = float(self.params["tp_atr_mult"])

        if len(candles) < max(period, atr_p) + 2:
            price = candles[-1].close if candles else 0.0
            return Signal(action=SignalAction.HOLD, symbol=symbol, price=price, reason="Not enough candles")

        closes = [c.close for c in candles]
        rsi_vals = rsi(closes, period)
        atr_vals = atr(candles, atr_p)

        prev_rsi, curr_rsi = rsi_vals[-2], rsi_vals[-1]
        curr_atr = atr_vals[-1] or (closes[-1] * 0.01)
        price = closes[-1]

        if prev_rsi is None or curr_rsi is None:
            return Signal(action=SignalAction.HOLD, symbol=symbol, price=price, reason="Warming up RSI")

        if prev_rsi <= oversold and curr_rsi > oversold:
            return Signal(
                action=SignalAction.BUY,
                symbol=symbol,
                price=price,
                confidence=0.78,
                reason=f"RSI({period}) rebounded above {oversold} ({curr_rsi:.1f})",
                stop_loss=round(price - curr_atr * sl_mult, 5),
                take_profit=round(price + curr_atr * tp_mult, 5),
                metadata={"rsi": round(curr_rsi, 2)},
            )

        if prev_rsi >= overbought and curr_rsi < overbought:
            action = SignalAction.SELL if allow_short else SignalAction.CLOSE
            return Signal(
                action=action,
                symbol=symbol,
                price=price,
                confidence=0.76,
                reason=f"RSI({period}) dropped below {overbought} ({curr_rsi:.1f})",
                stop_loss=round(price + curr_atr * sl_mult, 5) if allow_short else None,
                take_profit=round(price - curr_atr * tp_mult, 5) if allow_short else None,
                metadata={"rsi": round(curr_rsi, 2)},
            )

        return Signal(
            action=SignalAction.HOLD,
            symbol=symbol,
            price=price,
            reason=f"RSI neutral ({curr_rsi:.1f})",
            metadata={"rsi": round(curr_rsi, 2)},
        )
