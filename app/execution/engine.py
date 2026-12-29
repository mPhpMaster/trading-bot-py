from __future__ import annotations

import asyncio
from datetime import datetime, timezone
from typing import Any, Optional

from app.brokers.registry import BrokerRegistry
from app.database.store import DatabaseStore
from app.models import OrderRequest, OrderSide, OrderType, SignalAction
from app.risk.manager import RiskManager
from app.strategies.registry import get_strategy


class ExecutionEngine:
    """Runs an automated trading strategy loop against any broker in BrokerRegistry."""

    def __init__(self, registry: BrokerRegistry, store: DatabaseStore) -> None:
        self.registry = registry
        self.store = store
        self.risk_manager = RiskManager()
        self._task: Optional[asyncio.Task[Any]] = None
        self._running = False
        self._config: dict[str, Any] = {}
        self._logs: list[dict[str, Any]] = []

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
        del self._logs[60:]

    @property
    def status(self) -> dict[str, Any]:
        return {
            "running": self._running,
            "config": self._config,
            "logs": self._logs[:25],
        }

    async def start(
        self,
        broker_id: str,
        strategy_id: str,
        symbol: str,
        interval: str = "15m",
        poll_seconds: float = 15.0,
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if self._running:
            await self.stop()

        broker = self.registry.get(broker_id)
        if not broker.is_connected:
            await broker.connect()

        strategy = get_strategy(strategy_id, params=params)
        self._running = True
        self._config = {
            "broker_id": broker_id,
            "strategy_id": strategy_id,
            "symbol": symbol.upper(),
            "interval": interval,
            "poll_seconds": poll_seconds,
            "params": strategy.params,
        }
        self._log("INFO", f"Started bot: {strategy.name} on {broker.display_name} ({symbol.upper()} {interval})")

        async def _loop() -> None:
            while self._running:
                try:
                    await self.step_once(broker_id=broker_id, strategy_id=strategy_id, symbol=symbol, interval=interval, params=params)
                except asyncio.CancelledError:
                    break
                except Exception as exc:
                    self._log("ERROR", f"Execution tick failed: {exc}")
                await asyncio.sleep(poll_seconds)

        self._task = asyncio.create_task(_loop())
        return self.status

    async def step_once(
        self,
        broker_id: str,
        strategy_id: str,
        symbol: str,
        interval: str = "15m",
        params: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        broker = self.registry.get(broker_id)
        if not broker.is_connected:
            ok = await broker.connect()
            if not ok:
                msg = broker.last_error or f"تعذر الاتصال بالوسيط {broker.display_name}."
                self._log("ERROR", msg)
                raise PermissionError(msg)

        strategy = get_strategy(strategy_id, params=params)
        rules = await broker.get_trading_rules(symbol)
        candles = await broker.get_candles(symbol, interval=interval, limit=120)
        signal = strategy.generate_signal(symbol=symbol.upper(), candles=candles, allow_short=rules.supports_short)

        self._log(
            "SIGNAL",
            f"{signal.action.value} {symbol.upper()} @ {signal.price} — {signal.reason}",
            signal.metadata,
        )

        executed_order = None
        warning_msg: Optional[str] = None

        if signal.action in (SignalAction.BUY, SignalAction.SELL):
            balances = await broker.get_balance()
            equity = sum(b.total for b in balances)
            available_cash = sum(b.free for b in balances)
            positions = await broker.get_positions()

            # Account for commission buffer (~0.5%) and never exceed free available cash
            usable_capital = min(equity, available_cash * 0.995)
            qty = self.risk_manager.calculate_position_size(
                equity=usable_capital,
                entry_price=signal.price,
                stop_loss=signal.stop_loss,
                rules=rules,
            )

            if qty <= 0:
                warning_msg = (
                    f"الرصيد المتاح غير كافٍ لتنفيذ صفقة جديدة على {symbol.upper()} "
                    f"(المتاح: ${available_cash:,.2f}، الحد الأدنى: ${rules.min_notional:,.2f}) — أغلق بعض المراكز المفتوحة أولاً."
                )
                self._log("WARN", warning_msg)
            else:
                req = OrderRequest(
                    symbol=symbol.upper(),
                    side=OrderSide.BUY if signal.action == SignalAction.BUY else OrderSide.SELL,
                    order_type=OrderType.MARKET,
                    quantity=qty,
                    price=signal.price,
                    stop_loss=signal.stop_loss,
                    take_profit=signal.take_profit,
                )
                ok, reason = self.risk_manager.validate_order(req, equity, positions, rules)
                if ok:
                    try:
                        executed_order = await broker.place_order(req)
                        self.store.save_order(executed_order.model_dump(mode="json"))
                        self.registry.persist_state(self.store)
                        self._log(
                            "ORDER",
                            f"Executed {executed_order.side.value} {executed_order.quantity} {executed_order.symbol} @ {executed_order.price}",
                        )
                    except (ValueError, PermissionError) as exc:
                        warning_msg = str(exc)
                        self._log("WARN", f"تم رفض الأمر من الوسيط: {warning_msg}")
                else:
                    warning_msg = f"منع RiskManager تنفيذ الأمر: {reason}"
                    self._log("WARN", warning_msg)
        elif signal.action == SignalAction.CLOSE:
            positions = await broker.get_positions()
            for pos in positions:
                if pos.symbol.upper() == symbol.upper():
                    try:
                        executed_order = await broker.close_position(pos.id)
                        self.store.save_order(executed_order.model_dump(mode="json"))
                        self.registry.persist_state(self.store)
                        self._log("ORDER", f"Closed position {pos.id} @ {executed_order.price}")
                    except Exception as exc:
                        warning_msg = f"تعذر إغلاق المركز {pos.id}: {exc}"
                        self._log("ERROR", warning_msg)

        return {
            "signal": signal.model_dump(mode="json"),
            "order": executed_order.model_dump(mode="json") if executed_order else None,
            "warning": warning_msg,
        }

    async def stop(self) -> dict[str, Any]:
        self._running = False
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        self._log("INFO", "Bot stopped.")
        return self.status
