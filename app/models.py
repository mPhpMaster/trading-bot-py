from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Optional
from pydantic import BaseModel, Field


class BrokerName(str, Enum):
    PAPER = "paper"
    BINANCE = "binance"
    BINANCE_FUTURES = "binance_futures"
    EXNESS = "exness"
    EXNESS_MT5 = "exness_mt5"
    CAPITAL = "capital"


class BrokerMode(str, Enum):
    PAPER = "paper"
    TESTNET = "testnet"
    DEMO = "demo"
    LIVE = "live"


class OrderSide(str, Enum):
    BUY = "BUY"
    SELL = "SELL"


class OrderType(str, Enum):
    MARKET = "MARKET"
    LIMIT = "LIMIT"
    STOP_LOSS = "STOP_LOSS"
    TAKE_PROFIT = "TAKE_PROFIT"


class OrderStatus(str, Enum):
    NEW = "NEW"
    FILLED = "FILLED"
    PARTIALLY_FILLED = "PARTIALLY_FILLED"
    CANCELED = "CANCELED"
    REJECTED = "REJECTED"


class SignalAction(str, Enum):
    BUY = "BUY"
    SELL = "SELL"
    CLOSE = "CLOSE"
    HOLD = "HOLD"


class Balance(BaseModel):
    asset: str
    free: float
    locked: float = 0.0

    @property
    def total(self) -> float:
        return self.free + self.locked


class Market(BaseModel):
    symbol: str
    base_asset: str
    quote_asset: str
    asset_class: str = "crypto"  # crypto | forex | commodity | index | stock
    price_precision: int = 2
    quantity_precision: int = 6
    min_qty: float = 0.0001
    min_notional: float = 10.0
    supports_short: bool = False
    tradable_24_7: bool = True


class TradingRules(BaseModel):
    symbol: str
    min_qty: float = 0.0001
    max_qty: float = 1_000_000.0
    step_size: float = 0.0001
    tick_size: float = 0.01
    min_notional: float = 10.0
    maker_fee: float = 0.001
    taker_fee: float = 0.001
    typical_spread_bps: float = 2.0
    supports_short: bool = False
    max_leverage: float = 1.0


class Candle(BaseModel):
    timestamp: int  # Unix milliseconds
    open: float
    high: float
    low: float
    close: float
    volume: float = 0.0


class Position(BaseModel):
    id: str
    broker: str
    symbol: str
    side: OrderSide
    quantity: float
    entry_price: float
    current_price: float
    unrealized_pnl: float = 0.0
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None
    trailing_stop_pct: Optional[float] = None
    highest_price: Optional[float] = None
    lowest_price: Optional[float] = None
    opened_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class OrderRequest(BaseModel):
    symbol: str
    side: OrderSide
    order_type: OrderType = OrderType.MARKET
    quantity: float = Field(..., gt=0)
    price: Optional[float] = None
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None
    trailing_stop_pct: Optional[float] = Field(default=None, gt=0, le=50.0)
    post_only: bool = False
    reduce_only: bool = False


class Order(BaseModel):
    id: str
    broker: str
    symbol: str
    side: OrderSide
    order_type: OrderType
    quantity: float
    filled_quantity: float = 0.0
    price: float
    status: OrderStatus = OrderStatus.FILLED
    commission: float = 0.0
    commission_asset: str = "USDT"
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    raw: dict[str, Any] = Field(default_factory=dict)


class BrokerInfo(BaseModel):
    id: str
    name: str
    category: str
    supported_modes: list[str]
    active_mode: str
    connected: bool
    sandbox: bool = True
    supports_short: bool = False
    has_credentials: bool = False
    last_error: Optional[str] = None
    capabilities: dict[str, bool] = Field(default_factory=dict)
    fee_profile: dict[str, float] = Field(default_factory=dict)


class Signal(BaseModel):
    action: SignalAction
    symbol: str
    price: float
    confidence: float = 1.0
    reason: str = ""
    stop_loss: Optional[float] = None
    take_profit: Optional[float] = None
    metadata: dict[str, Any] = Field(default_factory=dict)
