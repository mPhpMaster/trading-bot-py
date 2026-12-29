from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from app.models import Candle, Signal


class BaseStrategy(ABC):
    strategy_id: str = "base"
    name: str = "Base Strategy"
    description: str = ""
    default_params: dict[str, Any] = {}

    def __init__(self, params: dict[str, Any] | None = None) -> None:
        self.params: dict[str, Any] = {**self.default_params, **(params or {})}

    @abstractmethod
    def generate_signal(
        self,
        symbol: str,
        candles: list[Candle],
        allow_short: bool = False,
    ) -> Signal:
        """Analyze historical candles up to the latest bar and emit a trading signal."""

    def info(self) -> dict[str, Any]:
        return {
            "id": self.strategy_id,
            "name": self.name,
            "description": self.description,
            "default_params": self.default_params,
        }
