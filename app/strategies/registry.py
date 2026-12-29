from __future__ import annotations

from typing import Any, Type

from app.strategies.ai_decision import AIDecisionStrategy
from app.strategies.base import BaseStrategy
from app.strategies.bollinger_breakout import BollingerBreakoutStrategy
from app.strategies.ema_crossover import EMACrossoverStrategy
from app.strategies.rsi_mean_reversion import RSIMeanReversionStrategy
from app.strategies.trend_pullback import TrendPullbackStrategy

STRATEGIES: dict[str, Type[BaseStrategy]] = {
    EMACrossoverStrategy.strategy_id: EMACrossoverStrategy,
    RSIMeanReversionStrategy.strategy_id: RSIMeanReversionStrategy,
    TrendPullbackStrategy.strategy_id: TrendPullbackStrategy,
    BollingerBreakoutStrategy.strategy_id: BollingerBreakoutStrategy,
    AIDecisionStrategy.strategy_id: AIDecisionStrategy,
}

DEFAULT_OPTIMIZATION_GRIDS: dict[str, list[dict[str, Any]]] = {
    "ema_crossover": [
        {"fast_period": f, "slow_period": s, "sl_atr_mult": sl, "tp_atr_mult": tp}
        for f, s in [(7, 18), (9, 21), (12, 26), (15, 35)]
        for sl, tp in [(1.5, 2.5), (1.8, 3.0), (2.0, 3.5)]
    ],
    "rsi_mean_reversion": [
        {"rsi_period": p, "oversold": lo, "overbought": hi}
        for p in [10, 14, 20]
        for lo, hi in [(28.0, 72.0), (32.0, 68.0), (35.0, 65.0)]
    ],
    "trend_pullback": [
        {"trend_ema": t, "pullback_buy_rsi": b, "pullback_sell_rsi": s}
        for t in [40, 50, 80]
        for b, s in [(38.0, 62.0), (42.0, 58.0), (45.0, 55.0)]
    ],
    "bollinger_breakout": [
        {"bb_period": p, "std_mult": m}
        for p in [15, 20, 25]
        for m in [1.8, 2.0, 2.3]
    ],
    "ai_decision": [
        {"entry_score_threshold": th, "sl_atr_mult": sl, "tp_atr_mult": tp}
        for th in [2, 3]
        for sl, tp in [(1.4, 2.5), (1.6, 2.8), (2.0, 3.5)]
    ],
}


def get_strategy(strategy_id: str, params: dict[str, Any] | None = None) -> BaseStrategy:
    cls = STRATEGIES.get(strategy_id)
    if cls is None:
        raise KeyError(f"Unknown strategy '{strategy_id}'. Available: {list(STRATEGIES.keys())}")
    return cls(params=params)


def list_strategies() -> list[dict[str, Any]]:
    return [cls().info() for cls in STRATEGIES.values()]
