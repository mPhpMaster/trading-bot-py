from __future__ import annotations

from app.indicators.technical import atr, bollinger_bands, ema, rsi
from app.models import Candle, Signal, SignalAction
from app.strategies.base import BaseStrategy


class AIDecisionStrategy(BaseStrategy):
    """Hybrid AI + Multi-Factor Quantitative Decision Strategy.

    - In Backtesting (or when no AI API key is configured), computes a composite multi-factor
      score from EMA trend alignment, RSI momentum, Bollinger position, and ATR risk levels.
    - In Live / Paper Bot execution, when an AI provider (Gemini or OpenAI-compatible) is enabled
      in Settings, ExecutionEngine sends the compact indicator snapshot to AIAdvisor to refine
      the final BUY / SELL / CLOSE / HOLD decision while still enforcing ATR SL/TP and RiskManager.
    """

    strategy_id = "ai_decision"
    name = "AI Decision (LLM + Multi-Factor Quant)"
    description = (
        "Combines EMA(9/21/50), RSI(14), Bollinger Bands, and optional Gemini/OpenAI LLM "
        "decision refinement with strict ATR Stop-Loss / Take-Profit risk protection."
    )
    default_params = {
        "fast_ema": 9,
        "slow_ema": 21,
        "trend_ema": 50,
        "rsi_period": 14,
        "entry_score_threshold": 2,
        "sl_atr_mult": 1.6,
        "tp_atr_mult": 2.8,
    }

    def generate_signal(
        self,
        symbol: str,
        candles: list[Candle],
        allow_short: bool = False,
    ) -> Signal:
        fast_p = int(self.params["fast_ema"])
        slow_p = int(self.params["slow_ema"])
        trend_p = int(self.params["trend_ema"])
        rsi_p = int(self.params["rsi_period"])
        threshold = int(self.params["entry_score_threshold"])
        sl_mult = float(self.params["sl_atr_mult"])
        tp_mult = float(self.params["tp_atr_mult"])

        min_bars = max(trend_p, slow_p, rsi_p, 20) + 5
        if len(candles) < min_bars:
            price = candles[-1].close if candles else 0.0
            return Signal(
                action=SignalAction.HOLD,
                symbol=symbol,
                price=price,
                confidence=0.0,
                reason=f"Warmup: need {min_bars} candles for AI multi-factor analysis.",
            )

        closes = [c.close for c in candles]

        ema_fast = ema(closes, fast_p)[-1]
        ema_slow = ema(closes, slow_p)[-1]
        ema_trend = ema(closes, trend_p)[-1]
        rsi_vals = rsi(closes, rsi_p)
        cur_rsi = rsi_vals[-1]
        atr_val = atr(candles, 14)[-1]
        upper_bb, mid_bb, lower_bb = bollinger_bands(closes, 20, 2.0)

        price = closes[-1]
        if (
            ema_fast is None
            or ema_slow is None
            or ema_trend is None
            or cur_rsi is None
            or upper_bb[-1] is None
            or lower_bb[-1] is None
        ):
            return Signal(action=SignalAction.HOLD, symbol=symbol, price=price, confidence=0.0, reason="Indicators warming up")

        effective_atr = atr_val if atr_val and atr_val > 0 else price * 0.012
        score = 0
        factors: list[str] = []

        # Factor 1: Short/medium EMA alignment
        if ema_fast > ema_slow:
            score += 1
            factors.append("EMA9>21")
        elif ema_fast < ema_slow:
            score -= 1
            factors.append("EMA9<21")

        # Factor 2: Macro trend filter
        if price > ema_trend:
            score += 1
            factors.append("Above EMA50")
        elif price < ema_trend:
            score -= 1
            factors.append("Below EMA50")

        # Factor 3: RSI momentum / exhaustion
        if 42.0 <= cur_rsi <= 65.0:
            score += 1
            factors.append(f"RSI {cur_rsi:.1f} bull")
        elif cur_rsi < 30.0:
            score += 1
            factors.append(f"RSI {cur_rsi:.1f} oversold")
        elif 35.0 <= cur_rsi < 42.0:
            score -= 1
            factors.append(f"RSI {cur_rsi:.1f} bear")
        elif cur_rsi > 72.0:
            score -= 1
            factors.append(f"RSI {cur_rsi:.1f} overbought")

        # Factor 4: Bollinger band mean-reversion / breakout confirmation
        bb_span = max(upper_bb[-1] - lower_bb[-1], 1e-9)
        bb_pos = (price - lower_bb[-1]) / bb_span
        if bb_pos < 0.25:
            score += 1
            factors.append("Near Lower BB")
        elif bb_pos > 0.85:
            score -= 1
            factors.append("Near Upper BB")

        meta = {
            "ema_fast": round(ema_fast, 5),
            "ema_slow": round(ema_slow, 5),
            "ema_trend": round(ema_trend, 5),
            "rsi": round(cur_rsi, 2),
            "bb_pos": round(bb_pos, 3),
            "atr": round(effective_atr, 5),
            "quant_score": score,
        }

        if score >= threshold:
            conf = min(0.95, 0.55 + score * 0.1)
            return Signal(
                action=SignalAction.BUY,
                symbol=symbol,
                price=price,
                confidence=round(conf, 2),
                reason=f"Multi-factor bullish score +{score} ({', '.join(factors)})",
                stop_loss=round(price - effective_atr * sl_mult, 5),
                take_profit=round(price + effective_atr * tp_mult, 5),
                metadata=meta,
            )

        if score <= -threshold:
            conf = min(0.95, 0.55 + abs(score) * 0.1)
            if allow_short:
                return Signal(
                    action=SignalAction.SELL,
                    symbol=symbol,
                    price=price,
                    confidence=round(conf, 2),
                    reason=f"Multi-factor bearish score {score} ({', '.join(factors)})",
                    stop_loss=round(price + effective_atr * sl_mult, 5),
                    take_profit=round(price - effective_atr * tp_mult, 5),
                    metadata=meta,
                )
            return Signal(
                action=SignalAction.CLOSE,
                symbol=symbol,
                price=price,
                confidence=round(conf, 2),
                reason=f"Spot exit score {score} ({', '.join(factors)})",
                metadata=meta,
            )

        return Signal(
            action=SignalAction.HOLD,
            symbol=symbol,
            price=price,
            confidence=0.4,
            reason=f"Neutral quant score {score} ({', '.join(factors)})",
            metadata=meta,
        )
