from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Optional

from app.ai.advisor import AIAdvisor
from app.brokers.registry import BrokerRegistry
from app.database.store import DatabaseStore
from app.models import OrderRequest, OrderSide, OrderType, SignalAction
from app.notifications.notifier import AlertNotifier
from app.risk.manager import RiskConfig, RiskManager
from app.strategies.registry import get_strategy


@dataclass
class SleeveRuntime:
    sleeve_id: str
    broker_id: str
    strategy_id: str
    symbol: str
    interval: str = "15m"
    poll_seconds: float = 15.0
    cooldown_seconds: float = 30.0
    trailing_stop_pct: Optional[float] = None
    order_type: str = "MARKET"
    post_only: bool = False
    params: dict[str, Any] = field(default_factory=dict)
    running: bool = False
    task: Optional[asyncio.Task[Any]] = None
    last_candle_ts: Optional[int] = None
    last_entry_monotonic: float = 0.0
    last_signal: Optional[dict[str, Any]] = None

    def to_public(self) -> dict[str, Any]:
        return {
            "sleeve_id": self.sleeve_id,
            "broker_id": self.broker_id,
            "strategy_id": self.strategy_id,
            "symbol": self.symbol,
            "interval": self.interval,
            "poll_seconds": self.poll_seconds,
            "cooldown_seconds": self.cooldown_seconds,
            "trailing_stop_pct": self.trailing_stop_pct,
            "order_type": self.order_type,
            "post_only": self.post_only,
            "params": self.params,
            "running": self.running,
            "last_candle_ts": self.last_candle_ts,
            "last_signal": self.last_signal,
        }


class ExecutionEngine:
    """Multi-Symbol automated execution engine with dedupe, cooldown, daily drawdown guard, and auto SL/TP monitor."""

    RISK_STATE_KEY = "risk_settings"

    def __init__(
        self,
        registry: BrokerRegistry,
        store: DatabaseStore,
        notifier: Optional[AlertNotifier] = None,
        ai_advisor: Optional[AIAdvisor] = None,
    ) -> None:
        self.registry = registry
        self.store = store
        self.notifier = notifier or AlertNotifier(store)
        self.ai_advisor = ai_advisor or AIAdvisor(store)
        self.risk_manager = RiskManager(self._load_risk_config())

        self._sleeves: dict[str, SleeveRuntime] = {}
        self._logs: list[dict[str, Any]] = []
        self._sl_tp_task: Optional[asyncio.Task[Any]] = None

    def _load_risk_config(self) -> RiskConfig:
        saved = self.store.get_state(self.RISK_STATE_KEY, {})
        if not isinstance(saved, dict):
            return RiskConfig()
        return RiskConfig(
            risk_per_trade_pct=float(saved.get("risk_per_trade_pct", 1.0)),
            max_position_pct=float(saved.get("max_position_pct", 25.0)),
            max_open_positions=int(saved.get("max_open_positions", 5)),
            max_daily_drawdown_pct=float(saved.get("max_daily_drawdown_pct", 5.0)),
        )

    def get_risk_config(self) -> dict[str, Any]:
        cfg = self.risk_manager.config
        return {
            "risk_per_trade_pct": cfg.risk_per_trade_pct,
            "max_position_pct": cfg.max_position_pct,
            "max_open_positions": cfg.max_open_positions,
            "max_daily_drawdown_pct": cfg.max_daily_drawdown_pct,
        }

    def update_risk_config(self, updates: dict[str, Any]) -> dict[str, Any]:
        cfg = self.risk_manager.config
        if "risk_per_trade_pct" in updates and updates["risk_per_trade_pct"] is not None:
            cfg.risk_per_trade_pct = float(updates["risk_per_trade_pct"])
        if "max_position_pct" in updates and updates["max_position_pct"] is not None:
            cfg.max_position_pct = float(updates["max_position_pct"])
        if "max_open_positions" in updates and updates["max_open_positions"] is not None:
            cfg.max_open_positions = int(updates["max_open_positions"])
        if "max_daily_drawdown_pct" in updates and updates["max_daily_drawdown_pct"] is not None:
            cfg.max_daily_drawdown_pct = float(updates["max_daily_drawdown_pct"])
        data = self.get_risk_config()
        self.store.set_state(self.RISK_STATE_KEY, data)
        return data

    def _log(self, level: str, message: str, meta: dict[str, Any] | None = None) -> None:
        self._logs.insert(
            0,
            {
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "level": level,
                "message": message,
                "meta": meta or {},
            },
        )
        del self._logs[80:]

    def start_background_monitor(self) -> None:
        """Start lightweight background monitor checking Paper SL/TP/Trailing stops every 5s."""
        if self._sl_tp_task is not None and not self._sl_tp_task.done():
            return

        async def _watcher() -> None:
            while True:
                try:
                    closed = await self.registry.check_all_paper_sl_tp(store=self.store)
                    for order in closed:
                        reason = str(order.raw.get("exit_reason", "sl_tp")).upper()
                        pnl = float(order.raw.get("realized_pnl", 0.0))
                        msg = f"Auto-closed {order.symbol} ({reason}) @ ${order.price:,.4f} | PnL: ${pnl:+,.2f}"
                        self._log("ORDER", msg, {"broker": order.broker, "reason": reason})
                        await self.notifier.send(
                            title=f"{reason} Triggered · {order.symbol}",
                            message=msg,
                            event_type="sl_tp",
                        )
                except asyncio.CancelledError:
                    break
                except Exception as exc:
                    self._log("ERROR", f"SL/TP monitor error: {exc}")
                await asyncio.sleep(5.0)

        self._sl_tp_task = asyncio.create_task(_watcher())

    async def stop_background_monitor(self) -> None:
        if self._sl_tp_task is not None:
            self._sl_tp_task.cancel()
            try:
                await self._sl_tp_task
            except asyncio.CancelledError:
                pass
            self._sl_tp_task = None

    @property
    def active_sleeves(self) -> list[SleeveRuntime]:
        return [s for s in self._sleeves.values() if s.running]

    @property
    def status(self) -> dict[str, Any]:
        active = self.active_sleeves
        primary_cfg = active[0].to_public() if active else {}
        return {
            "running": len(active) > 0,
            "active_count": len(active),
            "config": primary_cfg,
            "sleeves": [s.to_public() for s in self._sleeves.values()],
            "logs": self._logs[:30],
        }

    async def start(
        self,
        broker_id: str,
        strategy_id: str,
        symbol: str,
        interval: str = "15m",
        poll_seconds: float = 15.0,
        params: dict[str, Any] | None = None,
        cooldown_seconds: float = 30.0,
        trailing_stop_pct: Optional[float] = None,
        order_type: str = "MARKET",
        post_only: bool = False,
    ) -> dict[str, Any]:
        sym = symbol.upper()
        sleeve_id = f"{broker_id}:{sym}"

        # Stop existing sleeve for the exact same broker+symbol if running
        if sleeve_id in self._sleeves and self._sleeves[sleeve_id].running:
            await self.stop(sleeve_id=sleeve_id)

        broker = self.registry.get(broker_id)
        if not broker.is_connected:
            ok = await broker.connect()
            if not ok:
                msg = broker.last_error or f"تعذر الاتصال بالوسيط {broker.display_name}."
                self._log("ERROR", msg)
                raise PermissionError(msg)

        strategy = get_strategy(strategy_id, params=params)
        sleeve = SleeveRuntime(
            sleeve_id=sleeve_id,
            broker_id=broker_id,
            strategy_id=strategy_id,
            symbol=sym,
            interval=interval,
            poll_seconds=poll_seconds,
            cooldown_seconds=cooldown_seconds,
            trailing_stop_pct=trailing_stop_pct,
            order_type=order_type.upper(),
            post_only=post_only,
            params=strategy.params,
            running=True,
        )
        self._sleeves[sleeve_id] = sleeve
        self._log(
            "INFO",
            f"Started sleeve {sleeve_id}: {strategy.name} ({interval}, cooldown {int(cooldown_seconds)}s)",
        )

        async def _loop() -> None:
            while sleeve.running:
                try:
                    await self.step_once(
                        broker_id=broker_id,
                        strategy_id=strategy_id,
                        symbol=sym,
                        interval=interval,
                        params=params,
                        cooldown_seconds=cooldown_seconds,
                        trailing_stop_pct=trailing_stop_pct,
                        order_type=order_type,
                        post_only=post_only,
                        enforce_dedupe=True,
                    )
                except asyncio.CancelledError:
                    break
                except Exception as exc:
                    self._log("ERROR", f"[{sleeve_id}] Tick failed: {exc}")
                await asyncio.sleep(poll_seconds)

        sleeve.task = asyncio.create_task(_loop())
        return self.status

    async def step_once(
        self,
        broker_id: str,
        strategy_id: str,
        symbol: str,
        interval: str = "15m",
        params: dict[str, Any] | None = None,
        cooldown_seconds: float = 30.0,
        trailing_stop_pct: Optional[float] = None,
        order_type: str = "MARKET",
        post_only: bool = False,
        enforce_dedupe: bool = True,
    ) -> dict[str, Any]:
        sym = symbol.upper()
        sleeve_id = f"{broker_id}:{sym}"
        sleeve = self._sleeves.get(sleeve_id)
        if sleeve is None:
            sleeve = SleeveRuntime(
                sleeve_id=sleeve_id,
                broker_id=broker_id,
                strategy_id=strategy_id,
                symbol=sym,
                interval=interval,
                cooldown_seconds=cooldown_seconds,
            )
            self._sleeves[sleeve_id] = sleeve

        broker = self.registry.get(broker_id)
        if not broker.is_connected:
            ok = await broker.connect()
            if not ok:
                msg = broker.last_error or f"تعذر الاتصال بالوسيط {broker.display_name}."
                self._log("ERROR", msg)
                raise PermissionError(msg)

        # Always run SL/TP checks before evaluating new signals
        await self.registry.check_all_paper_sl_tp(store=self.store)

        strategy = get_strategy(strategy_id, params=params)
        rules = await broker.get_trading_rules(sym)
        candles = await broker.get_candles(sym, interval=interval, limit=140)
        latest_candle_ts = candles[-1].timestamp if candles else None
        signal = strategy.generate_signal(symbol=sym, candles=candles, allow_short=rules.supports_short)
        if strategy_id == "ai_decision" and self.ai_advisor.is_ready:
            signal = await self.ai_advisor.refine_signal(
                symbol=sym,
                interval=interval,
                candles=candles,
                base_signal=signal,
                allow_short=rules.supports_short,
            )
        sleeve.last_signal = signal.model_dump(mode="json")

        self._log(
            "SIGNAL",
            f"[{sleeve_id}] {signal.action.value} @ {signal.price} — {signal.reason}",
            signal.metadata,
        )

        executed_order = None
        warning_msg: Optional[str] = None

        if signal.action in (SignalAction.BUY, SignalAction.SELL):
            desired_side = OrderSide.BUY if signal.action == SignalAction.BUY else OrderSide.SELL
            positions = await broker.get_positions()
            same_sym_positions = [p for p in positions if p.symbol.upper() == sym]

            # 1) Close opposing positions first if signal reversed
            for pos in same_sym_positions:
                if pos.side != desired_side:
                    try:
                        closed = await broker.close_position(pos.id)
                        self.store.save_order(closed.model_dump(mode="json"))
                        self.registry.persist_state(self.store)
                        self._log("ORDER", f"[{sleeve_id}] Reversed & closed {pos.id} @ {closed.price}")
                    except Exception as exc:
                        self._log("ERROR", f"[{sleeve_id}] Failed reversing {pos.id}: {exc}")

            # Refresh positions after potential reversal
            positions = await broker.get_positions()
            has_same_side = any(p.symbol.upper() == sym and p.side == desired_side for p in positions)

            now_mono = time.monotonic()
            if enforce_dedupe and has_same_side:
                warning_msg = f"يوجد مركز {desired_side.value} مفتوح بالفعل على {sym} — تم تجاهل التكرار."
                self._log("INFO", f"[{sleeve_id}] Skipped duplicate same-side entry ({desired_side.value}).")
            elif enforce_dedupe and latest_candle_ts is not None and sleeve.last_candle_ts == latest_candle_ts:
                warning_msg = f"تم تنفيذ إشارة مسبقاً على نفس الشمعة لـ {sym} — بانتظار الشمعة التالية."
                self._log("INFO", f"[{sleeve_id}] Skipped duplicate signal on same candle.")
            elif enforce_dedupe and sleeve.last_entry_monotonic > 0 and (now_mono - sleeve.last_entry_monotonic) < cooldown_seconds:
                remaining = int(cooldown_seconds - (now_mono - sleeve.last_entry_monotonic)) + 1
                warning_msg = f"فترة التهدئة (Cooldown) نشطة على {sym} — متبقي {remaining} ثانية."
                self._log("INFO", f"[{sleeve_id}] Cooldown active ({remaining}s remaining).")
            else:
                balances = await broker.get_balance()
                equity = sum(b.total for b in balances)
                available_cash = sum(b.free for b in balances)
                daily_pnl = self.store.get_daily_realized_pnl(broker=broker_id)

                usable_capital = min(equity, available_cash * 0.995)
                qty = self.risk_manager.calculate_position_size(
                    equity=usable_capital,
                    entry_price=signal.price,
                    stop_loss=signal.stop_loss,
                    rules=rules,
                )

                if qty <= 0:
                    warning_msg = (
                        f"الرصيد المتاح غير كافٍ لتنفيذ صفقة جديدة على {sym} "
                        f"(المتاح: ${available_cash:,.2f}، الحد الأدنى: ${rules.min_notional:,.2f}) — أغلق بعض المراكز المفتوحة أولاً."
                    )
                    self._log("WARN", warning_msg)
                else:
                    ord_type = OrderType.LIMIT if order_type.upper() == "LIMIT" else OrderType.MARKET
                    req = OrderRequest(
                        symbol=sym,
                        side=desired_side,
                        order_type=ord_type,
                        quantity=qty,
                        price=signal.price,
                        stop_loss=signal.stop_loss,
                        take_profit=signal.take_profit,
                        trailing_stop_pct=trailing_stop_pct,
                        post_only=post_only,
                    )
                    ok, reason = self.risk_manager.validate_order(
                        req,
                        equity=equity,
                        open_positions=positions,
                        rules=rules,
                        daily_realized_pnl=daily_pnl,
                    )
                    if ok:
                        try:
                            executed_order = await broker.place_order(req)
                            sleeve.last_candle_ts = latest_candle_ts
                            sleeve.last_entry_monotonic = time.monotonic()
                            self.store.save_order(executed_order.model_dump(mode="json"))
                            self.registry.persist_state(self.store)
                            order_msg = (
                                f"Executed {executed_order.side.value} {executed_order.quantity} "
                                f"{executed_order.symbol} @ ${executed_order.price:,.4f}"
                            )
                            self._log("ORDER", f"[{sleeve_id}] {order_msg}")
                            await self.notifier.send(
                                title=f"Order Filled · {executed_order.symbol}",
                                message=f"{order_msg} ({broker.display_name})",
                                event_type="order",
                            )
                        except (ValueError, PermissionError) as exc:
                            warning_msg = str(exc)
                            self._log("WARN", f"[{sleeve_id}] Broker rejected order: {warning_msg}")
                    else:
                        warning_msg = f"منع RiskManager تنفيذ الأمر: {reason}"
                        self._log("WARN", f"[{sleeve_id}] {warning_msg}")
                        if "Daily drawdown" in reason:
                            await self.notifier.send(
                                title="Daily Drawdown Lock Activated",
                                message=f"{broker.display_name}: {reason} (Daily PnL: ${daily_pnl:+,.2f})",
                                event_type="risk_lock",
                            )

        elif signal.action == SignalAction.CLOSE:
            positions = await broker.get_positions()
            for pos in positions:
                if pos.symbol.upper() == sym:
                    try:
                        executed_order = await broker.close_position(pos.id)
                        self.store.save_order(executed_order.model_dump(mode="json"))
                        self.registry.persist_state(self.store)
                        self._log("ORDER", f"[{sleeve_id}] Closed position {pos.id} @ {executed_order.price}")
                    except Exception as exc:
                        warning_msg = f"تعذر إغلاق المركز {pos.id}: {exc}"
                        self._log("ERROR", warning_msg)

        return {
            "sleeve_id": sleeve_id,
            "signal": signal.model_dump(mode="json"),
            "order": executed_order.model_dump(mode="json") if executed_order else None,
            "warning": warning_msg,
        }

    async def start_all(
        self,
        broker_id: str = "paper",
        interval: str = "15m",
        poll_seconds: float = 15.0,
        cooldown_seconds: float = 30.0,
    ) -> dict[str, Any]:
        """Resume all previously configured sleeves for broker_id, or start default Crypto/Gold/Forex sleeves."""
        existing = [s for s in self._sleeves.values() if s.broker_id == broker_id]
        started_ids: list[str] = []

        if existing:
            for sleeve in existing:
                if not sleeve.running:
                    await self.start(
                        broker_id=sleeve.broker_id,
                        strategy_id=sleeve.strategy_id,
                        symbol=sleeve.symbol,
                        interval=sleeve.interval,
                        poll_seconds=sleeve.poll_seconds,
                        params=sleeve.params,
                        cooldown_seconds=sleeve.cooldown_seconds,
                        trailing_stop_pct=sleeve.trailing_stop_pct,
                        order_type=sleeve.order_type,
                        post_only=sleeve.post_only,
                    )
                    started_ids.append(sleeve.sleeve_id)
        else:
            # Default balanced multi-asset swarm for the chosen broker
            defaults = (
                [
                    ("BTCUSDT", "ema_crossover"),
                    ("ETHUSDT", "trend_pullback"),
                    ("SOLUSDT", "bollinger_breakout"),
                ]
                if broker_id in {"binance", "binance_futures"}
                else [
                    ("BTCUSDT", "ema_crossover"),
                    ("XAUUSD", "trend_pullback"),
                    ("EURUSD", "rsi_mean_reversion"),
                ]
            )
            for sym, strat in defaults:
                await self.start(
                    broker_id=broker_id,
                    strategy_id=strat,
                    symbol=sym,
                    interval=interval,
                    poll_seconds=poll_seconds,
                    cooldown_seconds=cooldown_seconds,
                )
                started_ids.append(f"{broker_id}:{sym}")

        return {
            "started_count": len(started_ids),
            "started": started_ids,
            "status": self.status,
        }

    async def stop(self, sleeve_id: Optional[str] = None) -> dict[str, Any]:
        targets = [self._sleeves[sleeve_id]] if sleeve_id and sleeve_id in self._sleeves else list(self._sleeves.values())
        stopped_count = 0
        for sleeve in targets:
            if sleeve.running:
                stopped_count += 1
            sleeve.running = False
            if sleeve.task is not None:
                sleeve.task.cancel()
                try:
                    await sleeve.task
                except asyncio.CancelledError:
                    pass
                sleeve.task = None
        if sleeve_id:
            self._log("INFO", f"Stopped sleeve {sleeve_id}.")
        else:
            self._log("INFO", f"Stopped all automated sleeves ({stopped_count} active).")
        st = self.status
        st["stopped_count"] = stopped_count
        return st
