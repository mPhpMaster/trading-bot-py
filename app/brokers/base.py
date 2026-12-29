from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Awaitable, Callable, Optional

from app.models import (
    Balance,
    BrokerInfo,
    BrokerMode,
    Candle,
    Market,
    Order,
    OrderRequest,
    Position,
    TradingRules,
)

MarketCallback = Callable[[dict[str, Any]], Awaitable[None]]


class BaseBroker(ABC):
    """Unified interface implemented by every broker (Binance, Exness, Capital.com, Paper)."""

    broker_id: str = "base"
    display_name: str = "Base Broker"
    category: str = "Multi-Asset"
    supported_modes: list[BrokerMode] = [BrokerMode.PAPER]

    def __init__(self, mode: BrokerMode = BrokerMode.PAPER) -> None:
        self.mode: BrokerMode = mode
        self._connected: bool = False
        self._last_error: Optional[str] = None

    @property
    def is_connected(self) -> bool:
        return self._connected

    @property
    def last_error(self) -> Optional[str]:
        return self._last_error

    @abstractmethod
    async def connect(self) -> bool:
        """Establish connection / authenticate session with the broker."""

    @abstractmethod
    async def disconnect(self) -> None:
        """Cleanly close open HTTP clients, sessions, or WebSocket streams."""

    @abstractmethod
    async def get_balance(self) -> list[Balance]:
        """Return account balances."""

    @abstractmethod
    async def get_markets(self) -> list[Market]:
        """Return tradable instruments / symbols."""

    @abstractmethod
    async def get_candles(
        self,
        symbol: str,
        interval: str = "1h",
        limit: int = 200,
    ) -> list[Candle]:
        """Fetch OHLCV candles for a symbol."""

    @abstractmethod
    async def get_positions(self) -> list[Position]:
        """Return currently open positions."""

    @abstractmethod
    async def place_order(self, order: OrderRequest) -> Order:
        """Submit a new market/limit/SL/TP order."""

    @abstractmethod
    async def cancel_order(self, order_id: str, symbol: Optional[str] = None) -> bool:
        """Cancel an open order by ID."""

    @abstractmethod
    async def close_position(self, position_id: str) -> Order:
        """Close an open position at market."""

    @abstractmethod
    async def subscribe_market(
        self,
        symbol: str,
        callback: MarketCallback,
        interval: str = "1m",
    ) -> Any:
        """Subscribe to live market events (candles / ticks)."""

    @abstractmethod
    async def get_trading_rules(self, symbol: str) -> TradingRules:
        """Return symbol precision, lot limits, fees, spread, and shorting support."""

    @abstractmethod
    def get_info(self) -> BrokerInfo:
        """Return status and capability metadata for the Broker Management UI."""

    def configure(self, **kwargs: Any) -> None:
        """Update runtime credentials or mode safely."""
        if "mode" in kwargs and kwargs["mode"]:
            self.mode = BrokerMode(kwargs["mode"])
