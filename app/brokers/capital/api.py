from __future__ import annotations

from datetime import datetime, timezone
import time
from typing import Any, Optional

import httpx

from app.brokers.base import BaseBroker, MarketCallback
from app.brokers.capital.websocket import CapitalWebSocket
from app.brokers.paper import PaperBroker
from app.models import (
    Balance,
    BrokerInfo,
    BrokerMode,
    Candle,
    Market,
    Order,
    OrderRequest,
    OrderSide,
    OrderStatus,
    OrderType,
    Position,
    TradingRules,
)

CAPITAL_RESOLUTION_MAP: dict[str, str] = {
    "1m": "MINUTE",
    "5m": "MINUTE_5",
    "15m": "MINUTE_15",
    "30m": "MINUTE_30",
    "1h": "HOUR",
    "4h": "HOUR_4",
    "1d": "DAY",
}


class CapitalApiBroker(BaseBroker):
    """Capital.com Multi-Asset CFD adapter with automatic <10-minute session token management.

    Handles Capital.com's CST & X-SECURITY-TOKEN header lifecycle and transparently
    refreshes sessions before the 10-minute inactivity window expires.
    """

    broker_id = "capital"
    display_name = "Capital.com"
    category = "Multi-Asset CFD"
    supported_modes = [BrokerMode.PAPER, BrokerMode.DEMO, BrokerMode.LIVE]

    DEMO_BASE_URL = "https://demo-api-capital.backend-capital.com"
    LIVE_BASE_URL = "https://api-capital.backend-capital.com"
    SESSION_TTL_SECONDS = 540.0  # Refresh proactively at 9 minutes (Capital expires at 10m)

    def __init__(
        self,
        mode: BrokerMode = BrokerMode.PAPER,
        api_key: str = "",
        identifier: str = "",
        password: str = "",
    ) -> None:
        super().__init__(mode=mode)
        self.api_key = api_key
        self.identifier = identifier
        self.password = password
        self._cst: Optional[str] = None
        self._security_token: Optional[str] = None
        self._last_activity_ts: float = 0.0
        self._http: Optional[httpx.AsyncClient] = None
        self._ws = CapitalWebSocket()
        self._paper_delegate = PaperBroker(
            initial_balance=10000.0,
            commission_rate=0.0,  # Capital.com monetizes mainly via spread
            slippage_bps=4.5,
            supports_short=True,
            use_live_prices=False,
        )

    @property
    def base_url(self) -> str:
        return self.LIVE_BASE_URL if self.mode == BrokerMode.LIVE else self.DEMO_BASE_URL

    @property
    def has_credentials(self) -> bool:
        return bool(self.api_key.strip() and self.identifier.strip() and self.password.strip())

    def configure(self, **kwargs: Any) -> None:
        super().configure(**kwargs)
        for field in ("api_key", "identifier", "password"):
            if field in kwargs and kwargs[field] is not None:
                setattr(self, field, str(kwargs[field]))

    def is_session_expired(self, now: Optional[float] = None) -> bool:
        if not self._cst or not self._security_token:
            return True
        current = now if now is not None else time.monotonic()
        return (current - self._last_activity_ts) >= self.SESSION_TTL_SECONDS

    async def _client(self) -> httpx.AsyncClient:
        if self._http is None:
            self._http = httpx.AsyncClient(timeout=10.0)
        return self._http

    async def _ensure_session(self) -> dict[str, str]:
        if self.is_session_expired():
            ok = await self.connect()
            if not ok:
                raise PermissionError(self._last_error or "Unable to authenticate Capital.com session")
        self._last_activity_ts = time.monotonic()
        return {
            "CST": self._cst or "",
            "X-SECURITY-TOKEN": self._security_token or "",
        }

    async def connect(self) -> bool:
        if self.mode == BrokerMode.PAPER:
            await self._paper_delegate.connect()
            self._connected = True
            self._last_error = None
            return True

        if not self.has_credentials:
            self._connected = False
            self._last_error = "Capital.com Demo/Live requires api_key, identifier (email), and password."
            return False

        try:
            client = await self._client()
            resp = await client.post(
                f"{self.base_url}/api/v1/session",
                headers={"X-CAP-API-KEY": self.api_key},
                json={"identifier": self.identifier, "password": self.password},
            )
            resp.raise_for_status()
            self._cst = resp.headers.get("CST")
            self._security_token = resp.headers.get("X-SECURITY-TOKEN")
            self._last_activity_ts = time.monotonic()
            self._connected = bool(self._cst and self._security_token)
            self._last_error = None if self._connected else "Missing CST / X-SECURITY-TOKEN headers."
            return self._connected
        except Exception as exc:
            self._connected = False
            self._last_error = f"Capital.com auth failed: {exc}"
            return False

    async def disconnect(self) -> None:
        await self._ws.close_all()
        await self._paper_delegate.disconnect()
        if self._http is not None:
            await self._http.aclose()
            self._http = None
        self._cst = None
        self._security_token = None
        self._connected = False

    async def get_balance(self) -> list[Balance]:
        if self.mode == BrokerMode.PAPER:
            balances = await self._paper_delegate.get_balance()
            return [Balance(asset="USD", free=b.free, locked=b.locked) for b in balances]

        headers = await self._ensure_session()
        client = await self._client()
        resp = await client.get(f"{self.base_url}/api/v1/accounts", headers=headers)
        resp.raise_for_status()
        out: list[Balance] = []
        for acct in resp.json().get("accounts", []):
            bal = acct.get("balance", {})
            out.append(
                Balance(
                    asset=acct.get("currency", "USD"),
                    free=float(bal.get("available", 0.0)),
                    locked=float(bal.get("deposit", 0.0)) - float(bal.get("available", 0.0)),
                )
            )
        return out

    async def get_markets(self) -> list[Market]:
        return [
            Market(symbol="GOLD", base_asset="XAU", quote_asset="USD", asset_class="commodity", price_precision=2, quantity_precision=2, supports_short=True, tradable_24_7=False),
            Market(symbol="EURUSD", base_asset="EUR", quote_asset="USD", asset_class="forex", price_precision=5, quantity_precision=2, supports_short=True, tradable_24_7=False),
            Market(symbol="OIL_CRUDE", base_asset="USOIL", quote_asset="USD", asset_class="commodity", price_precision=2, quantity_precision=2, supports_short=True, tradable_24_7=False),
            Market(symbol="BTCUSD", base_asset="BTC", quote_asset="USD", asset_class="crypto", price_precision=2, quantity_precision=3, supports_short=True, tradable_24_7=True),
            Market(symbol="US500", base_asset="SPX", quote_asset="USD", asset_class="index", price_precision=2, quantity_precision=2, supports_short=True, tradable_24_7=False),
        ]

    @staticmethod
    def parse_snapshot_ts(value: Any, fallback_idx: int = 0) -> int:
        if isinstance(value, (int, float)):
            return int(value)
        if isinstance(value, str):
            text = value.strip()
            if text.isdigit():
                return int(text)
            try:
                dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                return int(dt.timestamp() * 1000)
            except ValueError:
                pass
        return fallback_idx

    async def get_candles(
        self,
        symbol: str,
        interval: str = "1h",
        limit: int = 200,
    ) -> list[Candle]:
        if self.mode == BrokerMode.PAPER or not self.has_credentials:
            return await self._paper_delegate.get_candles(symbol, interval=interval, limit=limit)

        headers = await self._ensure_session()
        client = await self._client()
        resolution = CAPITAL_RESOLUTION_MAP.get(interval, "HOUR")
        resp = await client.get(
            f"{self.base_url}/api/v1/prices/{symbol.upper()}",
            headers=headers,
            params={"resolution": resolution, "max": min(limit, 1000)},
        )
        resp.raise_for_status()
        candles: list[Candle] = []
        for idx, p in enumerate(resp.json().get("prices", [])):
            candles.append(
                Candle(
                    timestamp=self.parse_snapshot_ts(p.get("snapshotTimeUTC"), idx),
                    open=float(p["openPrice"]["mid"]),
                    high=float(p["highPrice"]["mid"]),
                    low=float(p["lowPrice"]["mid"]),
                    close=float(p["closePrice"]["mid"]),
                    volume=float(p.get("lastTradedVolume", 0)),
                )
            )
        return candles

    async def get_positions(self) -> list[Position]:
        if self.mode == BrokerMode.PAPER:
            positions = await self._paper_delegate.get_positions()
            for p in positions:
                p.broker = self.broker_id
            return positions

        headers = await self._ensure_session()
        client = await self._client()
        resp = await client.get(f"{self.base_url}/api/v1/positions", headers=headers)
        resp.raise_for_status()
        result: list[Position] = []
        for item in resp.json().get("positions", []):
            pos = item.get("position", {})
            mkt = item.get("market", {})
            result.append(
                Position(
                    id=str(pos.get("dealId")),
                    broker=self.broker_id,
                    symbol=mkt.get("epic", ""),
                    side=OrderSide.BUY if pos.get("direction") == "BUY" else OrderSide.SELL,
                    quantity=float(pos.get("size", 0)),
                    entry_price=float(pos.get("level", 0)),
                    current_price=float(mkt.get("bid", pos.get("level", 0))),
                    unrealized_pnl=float(pos.get("upl", 0)),
                    stop_loss=pos.get("stopLevel"),
                    take_profit=pos.get("profitLevel"),
                )
            )
        return result

    async def place_order(self, order: OrderRequest) -> Order:
        if self.mode == BrokerMode.PAPER:
            res = await self._paper_delegate.place_order(order)
            res.broker = self.broker_id
            res.commission_asset = "USD"
            return res

        headers = await self._ensure_session()
        client = await self._client()
        payload: dict[str, Any] = {
            "epic": order.symbol.upper(),
            "direction": order.side.value,
            "size": order.quantity,
        }
        if order.stop_loss is not None:
            payload["stopLevel"] = order.stop_loss
        if order.take_profit is not None:
            payload["profitLevel"] = order.take_profit

        resp = await client.post(
            f"{self.base_url}/api/v1/positions",
            headers=headers,
            json=payload,
        )
        resp.raise_for_status()
        data = resp.json()
        return Order(
            id=str(data.get("dealReference", "")),
            broker=self.broker_id,
            symbol=order.symbol.upper(),
            side=order.side,
            order_type=order.order_type,
            quantity=order.quantity,
            filled_quantity=order.quantity,
            price=order.price or 0.0,
            status=OrderStatus.FILLED,
            commission=0.0,
            commission_asset="USD",
            raw=data,
        )

    async def cancel_order(self, order_id: str, symbol: Optional[str] = None) -> bool:
        if self.mode == BrokerMode.PAPER:
            return await self._paper_delegate.cancel_order(order_id, symbol=symbol)
        headers = await self._ensure_session()
        client = await self._client()
        resp = await client.delete(f"{self.base_url}/api/v1/workingorders/{order_id}", headers=headers)
        return resp.status_code == 200

    async def close_position(self, position_id: str) -> Order:
        if self.mode == BrokerMode.PAPER:
            res = await self._paper_delegate.close_position(position_id)
            res.broker = self.broker_id
            return res
        headers = await self._ensure_session()
        client = await self._client()
        resp = await client.delete(f"{self.base_url}/api/v1/positions/{position_id}", headers=headers)
        resp.raise_for_status()
        return Order(
            id=position_id,
            broker=self.broker_id,
            symbol="",
            side=OrderSide.SELL,
            order_type=OrderType.MARKET,
            quantity=0.0,
            price=0.0,
            status=OrderStatus.FILLED,
            raw=resp.json(),
        )

    async def subscribe_market(
        self,
        symbol: str,
        callback: MarketCallback,
        interval: str = "1m",
    ) -> Any:
        if self.mode == BrokerMode.PAPER or not self._cst or not self._security_token:
            return await self._paper_delegate.subscribe_market(symbol, callback, interval=interval)
        return await self._ws.subscribe(symbol, self._cst, self._security_token, callback)

    async def get_trading_rules(self, symbol: str) -> TradingRules:
        return TradingRules(
            symbol=symbol.upper(),
            min_qty=0.01,
            max_qty=1000.0,
            step_size=0.01,
            tick_size=0.01,
            min_notional=10.0,
            maker_fee=0.0,
            taker_fee=0.0,
            typical_spread_bps=4.5,
            supports_short=True,
            max_leverage=30.0,
        )

    async def verify_connection(self, symbol: str = "EURUSD") -> dict[str, Any]:
        sym = "EURUSD" if symbol.upper() == "BTCUSDT" else symbol.upper()
        report = await super().verify_connection(symbol=sym)
        if self.mode != BrokerMode.PAPER:
            report["checks"].append(
                {
                    "id": "session_token",
                    "ok": bool(self._cst and self._security_token),
                    "detail": (
                        "CST & X-SECURITY-TOKEN active (auto-refresh every 9 min before 10m timeout)."
                        if (self._cst and self._security_token)
                        else "Missing CST/X-SECURITY-TOKEN — enter Capital.com Demo API key, email & password."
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
                "auto_session_refresh": True,
            },
            fee_profile={
                "maker_fee": 0.0,
                "taker_fee": 0.0,
                "spread_bps": 4.5,
            },
        )
