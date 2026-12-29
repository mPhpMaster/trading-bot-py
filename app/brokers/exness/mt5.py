from __future__ import annotations

from typing import Any, Optional

from app.brokers.base import BaseBroker, MarketCallback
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

try:
    import MetaTrader5 as mt5  # type: ignore
except ImportError:
    mt5 = None


class ExnessMT5Broker(BaseBroker):
    """Alternative Windows-only MetaTrader 5 bridge adapter for Exness accounts."""

    broker_id = "exness_mt5"
    display_name = "Exness (MT5 Bridge)"
    category = "Forex & CFD (Windows MT5)"
    supported_modes = [BrokerMode.DEMO, BrokerMode.LIVE]

    def __init__(
        self,
        mode: BrokerMode = BrokerMode.DEMO,
        login: Optional[int] = None,
        password: str = "",
        server: str = "",
    ) -> None:
        super().__init__(mode=mode)
        self.login = login
        self.password = password
        self.server = server

    async def connect(self) -> bool:
        if mt5 is None:
            self._connected = False
            self._last_error = "MetaTrader5 Python package is not installed (Windows terminal required)."
            return False
        initialized = mt5.initialize(login=self.login, password=self.password, server=self.server) if self.login else mt5.initialize()
        if not initialized:
            self._connected = False
            self._last_error = f"MT5 initialize failed: {mt5.last_error()}"
            return False
        self._connected = True
        self._last_error = None
        return True

    async def disconnect(self) -> None:
        if mt5 is not None and self._connected:
            mt5.shutdown()
        self._connected = False

    async def get_balance(self) -> list[Balance]:
        if mt5 is None or not self._connected:
            return []
        info = mt5.account_info()
        if info is None:
            return []
        return [Balance(asset=info.currency, free=float(info.margin_free), locked=float(info.margin))]

    async def get_markets(self) -> list[Market]:
        return [
            Market(symbol="XAUUSDm", base_asset="XAU", quote_asset="USD", asset_class="commodity", supports_short=True, tradable_24_7=False),
            Market(symbol="EURUSDm", base_asset="EUR", quote_asset="USD", asset_class="forex", supports_short=True, tradable_24_7=False),
        ]

    async def get_candles(self, symbol: str, interval: str = "1h", limit: int = 200) -> list[Candle]:
        raise NotImplementedError("Connect Windows MT5 terminal to stream historical MT5 rates.")

    async def get_positions(self) -> list[Position]:
        return []

    async def place_order(self, order: OrderRequest) -> Order:
        raise NotImplementedError("MT5 order execution requires an active Windows MetaTrader 5 terminal.")

    async def cancel_order(self, order_id: str, symbol: Optional[str] = None) -> bool:
        return False

    async def close_position(self, position_id: str) -> Order:
        raise NotImplementedError("MT5 position closing requires an active Windows MetaTrader 5 terminal.")

    async def subscribe_market(self, symbol: str, callback: MarketCallback, interval: str = "1m") -> Any:
        return None

    async def get_trading_rules(self, symbol: str) -> TradingRules:
        return TradingRules(symbol=symbol.upper(), supports_short=True, max_leverage=200.0)

    def get_info(self) -> BrokerInfo:
        return BrokerInfo(
            id=self.broker_id,
            name=self.display_name,
            category=self.category,
            supported_modes=[m.value for m in self.supported_modes],
            active_mode=self.mode.value,
            connected=self._connected,
            sandbox=self.mode != BrokerMode.LIVE,
            supports_short=True,
            has_credentials=bool(self.login and self.password and self.server),
            last_error=self._last_error,
            capabilities={
                "rest_api": False,
                "websocket": False,
                "historical_candles": mt5 is not None,
                "short_selling": True,
                "testnet_demo": True,
            },
        )
