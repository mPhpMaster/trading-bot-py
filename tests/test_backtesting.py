from __future__ import annotations

import pytest

from app.backtesting.engine import BacktestEngine
from app.brokers.paper import generate_synthetic_candles
from app.indicators.technical import atr, bollinger_bands, ema, rsi, sma
from app.models import TradingRules
from app.risk.manager import RiskConfig, RiskManager, estimate_trading_costs
from app.strategies.ema_crossover import EMACrossoverStrategy
from app.strategies.rsi_mean_reversion import RSIMeanReversionStrategy


def test_technical_indicators_compute_valid_series() -> None:
    candles = generate_synthetic_candles("BTCUSDT", interval="1h", limit=120, seed=42)
    closes = [c.close for c in candles]

    sma20 = sma(closes, 20)
    ema12 = ema(closes, 12)
    rsi14 = rsi(closes, 14)
    atr14 = atr(candles, 14)
    upper, mid, lower = bollinger_bands(closes, 20, 2.0)

    assert sma20[-1] is not None
    assert ema12[-1] is not None
    assert rsi14[-1] is not None and 0.0 <= rsi14[-1] <= 100.0
    assert atr14[-1] is not None and atr14[-1] > 0
    assert upper[-1] is not None and lower[-1] is not None and upper[-1] > mid[-1] > lower[-1]


def test_backtest_engine_compares_spot_vs_cfd_fee_profiles() -> None:
    candles = generate_synthetic_candles("BTCUSDT", interval="1h", limit=260, seed=7)
    strategy = EMACrossoverStrategy()
    engine = BacktestEngine(RiskConfig(risk_per_trade_pct=1.5))

    spot_rules = TradingRules(symbol="BTCUSDT", taker_fee=0.001, typical_spread_bps=1.5, supports_short=False)
    cfd_rules = TradingRules(symbol="BTCUSDT", taker_fee=0.00035, typical_spread_bps=3.0, supports_short=True)

    spot_res = engine.run("binance", strategy, "BTCUSDT", "1h", candles, spot_rules, initial_capital=10000.0)
    cfd_res = engine.run("exness", strategy, "BTCUSDT", "1h", candles, cfd_rules, initial_capital=10000.0)

    assert len(spot_res.equity_curve) == len(candles)
    assert spot_res.total_trades > 0
    assert cfd_res.total_trades >= spot_res.total_trades
    assert spot_res.total_fees >= 0


def test_rsi_mean_reversion_backtest_runs_cleanly() -> None:
    candles = generate_synthetic_candles("XAUUSD", interval="1h", limit=240, seed=99)
    strategy = RSIMeanReversionStrategy()
    engine = BacktestEngine()
    rules = TradingRules(symbol="XAUUSD", taker_fee=0.0, typical_spread_bps=4.5, supports_short=True)
    res = engine.run("capital", strategy, "XAUUSD", "1h", candles, rules)
    assert res.final_equity > 0
    assert 0.0 <= res.max_drawdown_pct <= 100.0


def test_risk_manager_position_sizing_and_cost_calculator() -> None:
    rm = RiskManager(RiskConfig(risk_per_trade_pct=1.0, max_position_pct=25.0))
    rules = TradingRules(symbol="BTCUSDT", min_qty=0.0001, step_size=0.0001, min_notional=10.0)
    qty = rm.calculate_position_size(equity=10000.0, entry_price=50000.0, stop_loss=49000.0, rules=rules)
    # 1% of 10k = $100 risk; $1000 stop distance -> 0.1 BTC, capped by 25% equity ($2500 / 50000 = 0.05 BTC)
    assert qty == pytest.approx(0.05, rel=1e-4)

    # Matches user's example: $1000 trade, 0.10% fee per side, 5 trades/day => $10/day, $300/30 days
    cost = estimate_trading_costs(trade_value_usd=1000.0, commission_pct=0.10, trades_per_day=5, spread_bps=0.0, days=30)
    assert cost["daily_cost"] == 10.0
    assert cost["period_cost"] == 300.0


def test_new_strategies_and_grid_optimizer() -> None:
    from app.strategies.bollinger_breakout import BollingerBreakoutStrategy
    from app.strategies.trend_pullback import TrendPullbackStrategy

    candles = generate_synthetic_candles("BTCUSDT", interval="1h", limit=220, seed=13)
    rules = TradingRules(symbol="BTCUSDT", taker_fee=0.001, typical_spread_bps=1.5, supports_short=True)
    engine = BacktestEngine()

    tp_res = engine.run("paper", TrendPullbackStrategy(), "BTCUSDT", "1h", candles, rules)
    bb_res = engine.run("paper", BollingerBreakoutStrategy(), "BTCUSDT", "1h", candles, rules)
    assert tp_res.final_equity > 0
    assert bb_res.final_equity > 0

    ranked = engine.optimize(
        broker_id="paper",
        strategy_factory=lambda p: BollingerBreakoutStrategy(p),
        param_grid=[{"bb_period": 15, "std_mult": 1.8}, {"bb_period": 20, "std_mult": 2.0}],
        symbol="BTCUSDT",
        interval="1h",
        candles=candles,
        rules=rules,
    )
    assert len(ranked) == 2
    assert ranked[0]["return_pct"] >= ranked[1]["return_pct"]
