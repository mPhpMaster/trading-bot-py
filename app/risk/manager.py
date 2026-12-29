from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

from app.models import OrderRequest, Position, TradingRules


@dataclass
class RiskConfig:
    risk_per_trade_pct: float = 1.0  # Risk 1% of equity per trade
    max_position_pct: float = 25.0   # Cap single trade notional to 25% of equity
    max_open_positions: int = 5
    max_daily_drawdown_pct: float = 5.0


class RiskManager:
    """Validates orders and computes risk-adjusted position sizing."""

    def __init__(self, config: RiskConfig | None = None) -> None:
        self.config = config or RiskConfig()

    def calculate_position_size(
        self,
        equity: float,
        entry_price: float,
        stop_loss: Optional[float],
        rules: TradingRules,
    ) -> float:
        if equity <= 0 or entry_price <= 0:
            return 0.0

        max_notional = equity * (self.config.max_position_pct / 100.0)

        if stop_loss is not None and abs(entry_price - stop_loss) > 0:
            risk_amount = equity * (self.config.risk_per_trade_pct / 100.0)
            stop_distance = abs(entry_price - stop_loss)
            raw_qty = risk_amount / stop_distance
        else:
            raw_qty = max_notional / entry_price

        # Enforce max notional cap
        capped_qty = min(raw_qty, max_notional / entry_price)
        # Snap to step size
        if rules.step_size > 0:
            steps = int(capped_qty / rules.step_size)
            capped_qty = round(steps * rules.step_size, 8)

        if capped_qty < rules.min_qty or (capped_qty * entry_price) < rules.min_notional:
            return 0.0
        return min(capped_qty, rules.max_qty)

    def validate_order(
        self,
        order: OrderRequest,
        equity: float,
        open_positions: list[Position],
        rules: TradingRules,
        daily_realized_pnl: float = 0.0,
    ) -> tuple[bool, str]:
        if len(open_positions) >= self.config.max_open_positions:
            return False, f"Max open positions ({self.config.max_open_positions}) reached."

        if equity > 0 and daily_realized_pnl < -(equity * self.config.max_daily_drawdown_pct / 100.0):
            return False, f"Daily drawdown limit ({self.config.max_daily_drawdown_pct}%) exceeded."

        if order.side.value == "SELL" and not rules.supports_short and not order.reduce_only:
            return False, "Broker/market does not allow native short selling (Spot mode)."

        if order.quantity < rules.min_qty:
            return False, f"Order quantity {order.quantity} below minimum {rules.min_qty}."

        if order.price is not None and (order.quantity * order.price) < rules.min_notional:
            return False, f"Order notional below minimum ${rules.min_notional}."

        return True, "OK"


def estimate_trading_costs(
    trade_value_usd: float,
    commission_pct: float,
    trades_per_day: int,
    spread_bps: float = 0.0,
    days: int = 30,
) -> dict[str, float]:
    """Calculate round-trip commission + optional spread impact over N days."""
    # Round-trip = entry + exit (2x per completed trade)
    commission_per_trade = trade_value_usd * (commission_pct / 100.0) * 2.0
    spread_per_trade = trade_value_usd * (spread_bps / 10_000.0)
    total_per_trade = commission_per_trade + spread_per_trade
    daily_cost = total_per_trade * trades_per_day
    period_cost = daily_cost * days
    return {
        "trade_value_usd": round(trade_value_usd, 2),
        "commission_per_trade": round(commission_per_trade, 4),
        "spread_per_trade": round(spread_per_trade, 4),
        "total_per_trade": round(total_per_trade, 4),
        "daily_cost": round(daily_cost, 2),
        "period_cost": round(period_cost, 2),
        "days": days,
    }
