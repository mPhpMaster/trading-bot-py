from __future__ import annotations

import asyncio
import csv
import io
import json
from typing import Any, Optional

from fastapi import APIRouter, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.analytics.service import build_command_center_overview
from app.backtesting.engine import BacktestEngine
from app.brokers.binance.spot import BinanceSpotBroker
from app.models import OrderRequest, OrderSide
from app.risk.manager import RiskConfig, estimate_trading_costs
from app.strategies.registry import DEFAULT_OPTIMIZATION_GRIDS, get_strategy, list_strategies

router = APIRouter(prefix="/api", tags=["trading-bot"])


class BrokerConfigureRequest(BaseModel):
    mode: Optional[str] = None
    api_key: Optional[str] = None
    api_secret: Optional[str] = None
    account_id: Optional[str] = None
    identifier: Optional[str] = None
    password: Optional[str] = None
    base_url: Optional[str] = None


class BacktestRequest(BaseModel):
    broker_id: str = "binance"
    strategy_id: str = "ema_crossover"
    symbol: str = "BTCUSDT"
    interval: str = "1h"
    limit: int = Field(default=250, ge=60, le=1000)
    initial_capital: float = Field(default=10000.0, gt=0)
    risk_per_trade_pct: float = Field(default=1.5, gt=0.1, le=20.0)
    params: dict[str, Any] = Field(default_factory=dict)
    compare_brokers: list[str] = Field(default_factory=lambda: ["binance", "exness", "capital"])


class CostCalculatorRequest(BaseModel):
    trade_value_usd: float = Field(default=1000.0, gt=0)
    commission_pct: float = Field(default=0.10, ge=0)
    trades_per_day: int = Field(default=5, ge=1, le=500)
    spread_bps: float = Field(default=0.0, ge=0)
    days: int = Field(default=30, ge=1, le=365)


class BotStartRequest(BaseModel):
    broker_id: str = "paper"
    strategy_id: str = "ema_crossover"
    symbol: str = "BTCUSDT"
    interval: str = "15m"
    poll_seconds: float = Field(default=15.0, ge=3.0, le=3600.0)
    cooldown_seconds: float = Field(default=30.0, ge=0.0, le=86400.0)
    trailing_stop_pct: Optional[float] = Field(default=None, gt=0.0, le=50.0)
    order_type: str = "MARKET"
    post_only: bool = False
    params: dict[str, Any] = Field(default_factory=dict)


class BotStartAllRequest(BaseModel):
    broker_id: str = "paper"
    interval: str = "15m"
    poll_seconds: float = Field(default=15.0, ge=3.0, le=3600.0)
    cooldown_seconds: float = Field(default=30.0, ge=0.0, le=86400.0)


class BotStopRequest(BaseModel):
    sleeve_id: Optional[str] = None


class RiskSettingsRequest(BaseModel):
    risk_per_trade_pct: Optional[float] = Field(default=None, gt=0.05, le=25.0)
    max_position_pct: Optional[float] = Field(default=None, gt=1.0, le=100.0)
    max_open_positions: Optional[int] = Field(default=None, ge=1, le=50)
    max_daily_drawdown_pct: Optional[float] = Field(default=None, gt=0.1, le=50.0)


class NotificationSettingsRequest(BaseModel):
    enabled: Optional[bool] = None
    telegram_bot_token: Optional[str] = None
    telegram_chat_id: Optional[str] = None
    discord_webhook_url: Optional[str] = None
    notify_on_order: Optional[bool] = None
    notify_on_sl_tp: Optional[bool] = None
    notify_on_risk_lock: Optional[bool] = None


class ResetPaperRequest(BaseModel):
    initial_balance: float = Field(default=10000.0, gt=0)


class BacktestOptimizeRequest(BaseModel):
    broker_id: str = "binance"
    strategy_id: str = "ema_crossover"
    symbol: str = "BTCUSDT"
    interval: str = "1h"
    limit: int = Field(default=250, ge=60, le=1000)
    initial_capital: float = Field(default=10000.0, gt=0)
    risk_per_trade_pct: float = Field(default=1.5, gt=0.1, le=20.0)


class BrokerVerifyRequest(BaseModel):
    symbol: str = "BTCUSDT"


class OcoOrderRequest(BaseModel):
    symbol: str = "BTCUSDT"
    side: OrderSide = OrderSide.SELL
    quantity: float = Field(..., gt=0)
    take_profit: float = Field(..., gt=0)
    stop_loss: float = Field(..., gt=0)
    stop_limit_price: Optional[float] = Field(default=None, gt=0)


class AiSettingsRequest(BaseModel):
    enabled: Optional[bool] = None
    provider: Optional[str] = None
    model: Optional[str] = None
    api_key: Optional[str] = None
    base_url: Optional[str] = None
    min_confidence: Optional[float] = Field(default=None, ge=0.1, le=1.0)


def _clean_err(exc: Exception) -> str:
    """Extract clean error text without Python KeyError wrapping quotes."""
    if exc.args:
        return str(exc.args[0])
    return str(exc)


@router.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok", "service": "multi-broker-trading-bot"}


@router.get("/brokers")
async def list_brokers(request: Request) -> dict[str, Any]:
    registry = request.app.state.registry
    return {
        "brokers": [b.model_dump(mode="json") for b in registry.list_infos()],
        "config_export": registry.export_config(),
    }


@router.post("/brokers/{broker_id}/configure")
async def configure_broker(
    broker_id: str,
    payload: BrokerConfigureRequest,
    request: Request,
) -> dict[str, Any]:
    registry = request.app.state.registry
    try:
        broker = registry.get(broker_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=_clean_err(exc)) from exc

    broker.configure(**payload.model_dump(exclude_none=True))
    registry.persist_state(request.app.state.store)
    return {"broker": broker.get_info().model_dump(mode="json")}


@router.post("/brokers/{broker_id}/connect")
async def connect_broker(broker_id: str, request: Request) -> dict[str, Any]:
    registry = request.app.state.registry
    try:
        broker = registry.get(broker_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=_clean_err(exc)) from exc

    connected = await broker.connect()
    return {
        "connected": connected,
        "broker": broker.get_info().model_dump(mode="json"),
    }


@router.post("/brokers/{broker_id}/disconnect")
async def disconnect_broker(broker_id: str, request: Request) -> dict[str, Any]:
    registry = request.app.state.registry
    try:
        broker = registry.get(broker_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=_clean_err(exc)) from exc

    await broker.disconnect()
    return {"broker": broker.get_info().model_dump(mode="json")}


@router.post("/brokers/{broker_id}/verify")
async def verify_broker(
    broker_id: str,
    request: Request,
    payload: Optional[BrokerVerifyRequest] = None,
) -> dict[str, Any]:
    registry = request.app.state.registry
    try:
        broker = registry.get(broker_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=_clean_err(exc)) from exc

    sym = payload.symbol if payload else "BTCUSDT"
    report = await broker.verify_connection(symbol=sym)
    return {
        "report": report,
        "broker": broker.get_info().model_dump(mode="json"),
    }


@router.post("/brokers/{broker_id}/oco")
async def create_oco_order(
    broker_id: str,
    payload: OcoOrderRequest,
    request: Request,
) -> dict[str, Any]:
    registry = request.app.state.registry
    try:
        broker = registry.get(broker_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=_clean_err(exc)) from exc

    if not isinstance(broker, BinanceSpotBroker):
        raise HTTPException(
            status_code=400,
            detail="Native Spot OCO orders are supported on the Binance Spot broker.",
        )
    try:
        oco = await broker.place_oco_order(
            symbol=payload.symbol,
            side=payload.side,
            quantity=payload.quantity,
            take_profit=payload.take_profit,
            stop_loss=payload.stop_loss,
            stop_limit_price=payload.stop_limit_price,
        )
    except (ValueError, PermissionError) as exc:
        raise HTTPException(status_code=400, detail=_clean_err(exc)) from exc
    registry.persist_state(request.app.state.store)
    return {"oco": oco}


@router.get("/brokers/{broker_id}/account")
async def get_broker_account(broker_id: str, request: Request) -> dict[str, Any]:
    registry = request.app.state.registry
    try:
        broker = registry.get(broker_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=_clean_err(exc)) from exc

    if not broker.is_connected:
        await broker.connect()

    balances = await broker.get_balance()
    positions = await broker.get_positions()
    markets = await broker.get_markets()
    return {
        "broker": broker.get_info().model_dump(mode="json"),
        "balances": [b.model_dump(mode="json") for b in balances],
        "positions": [p.model_dump(mode="json") for p in positions],
        "markets": [m.model_dump(mode="json") for m in markets],
    }


@router.get("/brokers/{broker_id}/candles")
async def get_candles(
    broker_id: str,
    symbol: str = "BTCUSDT",
    interval: str = "1h",
    limit: int = 120,
    request: Request = None,  # type: ignore[assignment]
) -> dict[str, Any]:
    registry = request.app.state.registry
    try:
        broker = registry.get(broker_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=_clean_err(exc)) from exc

    candles = await broker.get_candles(symbol=symbol, interval=interval, limit=limit)
    rules = await broker.get_trading_rules(symbol)
    return {
        "broker_id": broker_id,
        "symbol": symbol.upper(),
        "interval": interval,
        "rules": rules.model_dump(mode="json"),
        "candles": [c.model_dump(mode="json") for c in candles],
    }


@router.post("/brokers/{broker_id}/orders")
async def create_order(
    broker_id: str,
    order: OrderRequest,
    request: Request,
) -> dict[str, Any]:
    registry = request.app.state.registry
    store = request.app.state.store
    try:
        broker = registry.get(broker_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=_clean_err(exc)) from exc

    if not broker.is_connected:
        ok = await broker.connect()
        if not ok:
            raise HTTPException(
                status_code=400,
                detail=broker.last_error or f"Unable to connect to {broker.display_name}.",
            )

    try:
        result = await broker.place_order(order)
    except (ValueError, PermissionError, KeyError) as exc:
        raise HTTPException(status_code=400, detail=_clean_err(exc)) from exc

    store.save_order(result.model_dump(mode="json"))
    registry.persist_state(store)
    return {"order": result.model_dump(mode="json")}


@router.post("/brokers/{broker_id}/positions/{position_id}/close")
async def close_position(
    broker_id: str,
    position_id: str,
    request: Request,
) -> dict[str, Any]:
    registry = request.app.state.registry
    store = request.app.state.store
    try:
        broker = registry.get(broker_id)
        order = await broker.close_position(position_id)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=_clean_err(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=_clean_err(exc)) from exc

    store.save_order(order.model_dump(mode="json"))
    registry.persist_state(store)
    return {"order": order.model_dump(mode="json")}


@router.post("/brokers/{broker_id}/reset-paper")
async def reset_paper_account(
    broker_id: str,
    payload: ResetPaperRequest,
    request: Request,
) -> dict[str, Any]:
    registry = request.app.state.registry
    store = request.app.state.store
    try:
        state = registry.reset_paper(broker_id, store=store, initial_balance=payload.initial_balance)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=_clean_err(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=_clean_err(exc)) from exc
    return {"reset": True, "state": state}


@router.get("/orders")
async def list_orders(
    request: Request,
    limit: int = 50,
    broker_id: Optional[str] = None,
) -> dict[str, Any]:
    return {"orders": request.app.state.store.list_orders(limit=limit, broker=broker_id)}


@router.get("/strategies")
async def get_strategies() -> dict[str, Any]:
    return {"strategies": list_strategies()}


@router.post("/backtest")
async def run_backtest(payload: BacktestRequest, request: Request) -> dict[str, Any]:
    registry = request.app.state.registry
    store = request.app.state.store

    try:
        primary_broker = registry.get(payload.broker_id)
        strategy = get_strategy(payload.strategy_id, params=payload.params)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=_clean_err(exc)) from exc

    # Fetch shared historical candles once so multi-broker comparison is apples-to-apples
    candles = await primary_broker.get_candles(
        symbol=payload.symbol,
        interval=payload.interval,
        limit=payload.limit,
    )
    if len(candles) < 40:
        raise HTTPException(status_code=400, detail="Insufficient candles returned for backtesting.")

    engine = BacktestEngine(RiskConfig(risk_per_trade_pct=payload.risk_per_trade_pct))
    primary_rules = await primary_broker.get_trading_rules(payload.symbol)
    primary_res = engine.run(
        broker_id=payload.broker_id,
        strategy=strategy,
        symbol=payload.symbol,
        interval=payload.interval,
        candles=candles,
        rules=primary_rules,
        initial_capital=payload.initial_capital,
    )
    store.save_backtest_run(primary_res.__dict__)

    comparison: list[dict[str, Any]] = []
    for cmp_id in payload.compare_brokers:
        try:
            cmp_broker = registry.get(cmp_id)
            cmp_rules = await cmp_broker.get_trading_rules(payload.symbol)
            cmp_res = engine.run(
                broker_id=cmp_id,
                strategy=strategy,
                symbol=payload.symbol,
                interval=payload.interval,
                candles=candles,
                rules=cmp_rules,
                initial_capital=payload.initial_capital,
            )
            comparison.append(
                {
                    "broker_id": cmp_id,
                    "broker_name": cmp_broker.display_name,
                    "supports_short": cmp_rules.supports_short,
                    "taker_fee_pct": round(cmp_rules.taker_fee * 100, 4),
                    "spread_bps": cmp_rules.typical_spread_bps,
                    "final_equity": cmp_res.final_equity,
                    "net_profit": cmp_res.net_profit,
                    "return_pct": cmp_res.return_pct,
                    "total_fees": cmp_res.total_fees,
                    "total_trades": cmp_res.total_trades,
                    "win_rate_pct": cmp_res.win_rate_pct,
                    "max_drawdown_pct": cmp_res.max_drawdown_pct,
                    "sharpe_ratio": cmp_res.sharpe_ratio,
                }
            )
        except KeyError:
            continue

    return {
        "result": primary_res.__dict__,
        "comparison": comparison,
    }


@router.get("/backtest/history")
async def backtest_history(request: Request, limit: int = 20) -> dict[str, Any]:
    return {"runs": request.app.state.store.list_backtest_runs(limit=limit)}


@router.post("/backtest/optimize")
async def optimize_backtest(payload: BacktestOptimizeRequest, request: Request) -> dict[str, Any]:
    registry = request.app.state.registry
    try:
        broker = registry.get(payload.broker_id)
        grid = DEFAULT_OPTIMIZATION_GRIDS.get(payload.strategy_id)
        if not grid:
            raise KeyError(f"No optimization grid defined for strategy '{payload.strategy_id}'.")
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=_clean_err(exc)) from exc

    candles = await broker.get_candles(symbol=payload.symbol, interval=payload.interval, limit=payload.limit)
    if len(candles) < 60:
        raise HTTPException(status_code=400, detail="Insufficient candles returned for optimization.")

    rules = await broker.get_trading_rules(payload.symbol)
    engine = BacktestEngine(RiskConfig(risk_per_trade_pct=payload.risk_per_trade_pct))
    ranked = engine.optimize(
        broker_id=payload.broker_id,
        strategy_factory=lambda p: get_strategy(payload.strategy_id, params=p),
        param_grid=grid,
        symbol=payload.symbol,
        interval=payload.interval,
        candles=candles,
        rules=rules,
        initial_capital=payload.initial_capital,
    )
    return {
        "strategy_id": payload.strategy_id,
        "symbol": payload.symbol.upper(),
        "interval": payload.interval,
        "tested": len(ranked),
        "top_results": ranked[:8],
    }


@router.post("/cost-calculator")
async def cost_calculator(payload: CostCalculatorRequest) -> dict[str, Any]:
    custom = estimate_trading_costs(
        trade_value_usd=payload.trade_value_usd,
        commission_pct=payload.commission_pct,
        trades_per_day=payload.trades_per_day,
        spread_bps=payload.spread_bps,
        days=payload.days,
    )
    presets = {
        "binance_spot": estimate_trading_costs(payload.trade_value_usd, 0.10, payload.trades_per_day, 1.5, payload.days),
        "exness_raw": estimate_trading_costs(payload.trade_value_usd, 0.035, payload.trades_per_day, 3.0, payload.days),
        "capital_cfd": estimate_trading_costs(payload.trade_value_usd, 0.0, payload.trades_per_day, 4.5, payload.days),
    }
    return {"custom": custom, "presets": presets}


@router.get("/bot/status")
async def bot_status(request: Request) -> dict[str, Any]:
    return request.app.state.execution.status


@router.post("/bot/start")
async def bot_start(payload: BotStartRequest, request: Request) -> dict[str, Any]:
    try:
        return await request.app.state.execution.start(
            broker_id=payload.broker_id,
            strategy_id=payload.strategy_id,
            symbol=payload.symbol,
            interval=payload.interval,
            poll_seconds=payload.poll_seconds,
            params=payload.params,
            cooldown_seconds=payload.cooldown_seconds,
            trailing_stop_pct=payload.trailing_stop_pct,
            order_type=payload.order_type,
            post_only=payload.post_only,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=_clean_err(exc)) from exc
    except (ValueError, PermissionError) as exc:
        raise HTTPException(status_code=400, detail=_clean_err(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"تعذر تشغيل البوت: {exc}") from exc


@router.post("/bot/step")
async def bot_step(payload: BotStartRequest, request: Request) -> dict[str, Any]:
    try:
        return await request.app.state.execution.step_once(
            broker_id=payload.broker_id,
            strategy_id=payload.strategy_id,
            symbol=payload.symbol,
            interval=payload.interval,
            params=payload.params,
            cooldown_seconds=payload.cooldown_seconds,
            trailing_stop_pct=payload.trailing_stop_pct,
            order_type=payload.order_type,
            post_only=payload.post_only,
            enforce_dedupe=False,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=_clean_err(exc)) from exc
    except (ValueError, PermissionError) as exc:
        raise HTTPException(status_code=400, detail=_clean_err(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"تعذر فحص الإشارة: {exc}") from exc


@router.post("/bot/stop")
async def bot_stop(
    request: Request,
    payload: Optional[BotStopRequest] = None,
) -> dict[str, Any]:
    sleeve_id = payload.sleeve_id if payload else None
    return await request.app.state.execution.stop(sleeve_id=sleeve_id)


@router.get("/bot/sleeves")
async def bot_sleeves(request: Request) -> dict[str, Any]:
    return {"sleeves": request.app.state.execution.status["sleeves"]}


@router.get("/settings/risk")
async def get_risk_settings(request: Request) -> dict[str, Any]:
    return {"risk": request.app.state.execution.get_risk_config()}


@router.put("/settings/risk")
async def update_risk_settings(payload: RiskSettingsRequest, request: Request) -> dict[str, Any]:
    updated = request.app.state.execution.update_risk_config(payload.model_dump(exclude_none=True))
    return {"risk": updated}


@router.get("/settings/notifications")
async def get_notification_settings(request: Request) -> dict[str, Any]:
    return {"notifications": request.app.state.notifier.get_public_config()}


@router.put("/settings/notifications")
async def update_notification_settings(
    payload: NotificationSettingsRequest,
    request: Request,
) -> dict[str, Any]:
    updated = request.app.state.notifier.update_config(payload.model_dump(exclude_none=True))
    return {"notifications": updated}


@router.post("/notifications/test")
async def test_notification(request: Request) -> dict[str, Any]:
    res = await request.app.state.notifier.send(
        title="Multi-Broker Trading Bot · Test Alert",
        message="Alerts are connected and working properly.",
        event_type="order",
        force=True,
    )
    if not res.get("sent"):
        raise HTTPException(
            status_code=400,
            detail=res.get("reason") or "Failed to send test alert. Check webhook/bot token.",
        )
    return res


@router.get("/settings/ai")
async def get_ai_settings(request: Request) -> dict[str, Any]:
    return {"ai": request.app.state.ai_advisor.get_public_config()}


@router.put("/settings/ai")
async def update_ai_settings(payload: AiSettingsRequest, request: Request) -> dict[str, Any]:
    updated = request.app.state.ai_advisor.update_config(payload.model_dump(exclude_none=True))
    return {"ai": updated}


@router.post("/settings/ai/test")
async def test_ai_settings(request: Request) -> dict[str, Any]:
    res = await request.app.state.ai_advisor.test_connection()
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("reason") or "AI connection test failed.")
    return res


@router.get("/export/orders.csv")
async def export_orders_csv(
    request: Request,
    broker_id: Optional[str] = None,
    limit: int = 1000,
) -> Response:
    orders = request.app.state.store.list_orders(limit=min(limit, 5000), broker=broker_id)
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "id",
            "created_at",
            "broker",
            "symbol",
            "side",
            "order_type",
            "quantity",
            "price",
            "commission",
            "status",
            "realized_pnl",
            "exit_reason",
            "oco_order_list_id",
        ]
    )
    for row in orders:
        raw: dict[str, Any] = {}
        try:
            parsed = json.loads(row.get("raw_json") or "{}")
            if isinstance(parsed, dict):
                raw = parsed
        except Exception:
            pass
        writer.writerow(
            [
                row.get("id", ""),
                row.get("created_at", ""),
                row.get("broker", ""),
                row.get("symbol", ""),
                row.get("side", ""),
                row.get("order_type", ""),
                row.get("quantity", 0),
                row.get("price", 0),
                row.get("commission", 0),
                row.get("status", ""),
                raw.get("realized_pnl", ""),
                raw.get("exit_reason", ""),
                raw.get("oco_order_list_id", ""),
            ]
        )
    filename = f"trades_{broker_id or 'all'}.csv"
    return Response(
        content=buf.getvalue().encode("utf-8-sig"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/export/backtest-history.csv")
async def export_backtest_history_csv(request: Request, limit: int = 200) -> Response:
    runs = request.app.state.store.list_backtest_runs(limit=min(limit, 1000))
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "id",
            "created_at",
            "broker",
            "strategy",
            "symbol",
            "interval",
            "initial_capital",
            "final_equity",
            "return_pct",
            "total_fees",
            "total_trades",
            "win_rate_pct",
            "max_drawdown_pct",
        ]
    )
    for run in runs:
        writer.writerow(
            [
                run.get("id", ""),
                run.get("created_at", ""),
                run.get("broker", ""),
                run.get("strategy", ""),
                run.get("symbol", ""),
                run.get("interval", ""),
                run.get("initial_capital", 0),
                run.get("final_equity", 0),
                run.get("return_pct", 0),
                run.get("total_fees", 0),
                run.get("total_trades", 0),
                run.get("win_rate_pct", 0),
                run.get("max_drawdown_pct", 0),
            ]
        )
    return Response(
        content=buf.getvalue().encode("utf-8-sig"),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="backtest_history.csv"'},
    )


@router.post("/bot/start-all")
async def bot_start_all(
    request: Request,
    payload: Optional[BotStartAllRequest] = None,
) -> dict[str, Any]:
    req = payload or BotStartAllRequest()
    try:
        return await request.app.state.execution.start_all(
            broker_id=req.broker_id,
            interval=req.interval,
            poll_seconds=req.poll_seconds,
            cooldown_seconds=req.cooldown_seconds,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=_clean_err(exc)) from exc
    except (ValueError, PermissionError) as exc:
        raise HTTPException(status_code=400, detail=_clean_err(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=f"تعذر تشغيل البوت: {exc}") from exc


@router.post("/bot/emergency-stop")
async def bot_emergency_stop(request: Request) -> dict[str, Any]:
    status = await request.app.state.execution.stop()
    return {
        "stopped": True,
        "stopped_count": int(status.get("stopped_count", 0)),
        "status": status,
    }


@router.get("/analytics/overview")
async def analytics_overview(
    request: Request,
    broker_id: str = "paper",
    timeframe: str = "1D",
    activity_window: str = "30m",
) -> dict[str, Any]:
    try:
        return await build_command_center_overview(
            broker_id=broker_id,
            timeframe=timeframe,
            activity_window=activity_window,
            registry=request.app.state.registry,
            store=request.app.state.store,
            execution=request.app.state.execution,
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=_clean_err(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=400, detail=_clean_err(exc)) from exc


@router.websocket("/ws/market/{broker_id}/{symbol}")
async def ws_market_stream(websocket: WebSocket, broker_id: str, symbol: str) -> None:
    await websocket.accept()
    registry = websocket.app.state.registry
    try:
        broker = registry.get(broker_id)
    except KeyError:
        await websocket.send_json({"error": f"Unknown broker: {broker_id}"})
        await websocket.close()
        return

    queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=50)

    async def on_tick(tick: dict[str, Any]) -> None:
        if not queue.full():
            await queue.put(tick)

    task = await broker.subscribe_market(symbol=symbol, callback=on_tick, interval="1m")
    try:
        while True:
            tick = await queue.get()
            await websocket.send_json(tick)
    except WebSocketDisconnect:
        pass
    finally:
        if task is not None and hasattr(task, "cancel"):
            task.cancel()
