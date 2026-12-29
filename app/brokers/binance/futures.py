from __future__ import annotations

from typing import Any, Optional

from app.brokers.binance.spot import BinanceSpotBroker
from app.models import (
    Balance,
    BrokerInfo,
    BrokerMode,
    Order,
    OrderRequest,
    OrderSide,
    OrderStatus,
    OrderType,
    Position,
    TradingRules,
)


class BinanceFuturesBroker(BinanceSpotBroker):
    """Binance USDT-M Futures adapter using official /fapi/v1 & /fapi/v2 endpoints."""

    broker_id = "binance_futures"
    display_name = "Binance Futures (USDT-M)"
    category = "Crypto Derivatives"
    supported_modes = [BrokerMode.PAPER, BrokerMode.TESTNET, BrokerMode.LIVE]

    LIVE_BASE_URL = "https://fapi.binance.com"
    TESTNET_BASE_URL = "https://testnet.binancefuture.com"
    API_PREFIX = "/fapi/v1"
    ACCOUNT_PREFIX = "/fapi/v2"

    def __init__(
        self,
        mode: BrokerMode = BrokerMode.TESTNET,
        api_key: str = "",
        api_secret: str = "",
        max_leverage: float = 5.0,
    ) -> None:
        super().__init__(mode=mode, api_key=api_key, api_secret=api_secret)
        self.max_leverage = max_leverage
        self._paper_delegate.supports_short = True
        self._paper_delegate.commission_rate = 0.0004  # 0.04% Futures taker

    async def connect(self) -> bool:
        client = await self._client()
        if self.mode == BrokerMode.PAPER:
            await self._paper_delegate.connect()
            self._connected = True
            self._last_error = None
            return True

        try:
            resp = await client.get(f"{self.base_url}{self.API_PREFIX}/ping")
            resp.raise_for_status()
            if self.has_credentials:
                query = self._sign_params({})
                acct = await client.get(
                    f"{self.base_url}{self.ACCOUNT_PREFIX}/account?{query}",
                    headers={"X-MBX-APIKEY": self.api_key},
                )
                acct.raise_for_status()
            self._connected = True
            self._last_error = None
            return True
        except Exception as exc:
            self._connected = False
            self._last_error = str(exc)
            return False

    async def get_balance(self) -> list[Balance]:
        if self.mode == BrokerMode.PAPER:
            return await self._paper_delegate.get_balance()
        if not self.has_credentials:
            return [Balance(asset="USDT", free=0.0, locked=0.0)]

        client = await self._client()
        query = self._sign_params({})
        resp = await client.get(
            f"{self.base_url}{self.ACCOUNT_PREFIX}/balance?{query}",
            headers={"X-MBX-APIKEY": self.api_key},
        )
        resp.raise_for_status()
        balances: list[Balance] = []
        for item in resp.json():
            available = float(item.get("availableBalance", 0.0))
            total = float(item.get("balance", 0.0))
            locked = max(0.0, total - available)
            if total > 0 or item.get("asset") == "USDT":
                balances.append(Balance(asset=item["asset"], free=available, locked=locked))
        return balances

    async def get_positions(self) -> list[Position]:
        if self.mode == BrokerMode.PAPER:
            positions = await self._paper_delegate.get_positions()
            for p in positions:
                p.broker = self.broker_id
            return positions
        if not self.has_credentials:
            return []

        client = await self._client()
        query = self._sign_params({})
        resp = await client.get(
            f"{self.base_url}{self.ACCOUNT_PREFIX}/positionRisk?{query}",
            headers={"X-MBX-APIKEY": self.api_key},
        )
        resp.raise_for_status()
        positions: list[Position] = []
        for item in resp.json():
            amt = float(item.get("positionAmt", 0.0))
            if amt == 0.0:
                continue
            sym = item["symbol"]
            positions.append(
                Position(
                    id=f"fut-{sym}",
                    broker=self.broker_id,
                    symbol=sym,
                    side=OrderSide.BUY if amt > 0 else OrderSide.SELL,
                    quantity=abs(amt),
                    entry_price=float(item.get("entryPrice", 0.0)),
                    current_price=float(item.get("markPrice", 0.0)),
                    unrealized_pnl=float(item.get("unRealizedProfit", 0.0)),
                )
            )
        return positions

    async def place_order(self, order: OrderRequest) -> Order:
        if self.mode == BrokerMode.PAPER:
            res = await self._paper_delegate.place_order(order)
            res.broker = self.broker_id
            return res
        if not self.has_credentials:
            raise PermissionError("Binance Futures Testnet/Live requires BINANCE_API_KEY and BINANCE_API_SECRET.")

        params: dict[str, Any] = {
            "symbol": order.symbol.upper(),
            "side": order.side.value,
            "type": order.order_type.value,
            "quantity": f"{order.quantity:.6f}".rstrip("0").rstrip("."),
        }
        if order.reduce_only:
            params["reduceOnly"] = "true"
        if order.order_type == OrderType.LIMIT:
            if order.price is None:
                raise ValueError("Limit orders require a price")
            params["timeInForce"] = "GTX" if order.post_only else "GTC"
            params["price"] = str(order.price)

        client = await self._client()
        query = self._sign_params(params)
        resp = await client.post(
            f"{self.base_url}{self.API_PREFIX}/order?{query}",
            headers={"X-MBX-APIKEY": self.api_key},
        )
        resp.raise_for_status()
        data = resp.json()
        return Order(
            id=str(data.get("orderId")),
            broker=self.broker_id,
            symbol=data.get("symbol", order.symbol.upper()),
            side=OrderSide(data.get("side", order.side.value)),
            order_type=OrderType(data.get("type", order.order_type.value)),
            quantity=float(data.get("origQty", order.quantity)),
            filled_quantity=float(data.get("executedQty", order.quantity)),
            price=float(data.get("avgPrice") or data.get("price") or order.price or 0.0),
            status=OrderStatus(data.get("status", "FILLED")),
            commission=0.0,
            commission_asset="USDT",
            raw=data,
        )

    async def cancel_order(self, order_id: str, symbol: Optional[str] = None) -> bool:
        if self.mode == BrokerMode.PAPER:
            return await self._paper_delegate.cancel_order(order_id, symbol=symbol)
        if not self.has_credentials or not symbol:
            return False
        client = await self._client()
        query = self._sign_params({"symbol": symbol.upper(), "orderId": order_id})
        resp = await client.delete(
            f"{self.base_url}{self.API_PREFIX}/order?{query}",
            headers={"X-MBX-APIKEY": self.api_key},
        )
        return resp.status_code == 200

    async def get_trading_rules(self, symbol: str) -> TradingRules:
        sym = symbol.upper()
        if sym in self._rules_cache:
            return self._rules_cache[sym]
        try:
            client = await self._client()
            resp = await client.get(f"{self.base_url}{self.API_PREFIX}/exchangeInfo")
            if resp.status_code == 200:
                rules = self.parse_exchange_info_rules(sym, resp.json(), supports_short=True)
                rules.maker_fee = 0.0002
                rules.taker_fee = 0.0005
                rules.typical_spread_bps = 1.0
                rules.max_leverage = self.max_leverage
                self._rules_cache[sym] = rules
                return rules
        except Exception:
            pass
        return TradingRules(
            symbol=sym,
            min_qty=0.001,
            max_qty=50_000.0,
            step_size=0.001,
            tick_size=0.1,
            min_notional=5.0,
            maker_fee=0.0002,
            taker_fee=0.0005,
            typical_spread_bps=1.0,
            supports_short=True,
            max_leverage=self.max_leverage,
        )

    def get_info(self) -> BrokerInfo:
        info = super().get_info()
        info.supports_short = True
        info.capabilities["short_selling"] = True
        info.fee_profile = {
            "maker_fee": 0.0002,
            "taker_fee": 0.0005,
            "spread_bps": 1.0,
        }
        return info
