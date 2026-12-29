from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any, Optional

from app.models import Candle, SignalAction, TradingRules
from app.risk.manager import RiskConfig, RiskManager
from app.strategies.base import BaseStrategy


@dataclass
class BacktestTrade:
    side: str
    entry_time: int
    exit_time: int
    entry_price: float
    exit_price: float
    quantity: float
    gross_pnl: float
    fees: float
    net_pnl: float
    exit_reason: str


@dataclass
class BacktestResult:
    broker_id: str
    strategy_id: str
    symbol: str
    interval: str
    initial_capital: float
    final_equity: float
    net_profit: float
    return_pct: float
    total_fees: float
    total_trades: int
    winning_trades: int
    losing_trades: int
    win_rate_pct: float
    max_drawdown_pct: float
    sharpe_ratio: float
    profit_factor: float
    equity_curve: list[dict[str, Any]] = field(default_factory=list)
    trades: list[dict[str, Any]] = field(default_factory=list)


INTERVAL_BARS_PER_YEAR: dict[str, float] = {
    "1m": 525_600.0,
    "5m": 105_120.0,
    "15m": 35_040.0,
    "30m": 17_520.0,
    "1h": 8_760.0,
    "4h": 2_190.0,
    "1d": 365.0,
}


class BacktestEngine:
    """Simulates a strategy on historical OHLCV candles with broker-specific fees, spread, and shorting rules."""

    def __init__(self, risk_config: RiskConfig | None = None) -> None:
        self.risk_manager = RiskManager(risk_config or RiskConfig())

    def run(
        self,
        broker_id: str,
        strategy: BaseStrategy,
        symbol: str,
        interval: str,
        candles: list[Candle],
        rules: TradingRules,
        initial_capital: float = 10000.0,
    ) -> BacktestResult:
        equity = initial_capital
        peak_equity = initial_capital
        max_drawdown = 0.0
        total_fees = 0.0

        position: Optional[dict[str, Any]] = None
        trades: list[BacktestTrade] = []
        equity_curve: list[dict[str, Any]] = []
        bar_returns: list[float] = []
        prev_equity = initial_capital

        spread_half = (rules.typical_spread_bps / 10_000.0) / 2.0
        fee_rate = rules.taker_fee

        def _close_pos(pos: dict[str, Any], exit_price_mid: float, ts: int, reason: str) -> None:
            nonlocal equity, total_fees
            if pos["side"] == "BUY":
                exec_exit = exit_price_mid * (1.0 - spread_half)
                gross = (exec_exit - pos["entry_price"]) * pos["qty"]
            else:
                exec_exit = exit_price_mid * (1.0 + spread_half)
                gross = (pos["entry_price"] - exec_exit) * pos["qty"]

            exit_fee = exec_exit * pos["qty"] * fee_rate
            total_trade_fee = pos["entry_fee"] + exit_fee
            net = gross - total_trade_fee
            equity += net
            total_fees += total_trade_fee

            trades.append(
                BacktestTrade(
                    side=pos["side"],
                    entry_time=pos["entry_time"],
                    exit_time=ts,
                    entry_price=round(pos["entry_price"], 5),
                    exit_price=round(exec_exit, 5),
                    quantity=round(pos["qty"], 6),
                    gross_pnl=round(gross, 4),
                    fees=round(total_trade_fee, 4),
                    net_pnl=round(net, 4),
                    exit_reason=reason,
                )
            )

        warmup = 30
        for i in range(len(candles)):
            bar = candles[i]

            # 1) Check intra-bar Stop Loss / Take Profit on open position
            if position is not None:
                sl = position.get("stop_loss")
                tp = position.get("take_profit")
                if position["side"] == "BUY":
                    if sl is not None and bar.low <= sl:
                        _close_pos(position, sl, bar.timestamp, "STOP_LOSS")
                        position = None
                    elif tp is not None and bar.high >= tp:
                        _close_pos(position, tp, bar.timestamp, "TAKE_PROFIT")
                        position = None
                else:
                    if sl is not None and bar.high >= sl:
                        _close_pos(position, sl, bar.timestamp, "STOP_LOSS")
                        position = None
                    elif tp is not None and bar.low <= tp:
                        _close_pos(position, tp, bar.timestamp, "TAKE_PROFIT")
                        position = None

            # 2) Generate strategy signal once warmed up
            if i >= warmup:
                window = candles[: i + 1]
                signal = strategy.generate_signal(
                    symbol=symbol,
                    candles=window,
                    allow_short=rules.supports_short,
                )

                if signal.action == SignalAction.BUY:
                    if position is not None and position["side"] == "SELL":
                        _close_pos(position, bar.close, bar.timestamp, "SIGNAL_REVERSE")
                        position = None
                    if position is None:
                        exec_entry = bar.close * (1.0 + spread_half)
                        qty = self.risk_manager.calculate_position_size(
                            equity=equity,
                            entry_price=exec_entry,
                            stop_loss=signal.stop_loss,
                            rules=rules,
                        )
                        if qty > 0:
                            position = {
                                "side": "BUY",
                                "entry_time": bar.timestamp,
                                "entry_price": exec_entry,
                                "qty": qty,
                                "entry_fee": exec_entry * qty * fee_rate,
                                "stop_loss": signal.stop_loss,
                                "take_profit": signal.take_profit,
                            }

                elif signal.action == SignalAction.SELL:
                    if position is not None and position["side"] == "BUY":
                        _close_pos(position, bar.close, bar.timestamp, "SIGNAL_REVERSE")
                        position = None
                    if position is None and rules.supports_short:
                        exec_entry = bar.close * (1.0 - spread_half)
                        qty = self.risk_manager.calculate_position_size(
                            equity=equity,
                            entry_price=exec_entry,
                            stop_loss=signal.stop_loss,
                            rules=rules,
                        )
                        if qty > 0:
                            position = {
                                "side": "SELL",
                                "entry_time": bar.timestamp,
                                "entry_price": exec_entry,
                                "qty": qty,
                                "entry_fee": exec_entry * qty * fee_rate,
                                "stop_loss": signal.stop_loss,
                                "take_profit": signal.take_profit,
                            }

                elif signal.action == SignalAction.CLOSE and position is not None:
                    _close_pos(position, bar.close, bar.timestamp, "SIGNAL_EXIT")
                    position = None

            # 3) Mark-to-market equity (net of entry fee already incurred)
            mtm = equity
            if position is not None:
                if position["side"] == "BUY":
                    mtm += (bar.close - position["entry_price"]) * position["qty"] - position["entry_fee"]
                else:
                    mtm += (position["entry_price"] - bar.close) * position["qty"] - position["entry_fee"]

            if mtm > peak_equity:
                peak_equity = mtm
            dd = ((peak_equity - mtm) / peak_equity) * 100.0 if peak_equity > 0 else 0.0
            if dd > max_drawdown:
                max_drawdown = dd

            if prev_equity > 0:
                bar_returns.append((mtm - prev_equity) / prev_equity)
            prev_equity = mtm

            equity_curve.append(
                {
                    "timestamp": bar.timestamp,
                    "equity": round(mtm, 2),
                    "price": bar.close,
                }
            )

        # Close any open position at end of test
        if position is not None and candles:
            _close_pos(position, candles[-1].close, candles[-1].timestamp, "END_OF_DATA")
            if equity_curve:
                equity_curve[-1]["equity"] = round(equity, 2)

        wins = [t for t in trades if t.net_pnl > 0]
        losses = [t for t in trades if t.net_pnl <= 0]
        gross_wins = sum(t.net_pnl for t in wins)
        gross_losses = abs(sum(t.net_pnl for t in losses))
        profit_factor = round(gross_wins / gross_losses, 2) if gross_losses > 0 else (round(gross_wins, 2) if gross_wins > 0 else 0.0)

        # Interval-aware annualized Sharpe ratio
        sharpe = 0.0
        if len(bar_returns) > 2:
            mean_r = sum(bar_returns) / len(bar_returns)
            var_r = sum((r - mean_r) ** 2 for r in bar_returns) / len(bar_returns)
            std_r = math.sqrt(var_r)
            if std_r > 0:
                bars_per_year = INTERVAL_BARS_PER_YEAR.get(interval, 252.0)
                sharpe = round((mean_r / std_r) * math.sqrt(bars_per_year), 2)

        net_profit = round(equity - initial_capital, 2)
        return_pct = round((net_profit / initial_capital) * 100.0, 2) if initial_capital > 0 else 0.0
        win_rate = round((len(wins) / len(trades)) * 100.0, 2) if trades else 0.0

        return BacktestResult(
            broker_id=broker_id,
            strategy_id=strategy.strategy_id,
            symbol=symbol.upper(),
            interval=interval,
            initial_capital=initial_capital,
            final_equity=round(equity, 2),
            net_profit=net_profit,
            return_pct=return_pct,
            total_fees=round(total_fees, 2),
            total_trades=len(trades),
            winning_trades=len(wins),
            losing_trades=len(losses),
            win_rate_pct=win_rate,
            max_drawdown_pct=round(max_drawdown, 2),
            sharpe_ratio=sharpe,
            profit_factor=profit_factor,
            equity_curve=equity_curve,
            trades=[t.__dict__ for t in trades],
        )

    def optimize(
        self,
        broker_id: str,
        strategy_factory: Any,
        param_grid: list[dict[str, Any]],
        symbol: str,
        interval: str,
        candles: list[Candle],
        rules: TradingRules,
        initial_capital: float = 10000.0,
    ) -> list[dict[str, Any]]:
        """Evaluate multiple strategy parameter sets and rank by return & Sharpe."""
        ranked: list[dict[str, Any]] = []
        for params in param_grid:
            strat = strategy_factory(params)
            res = self.run(
                broker_id=broker_id,
                strategy=strat,
                symbol=symbol,
                interval=interval,
                candles=candles,
                rules=rules,
                initial_capital=initial_capital,
            )
            ranked.append(
                {
                    "params": params,
                    "return_pct": res.return_pct,
                    "net_profit": res.net_profit,
                    "sharpe_ratio": res.sharpe_ratio,
                    "win_rate_pct": res.win_rate_pct,
                    "max_drawdown_pct": res.max_drawdown_pct,
                    "total_trades": res.total_trades,
                    "total_fees": res.total_fees,
                    "profit_factor": res.profit_factor,
                }
            )
        ranked.sort(key=lambda r: (r["return_pct"], r["sharpe_ratio"]), reverse=True)
        return ranked
