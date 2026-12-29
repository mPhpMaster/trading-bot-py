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

    async def verify_connection(self, symbol: str = "BTCUSDT") -> dict[str, Any]:
        """Run a safe, non-destructive end-to-end diagnostic check against this broker."""
        checks: list[dict[str, Any]] = []
        ok_connect = await self.connect()
        checks.append(
            {
                "id": "connection",
                "ok": ok_connect,
                "detail": (
                    f"Connected to {self.display_name} ({self.mode.value})"
                    if ok_connect
                    else (self.last_error or "Connection failed")
                ),
            }
        )

        balances_summary = ""
        if ok_connect:
            try:
                bals = await self.get_balance()
                balances_summary = ", ".join(
                    f"{b.asset}: {b.free:,.4f}" for b in bals[:4]
                ) or "No non-zero balances"
                checks.append({"id": "account", "ok": True, "detail": balances_summary})
            except Exception as exc:
                checks.append({"id": "account", "ok": False, "detail": str(exc)})
        else:
            checks.append({"id": "account", "ok": False, "detail": "Skipped (not connected)"})

        try:
            candles = await self.get_candles(symbol=symbol, interval="1h", limit=20)
            last_px = candles[-1].close if candles else 0.0
            checks.append(
                {
                    "id": "market_data",
                    "ok": len(candles) > 0,
                    "detail": f"{len(candles)} candles for {symbol.upper()} (last: {last_px:,.4f})",
                }
            )
        except Exception as exc:
            checks.append({"id": "market_data", "ok": False, "detail": str(exc)})

        try:
            rules = await self.get_trading_rules(symbol)
            checks.append(
                {
                    "id": "rules",
                    "ok": True,
                    "detail": (
                        f"stepSize={rules.step_size}, tickSize={rules.tick_size}, "
                        f"minNotional=${rules.min_notional}"
                    ),
                }
            )
        except Exception as exc:
            checks.append({"id": "rules", "ok": False, "detail": str(exc)})

        return {
            "broker_id": self.broker_id,
            "mode": self.mode.value,
            "symbol": symbol.upper(),
            "overall_ok": all(c["ok"] for c in checks),
            "checks": checks,
        }
