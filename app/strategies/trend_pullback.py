from __future__ import annotations

from app.indicators.technical import atr, ema, rsi
from app.models import Candle, Signal, SignalAction
from app.strategies.base import BaseStrategy


class TrendPullbackStrategy(BaseStrategy):
    strategy_id = "trend_pullback"
    name = "Trend Pullback (EMA + RSI)"
    description = (
        "Follows the macro trend using Slow EMA and enters on RSI pullbacks "
        "in the trend direction with ATR Stop Loss and Take Profit."
    )
    default_params = {
        "trend_ema": 50,
        "fast_ema": 14,
        "rsi_period": 14,
        "pullback_buy_rsi": 42.0,
        "pullback_sell_rsi": 58.0,
        "atr_period": 14,
        "sl_atr_mult": 1.6,
        "tp_atr_mult": 3.0,
    }

    def generate_signal(
        self,
        symbol: str,
        candles: list[Candle],
        allow_short: bool = False,
    ) -> Signal:
        trend_p = int(self.params["trend_ema"])
        fast_p = int(self.params["fast_ema"])
        rsi_p = int(self.params["rsi_period"])
        buy_rsi = float(self.params["pullback_buy_rsi"])
        sell_rsi = float(self.params["pullback_sell_rsi"])
        atr_p = int(self.params["atr_period"])
        sl_mult = float(self.params["sl_atr_mult"])
        tp_mult = float(self.params["tp_atr_mult"])

        if len(candles) < max(trend_p, fast_p, rsi_p, atr_p) + 2:
            price = candles[-1].close if candles else 0.0
            return Signal(action=SignalAction.HOLD, symbol=symbol, price=price, reason="Warming up trend EMAs")

        closes = [c.close for c in candles]
        trend = ema(closes, trend_p)
        fast = ema(closes, fast_p)
        rsi_vals = rsi(closes, rsi_p)
        atr_vals = atr(candles, atr_p)

        price = closes[-1]
        t_val, f_val = trend[-1], fast[-1]
        prev_r, curr_r = rsi_vals[-2], rsi_vals[-1]
        curr_atr = atr_vals[-1] or (price * 0.01)

        if t_val is None or f_val is None or prev_r is None or curr_r is None:
            return Signal(action=SignalAction.HOLD, symbol=symbol, price=price, reason="Indicators initializing")

        # Uptrend pullback rebound
        if price > t_val and f_val > t_val and prev_r <= buy_rsi and curr_r > buy_rsi:
            return Signal(
                action=SignalAction.BUY,
                symbol=symbol,
                price=price,
                confidence=0.84,
                reason=f"Uptrend pullback: Price > EMA({trend_p}) & RSI rebounded ({curr_r:.1f})",
                stop_loss=round(price - curr_atr * sl_mult, 5),
                take_profit=round(price + curr_atr * tp_mult, 5),
                metadata={"trend_ema": round(t_val, 4), "rsi": round(curr_r, 2)},
            )

        # Downtrend rally rejection
        if price < t_val and f_val < t_val and prev_r >= sell_rsi and curr_r < sell_rsi:
            action = SignalAction.SELL if allow_short else SignalAction.CLOSE
            return Signal(
                action=action,
                symbol=symbol,
                price=price,
                confidence=0.81,
                reason=f"Downtrend rejection: Price < EMA({trend_p}) & RSI reversed ({curr_r:.1f})",
                stop_loss=round(price + curr_atr * sl_mult, 5) if allow_short else None,
                take_profit=round(price - curr_atr * tp_mult, 5) if allow_short else None,
                metadata={"trend_ema": round(t_val, 4), "rsi": round(curr_r, 2)},
            )

        return Signal(
            action=SignalAction.HOLD,
            symbol=symbol,
            price=price,
            reason=f"Waiting for pullback (RSI {curr_r:.1f})",
            metadata={"trend_ema": round(t_val, 4), "rsi": round(curr_r, 2)},
        )
