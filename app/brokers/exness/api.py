from __future__ import annotations

from typing import Any, Optional

import httpx

from app.brokers.base import BaseBroker, MarketCallback
from app.brokers.paper import PaperBroker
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


class ExnessApiBroker(BaseBroker):
    """Exness Direct API adapter for Forex, Gold (XAUUSD), Oil, and CFDs.

    - Supports PAPER mode locally with realistic CFD spreads & short-selling.
    - Supports DEMO / LIVE REST connectivity when verified Exness API credentials are configured.
    """

    broker_id = "exness"
    display_name = "Exness"
    category = "Forex & CFD"
    supported_modes = [BrokerMode.PAPER, BrokerMode.DEMO, BrokerMode.LIVE]

    def __init__(
        self,
        mode: BrokerMode = BrokerMode.PAPER,
        api_key: str = "",
        api_secret: str = "",
        account_id: str = "",
        base_url: str = "https://api.exness.com",
    ) -> None:
        super().__init__(mode=mode)
        self.api_key = api_key
        self.api_secret = api_secret
        self.account_id = account_id
        self.base_url = base_url.rstrip("/")
        self._http: Optional[httpx.AsyncClient] = None
        self._paper_delegate = PaperBroker(
            initial_balance=10000.0,
            commission_rate=0.00035,  # Raw Spread approx equivalent
            slippage_bps=3.0,
            supports_short=True,
            use_live_prices=False,
        )

    @property
    def has_credentials(self) -> bool:
        return bool(self.api_key.strip() and self.api_secret.strip() and self.account_id.strip())

    def configure(self, **kwargs: Any) -> None:
        super().configure(**kwargs)
        recreate_client = False
        for field in ("api_key", "api_secret", "account_id", "base_url"):
            if field in kwargs and kwargs[field] is not None:
                val = str(kwargs[field]).rstrip("/") if field == "base_url" else str(kwargs[field])
                if getattr(self, field) != val:
                    setattr(self, field, val)
                    if field in ("api_key", "base_url"):
                        recreate_client = True
        if recreate_client and self._http is not None:
            # Drop stale client so next request builds one with fresh Authorization/base_url
            self._http = None

    async def _client(self) -> httpx.AsyncClient:
        if self._http is None:
            self._http = httpx.AsyncClient(
                base_url=self.base_url,
                timeout=10.0,
                headers={"Authorization": f"Bearer {self.api_key}"} if self.api_key else {},
            )
        return self._http

    async def connect(self) -> bool:
        if self.mode == BrokerMode.PAPER:
            await self._paper_delegate.connect()
            self._connected = True
            self._last_error = None
            return True

        if not self.has_credentials:
            self._connected = False
            self._last_error = "Exness Direct API requires api_key, api_secret, and compatible Exness account_id."
            return False

        try:
            client = await self._client()
            resp = await client.get(f"/v1/accounts/{self.account_id}")
            resp.raise_for_status()
            self._connected = True
            self._last_error = None
            return True
        except Exception as exc:
            self._connected = False
            self._last_error = f"Exness API connection error: {exc}"
            return False

    async def disconnect(self) -> None:
        await self._paper_delegate.disconnect()
        if self._http is not None:
            await self._http.aclose()
            self._http = None
        self._connected = False

    async def get_balance(self) -> list[Balance]:
        if self.mode == BrokerMode.PAPER:
            balances = await self._paper_delegate.get_balance()
            return [Balance(asset="USD", free=b.free, locked=b.locked) for b in balances]

        client = await self._client()
        resp = await client.get(f"/v1/accounts/{self.account_id}/balance")
        resp.raise_for_status()
        data = resp.json()
        return [
            Balance(
                asset=data.get("currency", "USD"),
                free=float(data.get("free_margin", 0.0)),
                locked=float(data.get("margin", 0.0)),
            )
        ]

    async def get_markets(self) -> list[Market]:
        return [
            Market(symbol="XAUUSD", base_asset="XAU", quote_asset="USD", asset_class="commodity", price_precision=2, quantity_precision=2, min_qty=0.01, supports_short=True, tradable_24_7=False),
            Market(symbol="EURUSD", base_asset="EUR", quote_asset="USD", asset_class="forex", price_precision=5, quantity_precision=2, min_qty=0.01, supports_short=True, tradable_24_7=False),
            Market(symbol="GBPUSD", base_asset="GBP", quote_asset="USD", asset_class="forex", price_precision=5, quantity_precision=2, min_qty=0.01, supports_short=True, tradable_24_7=False),
            Market(symbol="USOIL", base_asset="USOIL", quote_asset="USD", asset_class="commodity", price_precision=2, quantity_precision=2, min_qty=0.01, supports_short=True, tradable_24_7=False),
            Market(symbol="BTCUSDT", base_asset="BTC", quote_asset="USDT", asset_class="crypto", price_precision=2, quantity_precision=3, min_qty=0.001, supports_short=True, tradable_24_7=True),
        ]

    async def get_candles(
        self,
        symbol: str,
        interval: str = "1h",
        limit: int = 200,
    ) -> list[Candle]:
        if self.mode == BrokerMode.PAPER or not self.has_credentials:
            return await self._paper_delegate.get_candles(symbol, interval=interval, limit=limit)

        client = await self._client()
        resp = await client.get(
            f"/v1/markets/{symbol.upper()}/candles",
            params={"timeframe": interval, "limit": limit},
        )
        resp.raise_for_status()
        return [Candle(**row) for row in resp.json().get("candles", [])]

    async def get_positions(self) -> list[Position]:
        if self.mode == BrokerMode.PAPER:
            positions = await self._paper_delegate.get_positions()
            for p in positions:
                p.broker = self.broker_id
            return positions

        client = await self._client()
        resp = await client.get(f"/v1/accounts/{self.account_id}/positions")
        resp.raise_for_status()
        return [Position(**row) for row in resp.json().get("positions", [])]

    async def place_order(self, order: OrderRequest) -> Order:
        if self.mode == BrokerMode.PAPER:
            res = await self._paper_delegate.place_order(order)
            res.broker = self.broker_id
            res.commission_asset = "USD"
            return res

        client = await self._client()
        resp = await client.post(
            f"/v1/accounts/{self.account_id}/orders",
            json=order.model_dump(mode="json"),
        )
        resp.raise_for_status()
        return Order(**resp.json())

    async def cancel_order(self, order_id: str, symbol: Optional[str] = None) -> bool:
        if self.mode == BrokerMode.PAPER:
            return await self._paper_delegate.cancel_order(order_id, symbol=symbol)
        client = await self._client()
        resp = await client.delete(f"/v1/accounts/{self.account_id}/orders/{order_id}")
        return resp.status_code in (200, 204)

    async def close_position(self, position_id: str) -> Order:
        if self.mode == BrokerMode.PAPER:
            res = await self._paper_delegate.close_position(position_id)
            res.broker = self.broker_id
            return res
        client = await self._client()
        resp = await client.post(f"/v1/accounts/{self.account_id}/positions/{position_id}/close")
        resp.raise_for_status()
        return Order(**resp.json())

    async def subscribe_market(
        self,
        symbol: str,
        callback: MarketCallback,
        interval: str = "1m",
    ) -> Any:
        return await self._paper_delegate.subscribe_market(symbol, callback, interval=interval)

    async def get_trading_rules(self, symbol: str) -> TradingRules:
        return TradingRules(
            symbol=symbol.upper(),
            min_qty=0.01,
            max_qty=1000.0,
            step_size=0.01,
            tick_size=0.01 if "USD" in symbol.upper() and not symbol.upper().startswith("EUR") else 0.00001,
            min_notional=10.0,
            maker_fee=0.00035,
            taker_fee=0.00035,
            typical_spread_bps=3.0,
            supports_short=True,
            max_leverage=200.0,
        )

    async def verify_connection(self, symbol: str = "XAUUSD") -> dict[str, Any]:
        sym = "XAUUSD" if symbol.upper() == "BTCUSDT" else symbol.upper()
        report = await super().verify_connection(symbol=sym)
        if self.mode != BrokerMode.PAPER:
            report["checks"].append(
                {
                    "id": "direct_api",
                    "ok": self.has_credentials and self._connected,
                    "detail": (
                        f"Direct REST API connected for account {self.account_id} (no MetaTrader needed)."
                        if (self.has_credentials and self._connected)
                        else "Requires verified Exness Direct API key, secret & compatible Exness account ID."
                    ),
                }
            )
            report["overall_ok"] = all(c["ok"] for c in report["checks"])
        return report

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
            has_credentials=self.has_credentials,
            last_error=self._last_error,
            capabilities={
                "rest_api": True,
                "websocket": True,
                "historical_candles": True,
                "short_selling": True,
                "testnet_demo": True,
                "mt5_bridge_available": True,
            },
            fee_profile={
                "maker_fee": 0.00035,
                "taker_fee": 0.00035,
                "spread_bps": 3.0,
            },
        )
