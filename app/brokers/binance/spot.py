from __future__ import annotations

import hashlib
import hmac
import time
from typing import Any, Optional
from urllib.parse import urlencode

import httpx

from app.brokers.base import BaseBroker, MarketCallback
from app.brokers.binance.websocket import BinanceWebSocket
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


class BinanceSpotBroker(BaseBroker):
    """Binance Spot & Testnet adapter.

    - Public market data (klines, exchangeInfo, prices) works with ZERO API keys.
    - Private endpoints (balances, orders) use HMAC-SHA256 signing against Testnet or Live.
    - In PAPER mode, market data is fetched live from Binance while execution routes through a Paper simulator.
    """

    broker_id = "binance"
    display_name = "Binance"
    category = "Crypto Exchange"
    supported_modes = [BrokerMode.PAPER, BrokerMode.TESTNET, BrokerMode.LIVE]

    LIVE_BASE_URL = "https://api.binance.com"
    TESTNET_BASE_URL = "https://testnet.binance.vision"
    API_PREFIX = "/api/v3"

    def __init__(
        self,
        mode: BrokerMode = BrokerMode.TESTNET,
        api_key: str = "",
        api_secret: str = "",
    ) -> None:
        super().__init__(mode=mode)
        self.api_key = api_key
        self.api_secret = api_secret
        self._http: Optional[httpx.AsyncClient] = None
        self._ws = BinanceWebSocket(testnet=(mode != BrokerMode.LIVE))
        self._rules_cache: dict[str, TradingRules] = {}
        self._paper_delegate = PaperBroker(
            initial_balance=10000.0,
            commission_rate=0.001,
            slippage_bps=1.5,
            supports_short=False,
            use_live_prices=True,
        )

    @property
    def base_url(self) -> str:
        return self.LIVE_BASE_URL if self.mode == BrokerMode.LIVE else self.TESTNET_BASE_URL

    @property
    def has_credentials(self) -> bool:
        return bool(self.api_key.strip() and self.api_secret.strip())

    def configure(self, **kwargs: Any) -> None:
        super().configure(**kwargs)
        if "api_key" in kwargs:
            self.api_key = str(kwargs["api_key"] or "")
        if "api_secret" in kwargs:
            self.api_secret = str(kwargs["api_secret"] or "")
        self._ws.testnet = self.mode != BrokerMode.LIVE

    def _sign_params(self, params: dict[str, Any]) -> str:
        signed = dict(params)
        signed["timestamp"] = int(time.time() * 1000)
        query = urlencode(signed)
        signature = hmac.new(
            self.api_secret.encode("utf-8"),
            query.encode("utf-8"),
            hashlib.sha256,
        ).hexdigest()
        return f"{query}&signature={signature}"

    async def _client(self) -> httpx.AsyncClient:
        if self._http is None:
            self._http = httpx.AsyncClient(timeout=10.0)
        return self._http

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
                    f"{self.base_url}{self.API_PREFIX}/account?{query}",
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

    async def disconnect(self) -> None:
        await self._ws.close_all()
        await self._paper_delegate.disconnect()
        if self._http is not None:
            await self._http.aclose()
            self._http = None
        self._connected = False

    async def get_balance(self) -> list[Balance]:
        if self.mode == BrokerMode.PAPER:
            return await self._paper_delegate.get_balance()

        if not self.has_credentials:
            return [Balance(asset="USDT", free=0.0, locked=0.0)]

        client = await self._client()
        query = self._sign_params({})
        resp = await client.get(
            f"{self.base_url}/api/v3/account?{query}",
            headers={"X-MBX-APIKEY": self.api_key},
        )
        resp.raise_for_status()
        data = resp.json()
        balances: list[Balance] = []
        for item in data.get("balances", []):
            free = float(item.get("free", 0))
            locked = float(item.get("locked", 0))
            if free > 0 or locked > 0 or item.get("asset") == "USDT":
                balances.append(Balance(asset=item["asset"], free=free, locked=locked))
        return balances

    async def get_markets(self) -> list[Market]:
        try:
            client = await self._client()
            resp = await client.get(
                f"{self.base_url}/api/v3/exchangeInfo",
                params={"symbols": '["BTCUSDT","ETHUSDT","SOLUSDT","BNBUSDT","XRPUSDT","ADAUSDT"]'},
            )
            if resp.status_code == 200:
                markets: list[Market] = []
                for sym in resp.json().get("symbols", []):
                    min_qty = 0.0001
                    min_notional = 10.0
                    for f in sym.get("filters", []):
                        if f.get("filterType") == "LOT_SIZE":
                            min_qty = float(f.get("minQty", min_qty))
                        elif f.get("filterType") in {"NOTIONAL", "MIN_NOTIONAL"}:
                            min_notional = float(f.get("minNotional", min_notional))
                    markets.append(
                        Market(
                            symbol=sym["symbol"],
                            base_asset=sym["baseAsset"],
                            quote_asset=sym["quoteAsset"],
                            asset_class="crypto",
                            price_precision=int(sym.get("quotePrecision", 2)),
                            quantity_precision=int(sym.get("baseAssetPrecision", 6)),
                            min_qty=min_qty,
                            min_notional=min_notional,
                            supports_short=False,
                            tradable_24_7=True,
                        )
                    )
                if markets:
                    return markets
        except Exception:
            pass

        return [
            Market(symbol="BTCUSDT", base_asset="BTC", quote_asset="USDT", asset_class="crypto", supports_short=False, tradable_24_7=True),
            Market(symbol="ETHUSDT", base_asset="ETH", quote_asset="USDT", asset_class="crypto", supports_short=False, tradable_24_7=True),
            Market(symbol="SOLUSDT", base_asset="SOL", quote_asset="USDT", asset_class="crypto", supports_short=False, tradable_24_7=True),
            Market(symbol="BNBUSDT", base_asset="BNB", quote_asset="USDT", asset_class="crypto", supports_short=False, tradable_24_7=True),
        ]

    async def get_candles(
        self,
        symbol: str,
        interval: str = "1h",
        limit: int = 200,
    ) -> list[Candle]:
        client = await self._client()
        try:
            resp = await client.get(
                f"{self.base_url}{self.API_PREFIX}/klines",
                params={"symbol": symbol.upper(), "interval": interval, "limit": min(limit, 1000)},
            )
            resp.raise_for_status()
            return [
                Candle(
                    timestamp=int(k[0]),
                    open=float(k[1]),
                    high=float(k[2]),
                    low=float(k[3]),
                    close=float(k[4]),
                    volume=float(k[5]),
                )
                for k in resp.json()
            ]
        except Exception:
            # Fallback to paper generator if offline
            return await self._paper_delegate.get_candles(symbol, interval=interval, limit=limit)

    async def get_positions(self) -> list[Position]:
        if self.mode == BrokerMode.PAPER:
            positions = await self._paper_delegate.get_positions()
            for p in positions:
                p.broker = self.broker_id
            return positions
        # In Spot trading, non-zero base asset balances represent long holdings
        balances = await self.get_balance()
        positions: list[Position] = []
        for bal in balances:
            if bal.asset in {"USDT", "USDC", "BUSD"} or bal.total <= 0:
                continue
            symbol = f"{bal.asset}USDT"
            price = await self._get_ticker_price(symbol)
            positions.append(
                Position(
                    id=f"spot-{symbol}",
                    broker=self.broker_id,
                    symbol=symbol,
                    side=OrderSide.BUY,
                    quantity=bal.total,
                    entry_price=price,
                    current_price=price,
                    unrealized_pnl=0.0,
                )
            )
        return positions

    async def _get_ticker_price(self, symbol: str) -> float:
        try:
            client = await self._client()
            resp = await client.get(
                f"{self.base_url}/api/v3/ticker/price",
                params={"symbol": symbol.upper()},
            )
            if resp.status_code == 200:
                return float(resp.json()["price"])
        except Exception:
            pass
        return 0.0

    async def place_order(self, order: OrderRequest) -> Order:
        if self.mode == BrokerMode.PAPER:
            result = await self._paper_delegate.place_order(order)
            result.broker = self.broker_id
            return result

        if not self.has_credentials:
            raise PermissionError(
                "Binance Testnet/Live order placement requires BINANCE_API_KEY and BINANCE_API_SECRET."
            )

        params: dict[str, Any] = {
            "symbol": order.symbol.upper(),
            "side": order.side.value,
            "type": order.order_type.value,
            "quantity": f"{order.quantity:.6f}".rstrip("0").rstrip("."),
        }
        if order.order_type == OrderType.LIMIT:
            if order.price is None:
                raise ValueError("Limit orders require a price")
            if order.post_only:
                params["type"] = "LIMIT_MAKER"
            else:
                params["timeInForce"] = "GTC"
            params["price"] = str(order.price)

        client = await self._client()
        query = self._sign_params(params)
        resp = await client.post(
            f"{self.base_url}{self.API_PREFIX}/order?{query}",
            headers={"X-MBX-APIKEY": self.api_key},
        )
        resp.raise_for_status()
        data = resp.json()

        fills = data.get("fills", [])
        avg_price = (
            float(fills[0]["price"])
            if fills
            else float(data.get("price") or await self._get_ticker_price(order.symbol))
        )
        commission = sum(float(f.get("commission", 0)) for f in fills)
        commission_asset = fills[0].get("commissionAsset", "USDT") if fills else "USDT"

        return Order(
            id=str(data.get("orderId")),
            broker=self.broker_id,
            symbol=data.get("symbol", order.symbol.upper()),
            side=OrderSide(data.get("side", order.side.value)),
            order_type=OrderType(data.get("type", order.order_type.value)),
            quantity=float(data.get("origQty", order.quantity)),
            filled_quantity=float(data.get("executedQty", order.quantity)),
            price=avg_price,
            status=OrderStatus(data.get("status", "FILLED")),
            commission=commission,
            commission_asset=commission_asset,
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
            f"{self.base_url}/api/v3/order?{query}",
            headers={"X-MBX-APIKEY": self.api_key},
        )
        return resp.status_code == 200

    async def close_position(self, position_id: str) -> Order:
        if self.mode == BrokerMode.PAPER:
            order = await self._paper_delegate.close_position(position_id)
            order.broker = self.broker_id
            return order

        positions = await self.get_positions()
        target = next((p for p in positions if p.id == position_id), None)
        if target is None:
            raise KeyError(f"Spot holding {position_id} not found")
        return await self.place_order(
            OrderRequest(
                symbol=target.symbol,
                side=OrderSide.SELL,
                order_type=OrderType.MARKET,
                quantity=target.quantity,
                reduce_only=True,
            )
        )

    async def subscribe_market(
        self,
        symbol: str,
        callback: MarketCallback,
        interval: str = "1m",
    ) -> Any:
        if self.mode == BrokerMode.PAPER:
            return await self._paper_delegate.subscribe_market(symbol, callback, interval=interval)
        return await self._ws.subscribe_kline(symbol=symbol, interval=interval, callback=callback)

    @staticmethod
    def parse_exchange_info_rules(symbol: str, payload: dict[str, Any], supports_short: bool = False) -> TradingRules:
        sym_upper = symbol.upper()
        symbols = payload.get("symbols", [])
        target = next((s for s in symbols if str(s.get("symbol", "")).upper() == sym_upper), None)
        if target is None:
            return TradingRules(
                symbol=sym_upper,
                maker_fee=0.001,
                taker_fee=0.001,
                typical_spread_bps=1.5,
                supports_short=supports_short,
            )

        min_qty = 0.0001
        max_qty = 100_000.0
        step_size = 0.0001
        tick_size = 0.01
        min_notional = 10.0

        for flt in target.get("filters", []):
            ftype = flt.get("filterType")
            if ftype == "LOT_SIZE":
                min_qty = float(flt.get("minQty", min_qty))
                max_qty = float(flt.get("maxQty", max_qty))
                step_size = float(flt.get("stepSize", step_size))
            elif ftype == "PRICE_FILTER":
                tick_size = float(flt.get("tickSize", tick_size))
            elif ftype in {"NOTIONAL", "MIN_NOTIONAL"}:
                min_notional = float(flt.get("minNotional") or flt.get("notional") or min_notional)

        return TradingRules(
            symbol=sym_upper,
            min_qty=min_qty,
            max_qty=max_qty,
            step_size=step_size,
            tick_size=tick_size,
            min_notional=min_notional,
            maker_fee=0.001,
            taker_fee=0.001,
            typical_spread_bps=1.5,
            supports_short=supports_short,
            max_leverage=1.0,
        )

    async def get_trading_rules(self, symbol: str) -> TradingRules:
        sym = symbol.upper()
        if sym in self._rules_cache:
            return self._rules_cache[sym]
        default_rules = TradingRules(
            symbol=sym,
            min_qty=0.0001,
            max_qty=100_000.0,
            step_size=0.0001,
            tick_size=0.01,
            min_notional=10.0,
            maker_fee=0.001,
            taker_fee=0.001,
            typical_spread_bps=1.5,
            supports_short=False,
            max_leverage=1.0,
        )
        # Only query Binance exchangeInfo for Binance-quoted crypto symbols
        if sym.endswith(("USDT", "USDC", "BUSD", "BTC", "ETH")):
            try:
                client = await self._client()
                resp = await client.get(
                    f"{self.base_url}{self.API_PREFIX}/exchangeInfo",
                    params={"symbol": sym},
                    timeout=3.0,
                )
                if resp.status_code == 200:
                    rules = self.parse_exchange_info_rules(sym, resp.json(), supports_short=False)
                    self._rules_cache[sym] = rules
                    return rules
            except Exception:
                pass
        self._rules_cache[sym] = default_rules
        return default_rules

    def get_info(self) -> BrokerInfo:
        return BrokerInfo(
            id=self.broker_id,
            name=self.display_name,
            category=self.category,
            supported_modes=[m.value for m in self.supported_modes],
            active_mode=self.mode.value,
            connected=self._connected,
            sandbox=self.mode != BrokerMode.LIVE,
            supports_short=False,
            has_credentials=self.has_credentials,
            last_error=self._last_error,
            capabilities={
                "rest_api": True,
                "websocket": True,
                "historical_candles": True,
                "short_selling": False,
                "testnet_demo": True,
                "oco_orders": True,
            },
            fee_profile={
                "maker_fee": 0.001,
                "taker_fee": 0.001,
                "spread_bps": 1.5,
            },
        )
