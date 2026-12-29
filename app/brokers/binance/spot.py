from __future__ import annotations

from decimal import Decimal, ROUND_DOWN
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
                if acct.status_code >= 400:
                    raise ValueError(self._extract_binance_error(acct))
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
        priority = {"USDT": 0, "USDC": 1, "BTC": 2, "ETH": 3, "BNB": 4, "SOL": 5, "XRP": 6, "ADA": 7}
        balances: list[Balance] = []
        for item in data.get("balances", []):
            asset = str(item.get("asset", ""))
            # Ignore non-ASCII or numeric-only Binance Testnet junk tokens
            if not asset.isascii() or not asset.isalpha():
                continue
            free = float(item.get("free", 0))
            locked = float(item.get("locked", 0))
            if free > 0 or locked > 0 or asset == "USDT":
                balances.append(Balance(asset=asset, free=free, locked=locked))
        balances.sort(key=lambda b: (priority.get(b.asset, 99), b.asset))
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
        # In Spot trading, non-zero tracked base asset balances represent long holdings
        balances = await self.get_balance()
        tracked_assets = {"BTC", "ETH", "BNB", "SOL", "XRP", "ADA", "DOGE", "LINK", "AVAX", "TRX"}
        positions: list[Position] = []
        for bal in balances:
            if bal.asset in {"USDT", "USDC", "BUSD"} or bal.total <= 0:
                continue
            if self.mode == BrokerMode.TESTNET and bal.asset not in tracked_assets:
                continue
            symbol = f"{bal.asset}USDT"
            price = await self._get_ticker_price(symbol)
            if price <= 0:
                continue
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

    @staticmethod
    def snap_to_step(value: float, step: float) -> str:
        """Floor value cleanly to Binance stepSize/tickSize without float drift."""
        d_val = Decimal(str(value))
        d_step = Decimal(str(step)) if step and step > 0 else Decimal("0.000001")
        snapped = (d_val / d_step).to_integral_value(rounding=ROUND_DOWN) * d_step
        text = format(snapped.normalize(), "f")
        if "." in text:
            text = text.rstrip("0").rstrip(".")
        return text or "0"

    @staticmethod
    def _extract_binance_error(resp: httpx.Response) -> str:
        try:
            payload = resp.json()
            if isinstance(payload, dict) and "msg" in payload:
                code = payload.get("code", resp.status_code)
                return f"Binance error ({code}): {payload['msg']}"
        except Exception:
            pass
        return f"Binance HTTP {resp.status_code}: {resp.text[:220]}"

    def build_oco_params(
        self,
        symbol: str,
        side: OrderSide,
        quantity: float,
        take_profit: float,
        stop_loss: float,
        rules: TradingRules,
        stop_limit_price: Optional[float] = None,
    ) -> dict[str, Any]:
        """Build Binance Spot API v3 POST /api/v3/orderList/oco payload."""
        qty_str = self.snap_to_step(quantity, rules.step_size)
        if float(qty_str) < rules.min_qty:
            raise ValueError(
                f"OCO quantity {qty_str} is below Binance minQty {rules.min_qty} for {symbol.upper()}."
            )

        tp_str = self.snap_to_step(take_profit, rules.tick_size)
        sl_stop_str = self.snap_to_step(stop_loss, rules.tick_size)

        if side == OrderSide.SELL:
            # Exiting a LONG: TP sits ABOVE market (LIMIT_MAKER), SL sits BELOW market (STOP_LOSS_LIMIT)
            if float(tp_str) <= float(sl_stop_str):
                raise ValueError("For Spot SELL OCO, take_profit must be strictly greater than stop_loss.")
            raw_limit = stop_limit_price if stop_limit_price is not None else stop_loss * 0.998
            sl_limit_str = self.snap_to_step(min(raw_limit, stop_loss), rules.tick_size)
            return {
                "symbol": symbol.upper(),
                "side": "SELL",
                "quantity": qty_str,
                "aboveType": "LIMIT_MAKER",
                "abovePrice": tp_str,
                "belowType": "STOP_LOSS_LIMIT",
                "belowStopPrice": sl_stop_str,
                "belowPrice": sl_limit_str,
                "belowTimeInForce": "GTC",
            }
        else:
            # Exiting a SHORT (rare in Spot, supported for completeness): SL above, TP below
            if float(sl_stop_str) <= float(tp_str):
                raise ValueError("For BUY OCO, stop_loss must be strictly greater than take_profit.")
            raw_limit = stop_limit_price if stop_limit_price is not None else stop_loss * 1.002
            sl_limit_str = self.snap_to_step(max(raw_limit, stop_loss), rules.tick_size)
            return {
                "symbol": symbol.upper(),
                "side": "BUY",
                "quantity": qty_str,
                "aboveType": "STOP_LOSS_LIMIT",
                "aboveStopPrice": sl_stop_str,
                "abovePrice": sl_limit_str,
                "aboveTimeInForce": "GTC",
                "belowType": "LIMIT_MAKER",
                "belowPrice": tp_str,
            }

    async def place_oco_order(
        self,
        symbol: str,
        side: OrderSide,
        quantity: float,
        take_profit: float,
        stop_loss: float,
        stop_limit_price: Optional[float] = None,
    ) -> dict[str, Any]:
        """Place a native Binance Spot OCO order (POST /api/v3/orderList/oco) or attach SL/TP in PAPER mode."""
        sym = symbol.upper()
        if self.mode == BrokerMode.PAPER:
            positions = await self._paper_delegate.get_positions()
            attached = False
            for p in positions:
                if p.symbol.upper() == sym:
                    p.stop_loss = stop_loss
                    p.take_profit = take_profit
                    attached = True
            return {
                "mode": "paper",
                "symbol": sym,
                "side": side.value,
                "quantity": quantity,
                "take_profit": take_profit,
                "stop_loss": stop_loss,
                "attached_to_paper_position": attached,
            }

        if not self.has_credentials:
            raise PermissionError(
                "Binance OCO orders require BINANCE_API_KEY and BINANCE_API_SECRET."
            )

        rules = await self.get_trading_rules(sym)
        params = self.build_oco_params(
            symbol=sym,
            side=side,
            quantity=quantity,
            take_profit=take_profit,
            stop_loss=stop_loss,
            rules=rules,
            stop_limit_price=stop_limit_price,
        )
        client = await self._client()
        query = self._sign_params(params)
        resp = await client.post(
            f"{self.base_url}{self.API_PREFIX}/orderList/oco?{query}",
            headers={"X-MBX-APIKEY": self.api_key},
        )
        if resp.status_code >= 400:
            raise ValueError(self._extract_binance_error(resp))
        return resp.json()

    async def place_order(self, order: OrderRequest) -> Order:
        if self.mode == BrokerMode.PAPER:
            result = await self._paper_delegate.place_order(order)
            result.broker = self.broker_id
            return result

        if not self.has_credentials:
            raise PermissionError(
                "Binance Testnet/Live order placement requires BINANCE_API_KEY and BINANCE_API_SECRET."
            )

        sym = order.symbol.upper()
        rules = await self.get_trading_rules(sym)
        qty_str = self.snap_to_step(order.quantity, rules.step_size)
        snapped_qty = float(qty_str)
        if snapped_qty < rules.min_qty:
            raise ValueError(
                f"Order quantity {qty_str} is below Binance minQty {rules.min_qty} for {sym}."
            )

        params: dict[str, Any] = {
            "symbol": sym,
            "side": order.side.value,
            "type": order.order_type.value,
            "quantity": qty_str,
        }
        if order.order_type == OrderType.LIMIT:
            if order.price is None:
                raise ValueError("Limit orders require a price")
            if order.post_only:
                params["type"] = "LIMIT_MAKER"
            else:
                params["timeInForce"] = "GTC"
            params["price"] = self.snap_to_step(order.price, rules.tick_size)

        client = await self._client()
        query = self._sign_params(params)
        resp = await client.post(
            f"{self.base_url}{self.API_PREFIX}/order?{query}",
            headers={"X-MBX-APIKEY": self.api_key},
        )
        if resp.status_code >= 400:
            raise ValueError(self._extract_binance_error(resp))
        data = resp.json()

        fills = data.get("fills", [])
        avg_price = (
            float(fills[0]["price"])
            if fills
            else float(data.get("price") or await self._get_ticker_price(sym))
        )
        commission = sum(float(f.get("commission", 0)) for f in fills)
        commission_asset = fills[0].get("commissionAsset", "USDT") if fills else "USDT"
        executed_qty = float(data.get("executedQty", snapped_qty) or snapped_qty)
        order_status = OrderStatus(data.get("status", "FILLED"))

        # Automatically place server-side Binance Spot OCO (SL + TP) for filled BUY entries!
        if (
            order.side == OrderSide.BUY
            and order.stop_loss is not None
            and order.take_profit is not None
            and order_status == OrderStatus.FILLED
            and executed_qty > 0
        ):
            base_asset = sym.replace("USDT", "").replace("USDC", "").replace("BUSD", "")
            net_qty = executed_qty
            if commission_asset.upper() == base_asset.upper() and commission > 0:
                net_qty = max(0.0, executed_qty - commission)
            try:
                oco_resp = await self.place_oco_order(
                    symbol=sym,
                    side=OrderSide.SELL,
                    quantity=net_qty,
                    take_profit=order.take_profit,
                    stop_loss=order.stop_loss,
                )
                data["oco_order_list_id"] = oco_resp.get("orderListId")
                data["oco_status"] = oco_resp.get("listOrderStatus", "EXECUTING")
                data["oco_raw"] = oco_resp
            except Exception as oco_exc:
                data["oco_warning"] = str(oco_exc)

        return Order(
            id=str(data.get("orderId")),
            broker=self.broker_id,
            symbol=data.get("symbol", sym),
            side=OrderSide(data.get("side", order.side.value)),
            order_type=OrderType(data.get("type", order.order_type.value)),
            quantity=float(data.get("origQty", snapped_qty)),
            filled_quantity=executed_qty,
            price=avg_price,
            status=order_status,
            commission=commission,
            commission_asset=commission_asset,
            stop_loss=order.stop_loss,
            take_profit=order.take_profit,
            raw=data,
        )

    async def verify_connection(self, symbol: str = "BTCUSDT") -> dict[str, Any]:
        """Run full Binance Spot diagnostic including signed /api/v3/order/test dry-run."""
        sym = symbol.upper()
        if not sym.endswith(("USDT", "USDC", "BUSD", "BTC", "ETH")):
            sym = "BTCUSDT"
        report = await super().verify_connection(symbol=sym)
        checks: list[dict[str, Any]] = report["checks"]

        if self.mode == BrokerMode.PAPER:
            checks.append(
                {
                    "id": "order_dry_run",
                    "ok": True,
                    "detail": "PAPER mode active — local simulated execution & SL/TP watcher ready.",
                }
            )
            checks.append(
                {
                    "id": "oco_ready",
                    "ok": True,
                    "detail": "Switch to TESTNET + add keys from testnet.binance.vision to test server-side OCO.",
                }
            )
            report["overall_ok"] = all(c["ok"] for c in checks)
            return report

        if not self.has_credentials:
            checks.append(
                {
                    "id": "order_dry_run",
                    "ok": False,
                    "detail": "Missing API Key/Secret — add Testnet keys from testnet.binance.vision to verify signed orders.",
                }
            )
            report["overall_ok"] = False
            return report

        # Signed dry-run against POST /api/v3/order/test (zero balance spent!)
        try:
            rules = await self.get_trading_rules(sym)
            ticker_px = await self._get_ticker_price(sym) or 50000.0
            test_qty_raw = max(rules.min_qty * 2, (rules.min_notional * 1.25) / ticker_px)
            qty_str = self.snap_to_step(test_qty_raw, rules.step_size)
            query = self._sign_params(
                {
                    "symbol": sym,
                    "side": "BUY",
                    "type": "MARKET",
                    "quantity": qty_str,
                }
            )
            client = await self._client()
            resp = await client.post(
                f"{self.base_url}{self.API_PREFIX}/order/test?{query}",
                headers={"X-MBX-APIKEY": self.api_key},
            )
            if resp.status_code == 200:
                checks.append(
                    {
                        "id": "order_dry_run",
                        "ok": True,
                        "detail": f"Signed /api/v3/order/test PASSED for {qty_str} {sym} (LOT_SIZE & HMAC verified).",
                    }
                )
                checks.append(
                    {
                        "id": "oco_ready",
                        "ok": True,
                        "detail": "Server-side OCO (/api/v3/orderList/oco) auto-attaches when BUY orders include SL + TP.",
                    }
                )
            else:
                checks.append(
                    {
                        "id": "order_dry_run",
                        "ok": False,
                        "detail": self._extract_binance_error(resp),
                    }
                )
        except Exception as exc:
            checks.append({"id": "order_dry_run", "ok": False, "detail": str(exc)})

        report["overall_ok"] = all(c["ok"] for c in checks)
        return report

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
