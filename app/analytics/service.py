from __future__ import annotations

import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from app.brokers.registry import BrokerRegistry
from app.database.store import DatabaseStore
from app.execution.engine import ExecutionEngine
from app.indicators.technical import ema
from app.risk.manager import RiskManager


def _parse_iso(ts: str) -> datetime:
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except Exception:
        return datetime.now(timezone.utc)


def _safe_raw(raw_json: Any) -> dict[str, Any]:
    if isinstance(raw_json, dict):
        return raw_json
    if isinstance(raw_json, str) and raw_json:
        try:
            parsed = json.loads(raw_json)
            return parsed if isinstance(parsed, dict) else {}
        except Exception:
            return {}
    return {}


async def build_command_center_overview(
    broker_id: str,
    timeframe: str,
    activity_window: str,
    registry: BrokerRegistry,
    store: DatabaseStore,
    execution: ExecutionEngine,
) -> dict[str, Any]:
    broker = registry.get(broker_id)
    if not broker.is_connected and broker_id == "paper":
        await broker.connect()

    balances = await broker.get_balance() if broker.is_connected else []
    positions = await broker.get_positions() if broker.is_connected else []
    rules = await broker.get_trading_rules("BTCUSDT")

    cash_free = sum(b.free for b in balances)
    locked_margin = sum(b.locked for b in balances)
    unrealized_pnl = sum(p.unrealized_pnl for p in positions)
    total_equity = round(cash_free + locked_margin + unrealized_pnl, 2)

    initial_ref = getattr(broker, "initial_balance", 10000.0)
    if total_equity <= 0 and not broker.is_connected:
        total_equity = 0.0

    # Pool / allocation percentages ("Where the money is")
    alloc_base = max(cash_free + locked_margin, 1e-6)
    cash_pct = round((cash_free / alloc_base) * 100.0, 1) if (cash_free + locked_margin) > 0 else 100.0
    trades_pct = round(100.0 - cash_pct, 1) if (cash_free + locked_margin) > 0 else 0.0

    # Parse historical orders strictly for the selected broker (never bleed another broker's orders)
    broker_orders = store.list_orders(limit=200, broker=broker_id)

    now = datetime.now(timezone.utc)
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

    closed_trades: list[dict[str, Any]] = []
    tape: list[dict[str, Any]] = []
    pnl_by_symbol: dict[str, float] = defaultdict(float)

    chron_orders = list(reversed(broker_orders))
    running_realized = 0.0

    for row in chron_orders:
        raw = _safe_raw(row.get("raw_json"))
        is_close = "closed_position_id" in raw or "realized_pnl" in raw
        realized = float(raw["realized_pnl"]) if "realized_pnl" in raw else None
        orig_side = raw.get("original_side")
        side = str(row.get("side", "BUY")).upper()

        if is_close:
            if orig_side == "BUY" or (orig_side is None and side == "SELL"):
                tag = "CLOSE LONG"
            else:
                tag = "CLOSE SHORT"
        else:
            tag = "LONG" if side == "BUY" else "SHORT"

        ts_str = str(row.get("created_at", now.isoformat()))
        dt = _parse_iso(ts_str)
        symbol = str(row.get("symbol", "")).upper()

        if realized is not None:
            running_realized += realized
            outcome = str(raw.get("exit_reason", "early"))
            closed_trades.append(
                {
                    "id": row.get("id"),
                    "symbol": symbol,
                    "timestamp": dt.isoformat(),
                    "pnl": round(realized, 2),
                    "running_total": round(running_realized, 2),
                    "outcome": outcome,
                    "hold_seconds": float(raw.get("hold_seconds", 0.0)),
                }
            )
            if dt >= today_start:
                pnl_by_symbol[symbol] += realized

        tape.append(
            {
                "id": row.get("id"),
                "time": dt.strftime("%H:%M:%S"),
                "timestamp": dt.isoformat(),
                "tag": tag,
                "symbol": symbol,
                "quantity": float(row.get("quantity", 0)),
                "price": float(row.get("price", 0)),
                "status": str(row.get("status", "FILLED")).lower(),
                "realized_pnl": round(realized, 2) if realized is not None else None,
            }
        )

    for pos in positions:
        pnl_by_symbol[pos.symbol.upper()] += pos.unrealized_pnl

    today_realized = sum(
        t["pnl"] for t in closed_trades if _parse_iso(t["timestamp"]) >= today_start
    )
    today_pnl = round(today_realized + unrealized_pnl, 2)
    base_for_pct = initial_ref if initial_ref > 0 else max(total_equity, 1.0)
    today_pnl_pct = round((today_pnl / base_for_pct) * 100.0, 2)

    symbol_breakdown = [
        {"symbol": sym, "pnl": round(val, 2)}
        for sym, val in sorted(pnl_by_symbol.items(), key=lambda kv: abs(kv[1]), reverse=True)
    ][:6]

    wins = [t for t in closed_trades if t["pnl"] > 0]
    losses = [t for t in closed_trades if t["pnl"] <= 0]
    total_closed = len(closed_trades)
    win_rate = round((len(wins) / total_closed) * 100.0, 1) if total_closed > 0 else 0.0
    gross_wins = sum(t["pnl"] for t in wins)
    gross_losses = abs(sum(t["pnl"] for t in losses))
    profit_factor = round(gross_wins / gross_losses, 2) if gross_losses > 0 else None
    avg_win = round(gross_wins / len(wins), 2) if wins else 0.0
    avg_loss = round(-(gross_losses / len(losses)), 2) if losses else 0.0
    expectancy = round(sum(t["pnl"] for t in closed_trades) / total_closed, 2) if total_closed > 0 else 0.0

    hit_target = sum(1 for t in closed_trades if t["outcome"] == "target")
    hit_stop = sum(1 for t in closed_trades if t["outcome"] == "stop")
    closed_early = total_closed - hit_target - hit_stop
    hold_vals = [t["hold_seconds"] for t in closed_trades if t["hold_seconds"] > 0]
    avg_hold_minutes = round((sum(hold_vals) / len(hold_vals)) / 60.0, 1) if hold_vals else 0.0

    rm_cfg = execution.risk_manager.config
    risk_per_trade_usd = round(total_equity * (rm_cfg.risk_per_trade_pct / 100.0), 2)
    max_trade_size_usd = round(total_equity * (rm_cfg.max_position_pct / 100.0), 2)

    regime_label = "Sideways / Neutral"
    regime_tone = "neutral"
    interval_map = {"1D": ("15m", 64), "1W": ("1h", 96), "1M": ("4h", 120)}
    candle_interval, candle_limit = interval_map.get(timeframe.upper(), ("15m", 64))
    benchmark_candles = await broker.get_candles("BTCUSDT", interval=candle_interval, limit=candle_limit)
    if len(benchmark_candles) >= 25:
        closes = [c.close for c in benchmark_candles]
        f_ema = ema(closes, 9)[-1]
        s_ema = ema(closes, 21)[-1]
        if f_ema is not None and s_ema is not None:
            diff_pct = ((f_ema - s_ema) / s_ema) * 100.0
            if diff_pct > 0.15:
                regime_label = "BTC uptrend: momentum longs"
                regime_tone = "bull"
            elif diff_pct < -0.15:
                regime_label = "BTC downtrend: dip-buys / shorts"
                regime_tone = "bear"
            else:
                regime_label = "BTC range-bound: mean reversion"
                regime_tone = "neutral"

    equity_curve: list[dict[str, Any]] = []
    start_eq = initial_ref if initial_ref > 0 else total_equity
    if benchmark_candles:
        trade_events = sorted(
            [(_parse_iso(t["timestamp"]).timestamp() * 1000, t["pnl"]) for t in closed_trades],
            key=lambda x: x[0],
        )
        cum_pnl = 0.0
        ev_idx = 0
        first_ts = benchmark_candles[0].timestamp
        while ev_idx < len(trade_events) and trade_events[ev_idx][0] < first_ts:
            cum_pnl += trade_events[ev_idx][1]
            ev_idx += 1

        open_notional = sum(p.entry_price * p.quantity for p in positions)
        base_close = benchmark_candles[-1].close or 1.0

        for idx, c in enumerate(benchmark_candles):
            while ev_idx < len(trade_events) and trade_events[ev_idx][0] <= c.timestamp:
                cum_pnl += trade_events[ev_idx][1]
                ev_idx += 1

            if idx == len(benchmark_candles) - 1:
                point_eq = total_equity
            elif open_notional > 0:
                rel_move = (c.close - base_close) / base_close
                point_eq = round(start_eq + cum_pnl + unrealized_pnl + (open_notional * rel_move * 0.25), 2)
            else:
                point_eq = round(start_eq + cum_pnl, 2)

            dt_c = datetime.fromtimestamp(c.timestamp / 1000, tz=timezone.utc)
            equity_curve.append(
                {
                    "timestamp": c.timestamp,
                    "label": dt_c.strftime("%b %d, %I:%M %p"),
                    "equity": point_eq,
                    "delta": round(point_eq - start_eq, 2),
                    "delta_pct": round(((point_eq - start_eq) / max(start_eq, 1.0)) * 100.0, 2),
                }
            )

    window_minutes = {"30m": 30, "3h": 180, "Day": 1440}.get(activity_window, 30)
    buckets = 12
    bucket_len = timedelta(minutes=window_minutes / buckets)
    window_start = now - timedelta(minutes=window_minutes)

    bot_status = execution.status
    logs = bot_status.get("logs", [])
    activity_bars: list[dict[str, Any]] = []
    for i in range(buckets):
        b_start = window_start + bucket_len * i
        b_end = b_start + bucket_len
        sig_count = 0
        ord_count = 0
        # Count signals from execution logs (avoid double counting orders that also exist in broker_orders)
        for log in logs:
            if log.get("level") == "ORDER":
                continue
            ldt = _parse_iso(str(log.get("timestamp", "")))
            if b_start <= ldt < b_end:
                sig_count += 1
        for o in broker_orders:
            odt = _parse_iso(str(o.get("created_at", "")))
            if b_start <= odt < b_end:
                ord_count += 1
        activity_bars.append(
            {
                "label": b_start.strftime("%H:%M"),
                "signals": sig_count,
                "orders": ord_count,
                "total": sig_count + ord_count,
            }
        )

    events_in_window = sum(b["total"] for b in activity_bars)
    last_event_label = "IDLE"
    if logs:
        last_event_label = str(logs[0].get("level", "SIGNAL"))
    elif broker_orders:
        last_event_label = str(broker_orders[0].get("symbol", "ORDER"))

    active_sleeves = execution.active_sleeves
    active_symbols = {s.symbol.upper() for s in active_sleeves}
    bot_cfg = bot_status.get("config", {})
    busiest_agent = str(bot_cfg.get("strategy_id") or "ema_crossover").upper()

    is_weekday = now.weekday() < 5
    crypto_active = bool(active_symbols & {"BTCUSDT", "ETHUSDT", "SOLUSDT", "BNBUSDT"})
    gold_active = "XAUUSD" in active_symbols
    forex_active = bool(active_symbols & {"EURUSD", "GBPUSD"})

    sessions = [
        {
            "id": "crypto",
            "label": "Crypto (Binance)",
            "broker_id": "binance",
            "symbol": "BTCUSDT",
            "status": "running" if crypto_active else "24/7 ready",
            "active": crypto_active,
        },
        {
            "id": "gold",
            "label": "Gold (XAUUSD)",
            "broker_id": "exness",
            "symbol": "XAUUSD",
            "status": "running" if gold_active else ("open" if is_weekday else "weekend"),
            "active": gold_active,
        },
        {
            "id": "forex",
            "label": "Forex (EURUSD)",
            "broker_id": "capital",
            "symbol": "EURUSD",
            "status": "running" if forex_active else ("open" if is_weekday else "weekend"),
            "active": forex_active,
        },
    ]

    return {
        "broker": broker.get_info().model_dump(mode="json"),
        "timestamp": now.isoformat(),
        "bot_running": bool(bot_status.get("running")),
        "bot_config": bot_cfg,
        "sessions": sessions,
        "market_regime": {"label": regime_label, "tone": regime_tone},
        "account": {
            "equity": total_equity,
            "cash_free": round(cash_free, 2),
            "locked_margin": round(locked_margin, 2),
            "unrealized_pnl": round(unrealized_pnl, 2),
            "realized_pnl": round(running_realized, 2),
            "today_pnl": today_pnl,
            "today_pnl_pct": today_pnl_pct,
            "cash_pct": cash_pct,
            "trades_pct": trades_pct,
            "open_positions_count": len(positions),
        },
        "symbol_breakdown": symbol_breakdown,
        "trade_quality": {
            "win_rate_pct": win_rate,
            "wins": len(wins),
            "losses": len(losses),
            "total_closed": total_closed,
            "profit_factor": profit_factor,
            "expectancy": expectancy,
            "avg_win": avg_win,
            "avg_loss": avg_loss,
        },
        "how_trades_ended": {
            "hit_target": hit_target,
            "hit_stop": hit_stop,
            "closed_early": closed_early,
            "total": total_closed,
            "avg_hold_minutes": avg_hold_minutes,
        },
        "risk_limits": {
            "risk_per_trade_usd": risk_per_trade_usd,
            "risk_per_trade_pct": rm_cfg.risk_per_trade_pct,
            "max_trade_size_usd": max_trade_size_usd,
            "min_order_usd": rules.min_notional,
            "max_open_positions": rm_cfg.max_open_positions,
            "max_daily_drawdown_pct": rm_cfg.max_daily_drawdown_pct,
        },
        "equity_curve": equity_curve,
        "activity": {
            "window": activity_window,
            "events_count": events_in_window,
            "active_agents": len(active_sleeves),
            "total_agents": max(3, len(execution._sleeves)),
            "last_event": last_event_label,
            "busiest_agent": busiest_agent,
            "bars": activity_bars,
        },
        "closed_trade_results": closed_trades[-20:],
        "trades_tape": list(reversed(tape))[:40],
    }
