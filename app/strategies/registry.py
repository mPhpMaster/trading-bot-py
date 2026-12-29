from __future__ import annotations

from typing import Any, Type

from app.strategies.base import BaseStrategy
from app.strategies.ema_crossover import EMACrossoverStrategy
from app.strategies.rsi_mean_reversion import RSIMeanReversionStrategy

STRATEGIES: dict[str, Type[BaseStrategy]] = {
    EMACrossoverStrategy.strategy_id: EMACrossoverStrategy,
    RSIMeanReversionStrategy.strategy_id: RSIMeanReversionStrategy,
}


def get_strategy(strategy_id: str, params: dict[str, Any] | None = None) -> BaseStrategy:
    cls = STRATEGIES.get(strategy_id)
    if cls is None:
        raise KeyError(f"Unknown strategy '{strategy_id}'. Available: {list(STRATEGIES.keys())}")
    return cls(params=params)


def list_strategies() -> list[dict[str, Any]]:
    return [cls().info() for cls in STRATEGIES.values()]
