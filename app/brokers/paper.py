from __future__ import annotations

import asyncio
import math
import random
import time
import uuid
from datetime import datetime, timezone
from typing import Any, Optional

import httpx

from app.brokers.base import BaseBroker, MarketCallback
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

INTERVAL_TO_MS: dict[str, int] = {
    "1m": 60_000,
    "5m": 300_000,
    "15m": 900_000,
    "30m": 1_800_000,
    "1h": 3_600_000,
    "4h": 14_400_000,
    "1d": 86_400_000,
}

DEFAULT_BASE_PRICES: dict[str, float] = {
    "BTCUSDT": 94500.0,
    "ETHUSDT": 3350.0,
    "SOLUSDT": 195.0,
    "BNBUSDT": 685.0,
    "XAUUSD": 2650.0,
    "EURUSD": 1.0850,
    "GBPUSD": 1.2680,
    "USOIL": 72.5,
}


def generate_synthetic_candles(
    symbol: str,
    interval: str = "1h",
    limit: int = 200,
    seed: Optional[int] = None,
) -> list[Candle]:
    """Generate realistic OHLCV series with trending + mean-reverting waves for offline paper/backtest use."""
    step_ms = INTERVAL_TO_MS.get(interval, 3_600_000)
    now_ms = int(time.time() * 1000)
    start_ms = (now_ms // step_ms) * step_ms - (limit * step_ms)

    base = DEFAULT_BASE_PRICES.get(symbol.upper(), 100.0)
    rng = random.Random(seed if seed is not None else hash(f"{symbol.upper()}:{interval}") & 0xFFFFFFFF)

    # Volatility scaled by asset class
    if symbol.upper() in {"EURUSD", "GBPUSD"}:
        vol = 0.0018
    elif symbol.upper() in {"XAUUSD", "USOIL"}:
        vol = 0.0045
    else:
        vol = 0.0095

    candles: list[Candle] = []
    price = base * 0.96

    for i in range(limit):
        # Mild cyclical drift so crossover & RSI strategies get clear setups
        cycle = math.sin(i / 18.0) * (vol * 0.35) + math.cos(i / 41.0) * (vol * 0.2)
        shock = rng.gauss(0.0, vol)
        open_p = price
        close_p = max(open_p * (1.0 + cycle + shock), base * 0.1)
        wick_up = abs(rng.gauss(0.0, vol * 0.5))
        wick_dn = abs(rng.gauss(0.0, vol * 0.5))
        high_p = max(open_p, close_p) * (1.0 + wick_up)
        low_p = min(open_p, close_p) * (1.0 - wick_dn)
        volume = round(abs(rng.gauss(1200, 450)) + 150, 2)

        precision = 5 if base < 10 else 2
        candles.append(
            Candle(
                timestamp=start_ms + i * step_ms,
                open=round(open_p, precision),
                high=round(high_p, precision),
                low=round(low_p, precision),
                close=round(close_p, precision),
                volume=volume,
            )
        )
        price = close_p

    return candles


class PaperBroker(BaseBroker):
    """Full-featured simulated Paper Trading broker supporting live public market feeds & offline fallback."""

    broker_id = "paper"
    display_name = "Paper Trading Engine"
    category = "Simulated Multi-Asset"
    supported_modes = [BrokerMode.PAPER]

    def __init__(
        self,
        initial_balance: float = 10000.0,
        commission_rate: float = 0.001,
        slippage_bps: float = 2.0,
        supports_short: bool = True,
        use_live_prices: bool = True,
    ) -> None:
        super().__init__(mode=BrokerMode.PAPER)
        self.initial_balance = initial_balance
        self.cash_balance = initial_balance
        self.commission_rate = commission_rate
        self.slippage_bps = slippage_bps
        self.supports_short = supports_short
        self.use_live_prices = use_live_prices

        self._positions: dict[str, Position] = {}
        self._orders: dict[str, Order] = {}
        self._price_cache: dict[str, float] = dict(DEFAULT_BASE_PRICES)
        self._http: Optional[httpx.AsyncClient] = None
        self._stream_tasks: list[asyncio.Task[Any]] = []

    async def connect(self) -> bool:
        if self._http is None:
            self._http = httpx.AsyncClient(timeout=8.0)
        self._connected = True
        self._last_error = None
        return True

    async def disconnect(self) -> None:
        for task in self._stream_tasks:
            task.cancel()
        self._stream_tasks.clear()
        if self._http is not None:
            await self._http.aclose()
            self._http = None
        self._connected = False

    def reset(self, initial_balance: Optional[float] = None) -> None:
        if initial_balance is not None:
            self.initial_balance = initial_balance
        self.cash_balance = self.initial_balance
        self._positions.clear()
        self._orders.clear()

    def export_state(self) -> dict[str, Any]:
        return {
            "initial_balance": self.initial_balance,
            "cash_balance": self.cash_balance,
            "positions": [p.model_dump(mode="json") for p in self._positions.values()],
        }

    def load_state(self, state: dict[str, Any]) -> None:
        if not isinstance(state, dict):
            return
        if "initial_balance" in state:
            self.initial_balance = float(state["initial_balance"])
        if "cash_balance" in state:
            self.cash_balance = float(state["cash_balance"])
        self._positions.clear()
        for raw_pos in state.get("positions", []):
            try:
                pos = Position(**raw_pos)
                self._positions[pos.id] = pos
            except Exception:
                continue

    async def _fetch_live_price(self, symbol: str) -> float:
        sym = symbol.upper()
        if self.use_live_prices and sym.endswith("USDT"):
            try:
                client = self._http or httpx.AsyncClient(timeout=5.0)
                should_close = self._http is None
                try:
                    resp = await client.get(
                        "https://api.binance.com/api/v3/ticker/price",
                        params={"symbol": sym},
                    )
                    if resp.status_code == 200:
                        price = float(resp.json()["price"])
                        self._price_cache[sym] = price
                        return price
                finally:
                    if should_close:
                        await client.aclose()
            except Exception:
                pass
        return self._price_cache.get(sym, DEFAULT_BASE_PRICES.get(sym, 100.0))

    async def get_balance(self) -> list[Balance]:
        locked = sum(
            pos.entry_price * pos.quantity for pos in self._positions.values()
        )
        return [
            Balance(asset="USDT", free=round(self.cash_balance, 2), locked=round(locked, 2))
        ]

    async def get_markets(self) -> list[Market]:
        return [
            Market(symbol="BTCUSDT", base_asset="BTC", quote_asset="USDT", asset_class="crypto", price_precision=2, quantity_precision=5, supports_short=self.supports_short, tradable_24_7=True),
            Market(symbol="ETHUSDT", base_asset="ETH", quote_asset="USDT", asset_class="crypto", price_precision=2, quantity_precision=4, supports_short=self.supports_short, tradable_24_7=True),
            Market(symbol="SOLUSDT", base_asset="SOL", quote_asset="USDT", asset_class="crypto", price_precision=2, quantity_precision=3, supports_short=self.supports_short, tradable_24_7=True),
            Market(symbol="BNBUSDT", base_asset="BNB", quote_asset="USDT", asset_class="crypto", price_precision=2, quantity_precision=3, supports_short=self.supports_short, tradable_24_7=True),
            Market(symbol="XAUUSD", base_asset="XAU", quote_asset="USD", asset_class="commodity", price_precision=2, quantity_precision=2, supports_short=True, tradable_24_7=False),
            Market(symbol="EURUSD", base_asset="EUR", quote_asset="USD", asset_class="forex", price_precision=5, quantity_precision=2, supports_short=True, tradable_24_7=False),
            Market(symbol="USOIL", base_asset="USOIL", quote_asset="USD", asset_class="commodity", price_precision=2, quantity_precision=2, supports_short=True, tradable_24_7=False),
        ]

    async def get_candles(
        self,
        symbol: str,
        interval: str = "1h",
        limit: int = 200,
    ) -> list[Candle]:
        sym = symbol.upper()
        if self.use_live_prices and sym.endswith("USDT"):
            try:
                client = self._http or httpx.AsyncClient(timeout=8.0)
                should_close = self._http is None
                try:
                    resp = await client.get(
                        "https://api.binance.com/api/v3/klines",
                        params={"symbol": sym, "interval": interval, "limit": min(limit, 1000)},
                    )
                    if resp.status_code == 200:
                        data = resp.json()
                        candles = [
                            Candle(
                                timestamp=int(k[0]),
                                open=float(k[1]),
                                high=float(k[2]),
                                low=float(k[3]),
                                close=float(k[4]),
                                volume=float(k[5]),
                            )
                            for k in data
                        ]
                        if candles:
                            self._price_cache[sym] = candles[-1].close
                            return candles
                finally:
                    if should_close:
                        await client.aclose()
            except Exception:
                pass

        candles = generate_synthetic_candles(sym, interval=interval, limit=limit)
        if candles:
            self._price_cache[sym] = candles[-1].close
        return candles

    async def get_positions(self) -> list[Position]:
        updated: list[Position] = []
        for pos in self._positions.values():
            price = await self._fetch_live_price(pos.symbol)
            direction = 1.0 if pos.side == OrderSide.BUY else -1.0
            pos.current_price = price
            pos.unrealized_pnl = round((price - pos.entry_price) * pos.quantity * direction, 4)
            updated.append(pos)
        return updated

    async def place_order(self, order: OrderRequest) -> Order:
        sym = order.symbol.upper()
        market_price = order.price or await self._fetch_live_price(sym)
        slippage_mult = 1.0 + (self.slippage_bps / 10_000.0) if order.side == OrderSide.BUY else 1.0 - (self.slippage_bps / 10_000.0)
        fill_price = round(market_price * slippage_mult, 6)
        notional = fill_price * order.quantity
        commission = round(notional * self.commission_rate, 6)

        # Check if closing an opposing position first
        opposing = next(
            (p for p in self._positions.values() if p.symbol == sym and p.side != order.side),
            None,
        )
        if opposing is not None and order.reduce_only:
            return await self.close_position(opposing.id)

        if order.side == OrderSide.SELL and not self.supports_short and opposing is None:
            raise ValueError("Short selling is disabled on this broker configuration (Spot mode).")

        required_cash = notional + commission
        if required_cash > self.cash_balance:
            raise ValueError(
                f"Insufficient paper balance: need ${required_cash:,.2f}, available ${self.cash_balance:,.2f}"
            )

        self.cash_balance = round(self.cash_balance - required_cash, 6)
        order_id = f"paper-{uuid.uuid4().hex[:10]}"
        pos_id = f"pos-{uuid.uuid4().hex[:8]}"

        self._positions[pos_id] = Position(
            id=pos_id,
            broker=self.broker_id,
            symbol=sym,
            side=order.side,
            quantity=order.quantity,
            entry_price=fill_price,
            current_price=fill_price,
            unrealized_pnl=0.0,
            stop_loss=order.stop_loss,
            take_profit=order.take_profit,
            trailing_stop_pct=order.trailing_stop_pct,
            highest_price=fill_price,
            lowest_price=fill_price,
            opened_at=datetime.now(timezone.utc),
        )

        executed = Order(
            id=order_id,
            broker=self.broker_id,
            symbol=sym,
            side=order.side,
            order_type=order.order_type,
            quantity=order.quantity,
            filled_quantity=order.quantity,
            price=fill_price,
            status=OrderStatus.FILLED,
            commission=commission,
            commission_asset="USDT",
            stop_loss=order.stop_loss,
            take_profit=order.take_profit,
        )
        self._orders[order_id] = executed
        return executed

    async def cancel_order(self, order_id: str, symbol: Optional[str] = None) -> bool:
        existing = self._orders.get(order_id)
        if existing and existing.status == OrderStatus.NEW:
            existing.status = OrderStatus.CANCELED
            return True
        return False

    async def close_position(
        self,
        position_id: str,
        override_price: Optional[float] = None,
        forced_reason: Optional[str] = None,
    ) -> Order:
        pos = self._positions.pop(position_id, None)
        if pos is None:
            raise KeyError(f"Position {position_id} not found")

        close_side = OrderSide.SELL if pos.side == OrderSide.BUY else OrderSide.BUY
        market_price = override_price if override_price is not None else await self._fetch_live_price(pos.symbol)
        slippage_mult = 1.0 - (self.slippage_bps / 10_000.0) if close_side == OrderSide.SELL else 1.0 + (self.slippage_bps / 10_000.0)
        exit_price = round(market_price * slippage_mult, 6)

        direction = 1.0 if pos.side == OrderSide.BUY else -1.0
        pnl = (exit_price - pos.entry_price) * pos.quantity * direction
        exit_notional = exit_price * pos.quantity
        commission = round(exit_notional * self.commission_rate, 6)

        exit_reason = forced_reason or "early"
        if forced_reason is None:
            if pos.take_profit is not None:
                if (pos.side == OrderSide.BUY and exit_price >= pos.take_profit) or (
                    pos.side == OrderSide.SELL and exit_price <= pos.take_profit
                ):
                    exit_reason = "target"
            if pos.stop_loss is not None:
                if (pos.side == OrderSide.BUY and exit_price <= pos.stop_loss) or (
                    pos.side == OrderSide.SELL and exit_price >= pos.stop_loss
                ):
                    exit_reason = "stop"

        hold_seconds = max(
            0.0, (datetime.now(timezone.utc) - pos.opened_at).total_seconds()
        )

        self.cash_balance = round(
            self.cash_balance + (pos.entry_price * pos.quantity) + pnl - commission,
            6,
        )

        order_id = f"paper-close-{uuid.uuid4().hex[:8]}"
        order = Order(
            id=order_id,
            broker=self.broker_id,
            symbol=pos.symbol,
            side=close_side,
            order_type=OrderType.MARKET,
            quantity=pos.quantity,
            filled_quantity=pos.quantity,
            price=exit_price,
            status=OrderStatus.FILLED,
            commission=commission,
            commission_asset="USDT",
            raw={
                "closed_position_id": position_id,
                "original_side": pos.side.value,
                "realized_pnl": round(pnl - commission, 4),
                "exit_reason": exit_reason,
                "hold_seconds": round(hold_seconds, 1),
            },
        )
        self._orders[order_id] = order
        return order

    async def check_sl_tp(self, prices: Optional[dict[str, float]] = None) -> list[Order]:
        """Monitor open positions against SL, TP, and Trailing Stop and auto-close triggered ones."""
        closed_orders: list[Order] = []
        for pos_id in list(self._positions.keys()):
            pos = self._positions.get(pos_id)
            if pos is None:
                continue
            price = (
                prices[pos.symbol.upper()]
                if prices and pos.symbol.upper() in prices
                else await self._fetch_live_price(pos.symbol)
            )
            pos.current_price = price

            if pos.trailing_stop_pct is not None and pos.trailing_stop_pct > 0:
                if pos.side == OrderSide.BUY:
                    pos.highest_price = max(pos.highest_price or pos.entry_price, price)
                    trail_sl = round(pos.highest_price * (1.0 - pos.trailing_stop_pct / 100.0), 6)
                    if pos.stop_loss is None or trail_sl > pos.stop_loss:
                        pos.stop_loss = trail_sl
                else:
                    pos.lowest_price = min(pos.lowest_price or pos.entry_price, price)
                    trail_sl = round(pos.lowest_price * (1.0 + pos.trailing_stop_pct / 100.0), 6)
                    if pos.stop_loss is None or trail_sl < pos.stop_loss:
                        pos.stop_loss = trail_sl

            trigger_reason: Optional[str] = None
            trigger_price: Optional[float] = None
            if pos.side == OrderSide.BUY:
                if pos.stop_loss is not None and price <= pos.stop_loss:
                    trigger_reason = "stop"
                    trigger_price = price
                elif pos.take_profit is not None and price >= pos.take_profit:
                    trigger_reason = "target"
                    trigger_price = price
            else:
                if pos.stop_loss is not None and price >= pos.stop_loss:
                    trigger_reason = "stop"
                    trigger_price = price
                elif pos.take_profit is not None and price <= pos.take_profit:
                    trigger_reason = "target"
                    trigger_price = price

            if trigger_reason is not None:
                order = await self.close_position(
                    pos_id,
                    override_price=trigger_price,
                    forced_reason=trigger_reason,
                )
                closed_orders.append(order)

        return closed_orders

    async def subscribe_market(
        self,
        symbol: str,
        callback: MarketCallback,
        interval: str = "1m",
    ) -> asyncio.Task[Any]:
        async def _poll_loop() -> None:
            while True:
                price = await self._fetch_live_price(symbol)
                # Add tiny tick jitter when using cached price
                jitter = price * random.uniform(-0.0004, 0.0004)
                tick_price = round(price + jitter, 5 if price < 10 else 2)
                self._price_cache[symbol.upper()] = tick_price
                await callback(
                    {
                        "broker": self.broker_id,
                        "symbol": symbol.upper(),
                        "interval": interval,
                        "price": tick_price,
                        "timestamp": int(time.time() * 1000),
                    }
                )
                await asyncio.sleep(2.0)

        task = asyncio.create_task(_poll_loop())
        self._stream_tasks.append(task)
        task.add_done_callback(
            lambda t: self._stream_tasks.remove(t) if t in self._stream_tasks else None
        )
        return task

    async def get_trading_rules(self, symbol: str) -> TradingRules:
        return TradingRules(
            symbol=symbol.upper(),
            min_qty=0.0001,
            max_qty=100_000.0,
            step_size=0.0001,
            tick_size=0.01,
            min_notional=10.0,
            maker_fee=self.commission_rate,
            taker_fee=self.commission_rate,
            typical_spread_bps=self.slippage_bps,
            supports_short=self.supports_short,
            max_leverage=1.0,
        )

    def get_info(self) -> BrokerInfo:
        return BrokerInfo(
            id=self.broker_id,
            name=self.display_name,
            category=self.category,
            supported_modes=[m.value for m in self.supported_modes],
            active_mode=self.mode.value,
            connected=self._connected,
            sandbox=True,
            supports_short=self.supports_short,
            has_credentials=True,
            last_error=self._last_error,
            capabilities={
                "rest_api": True,
                "websocket": True,
                "historical_candles": True,
                "short_selling": self.supports_short,
                "testnet_demo": True,
            },
            fee_profile={
                "maker_fee": self.commission_rate,
                "taker_fee": self.commission_rate,
                "spread_bps": self.slippage_bps,
            },
        )
