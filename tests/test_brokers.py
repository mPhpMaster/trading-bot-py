from __future__ import annotations

import pytest

from app.brokers.binance.spot import BinanceSpotBroker
from app.brokers.capital.api import CapitalApiBroker
from app.brokers.exness.api import ExnessApiBroker
from app.brokers.paper import PaperBroker
from app.brokers.registry import BrokerRegistry
from app.models import BrokerMode, OrderRequest, OrderSide, OrderType


@pytest.mark.asyncio
async def test_paper_broker_buy_and_close_lifecycle() -> None:
    broker = PaperBroker(
        initial_balance=10000.0,
        commission_rate=0.001,
        slippage_bps=0.0,
        use_live_prices=False,
    )
    assert await broker.connect() is True

    order = await broker.place_order(
        OrderRequest(
            symbol="BTCUSDT",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=0.05,
            price=50000.0,
        )
    )
    assert order.filled_quantity == 0.05
    assert order.commission == pytest.approx(2.5, rel=1e-4)

    positions = await broker.get_positions()
    assert len(positions) == 1
    assert positions[0].symbol == "BTCUSDT"

    close_order = await broker.close_position(positions[0].id)
    assert close_order.side == OrderSide.SELL
    assert len(await broker.get_positions()) == 0
    await broker.disconnect()


@pytest.mark.asyncio
async def test_paper_broker_blocks_short_in_spot_mode() -> None:
    broker = PaperBroker(supports_short=False, use_live_prices=False)
    await broker.connect()
    with pytest.raises(ValueError, match="Short selling is disabled"):
        await broker.place_order(
            OrderRequest(
                symbol="BTCUSDT",
                side=OrderSide.SELL,
                order_type=OrderType.MARKET,
                quantity=0.01,
                price=50000.0,
            )
        )
    await broker.disconnect()


def test_binance_spot_hmac_signing_and_mode_urls() -> None:
    testnet_broker = BinanceSpotBroker(
        mode=BrokerMode.TESTNET,
        api_key="test_key",
        api_secret="test_secret",
    )
    assert "testnet.binance.vision" in testnet_broker.base_url
    signed = testnet_broker._sign_params({"symbol": "BTCUSDT", "side": "BUY"})
    assert "signature=" in signed
    assert "timestamp=" in signed

    testnet_broker.configure(mode="live")
    assert "api.binance.com" in testnet_broker.base_url


def test_capital_session_expiry_before_10_minutes() -> None:
    broker = CapitalApiBroker(mode=BrokerMode.DEMO)
    assert broker.is_session_expired(now=1000.0) is True

    broker._cst = "cst_token"
    broker._security_token = "sec_token"
    broker._last_activity_ts = 1000.0

    # Active at 8 minutes (480s)
    assert broker.is_session_expired(now=1480.0) is False
    # Proactively expired at 9 minutes (540s) before Capital.com's 10m hard timeout
    assert broker.is_session_expired(now=1541.0) is True


@pytest.mark.asyncio
async def test_exness_paper_mode_supports_forex_and_shorting() -> None:
    broker = ExnessApiBroker(mode=BrokerMode.PAPER)
    assert await broker.connect() is True
    order = await broker.place_order(
        OrderRequest(
            symbol="XAUUSD",
            side=OrderSide.SELL,
            order_type=OrderType.MARKET,
            quantity=1.0,
            price=2650.0,
        )
    )
    assert order.broker == "exness"
    assert order.side == OrderSide.SELL
    await broker.disconnect()


def test_broker_registry_lists_all_platforms() -> None:
    registry = BrokerRegistry()
    ids = {b.id for b in registry.list_infos()}
    assert {"binance", "binance_futures", "exness", "capital", "paper"}.issubset(ids)


@pytest.mark.asyncio
async def test_paper_auto_sl_tp_and_trailing_stop() -> None:
    broker = PaperBroker(initial_balance=10000.0, commission_rate=0.0, slippage_bps=0.0, use_live_prices=False)
    await broker.connect()

    # Open BUY with TP=110 and 2% trailing stop
    await broker.place_order(
        OrderRequest(
            symbol="SOLUSDT",
            side=OrderSide.BUY,
            order_type=OrderType.MARKET,
            quantity=10.0,
            price=100.0,
            stop_loss=95.0,
            take_profit=115.0,
            trailing_stop_pct=2.0,
        )
    )
    # Price rallies to 110 -> trailing stop ratchets up to 107.8
    assert await broker.check_sl_tp({"SOLUSDT": 110.0}) == []
    pos = (await broker.get_positions())[0]
    assert pos.stop_loss == pytest.approx(107.8, rel=1e-4)

    # Price pulls back to 107.5 -> trailing stop triggers auto-close!
    closed = await broker.check_sl_tp({"SOLUSDT": 107.5})
    assert len(closed) == 1
    assert closed[0].raw["exit_reason"] == "stop"
    assert closed[0].raw["realized_pnl"] == pytest.approx(75.0, rel=1e-4)
    assert len(await broker.get_positions()) == 0
    await broker.disconnect()


def test_binance_exchange_info_and_futures_prefixes() -> None:
    from app.brokers.binance.futures import BinanceFuturesBroker

    sample_exchange_info = {
        "symbols": [
            {
                "symbol": "SOLUSDT",
                "filters": [
                    {"filterType": "LOT_SIZE", "minQty": "0.01", "maxQty": "9000", "stepSize": "0.01"},
                    {"filterType": "PRICE_FILTER", "tickSize": "0.01"},
                    {"filterType": "NOTIONAL", "minNotional": "5.0"},
                ],
            }
        ]
    }
    rules = BinanceSpotBroker.parse_exchange_info_rules("SOLUSDT", sample_exchange_info)
    assert rules.step_size == 0.01
    assert rules.min_qty == 0.01
    assert rules.min_notional == 5.0

    fut = BinanceFuturesBroker(mode=BrokerMode.TESTNET)
    assert fut.API_PREFIX == "/fapi/v1"
    assert fut.ACCOUNT_PREFIX == "/fapi/v2"
    assert "testnet.binancefuture.com" in fut.base_url


def test_capital_iso_timestamp_and_exness_client_refresh() -> None:
    ts_ms = CapitalApiBroker.parse_snapshot_ts("2026-12-28T10:00:00")
    assert ts_ms > 1_700_000_000_000

    exness = ExnessApiBroker(mode=BrokerMode.DEMO, api_key="old_key")
    exness._http = object()  # type: ignore[assignment]
    exness.configure(api_key="new_key")
    assert exness._http is None
    assert exness.api_key == "new_key"


@pytest.mark.asyncio
async def test_binance_step_snapping_and_oco_payload() -> None:
    from app.models import TradingRules

    assert BinanceSpotBroker.snap_to_step(0.123456, 0.001) == "0.123"
    assert BinanceSpotBroker.snap_to_step(65123.459, 0.01) == "65123.45"

    broker = BinanceSpotBroker(mode=BrokerMode.TESTNET, api_key="k", api_secret="s")
    rules = TradingRules(symbol="BTCUSDT", min_qty=0.0001, step_size=0.0001, tick_size=0.01, min_notional=10.0)
    params = broker.build_oco_params(
        symbol="BTCUSDT",
        side=OrderSide.SELL,
        quantity=0.05129,
        take_profit=55000.556,
        stop_loss=48000.129,
        rules=rules,
    )
    assert params["symbol"] == "BTCUSDT"
    assert params["side"] == "SELL"
    assert params["quantity"] == "0.0512"
    assert params["aboveType"] == "LIMIT_MAKER"
    assert params["abovePrice"] == "55000.55"
    assert params["belowType"] == "STOP_LOSS_LIMIT"
    assert params["belowStopPrice"] == "48000.12"
    assert float(params["belowPrice"]) <= float(params["belowStopPrice"])
    assert params["belowTimeInForce"] == "GTC"

    with pytest.raises(ValueError, match="strictly greater"):
        broker.build_oco_params(
            symbol="BTCUSDT",
            side=OrderSide.SELL,
            quantity=0.05,
            take_profit=47000.0,
            stop_loss=48000.0,
            rules=rules,
        )

    # PAPER mode OCO attaches SL/TP directly to open position
    paper_binance = BinanceSpotBroker(mode=BrokerMode.PAPER)
    paper_binance._paper_delegate.use_live_prices = False
    await paper_binance.connect()
    await paper_binance.place_order(
        OrderRequest(symbol="BTCUSDT", side=OrderSide.BUY, order_type=OrderType.MARKET, quantity=0.05, price=50000.0)
    )
    oco_res = await paper_binance.place_oco_order(
        symbol="BTCUSDT", side=OrderSide.SELL, quantity=0.05, take_profit=54000.0, stop_loss=48000.0
    )
    assert oco_res["attached_to_paper_position"] is True
    pos = (await paper_binance.get_positions())[0]
    assert pos.take_profit == 54000.0 and pos.stop_loss == 48000.0
    await paper_binance.disconnect()


@pytest.mark.asyncio
async def test_ai_decision_strategy_and_json_parser() -> None:
    from app.ai.advisor import AIAdvisor
    from app.strategies.ai_decision import AIDecisionStrategy

    paper = PaperBroker(use_live_prices=False)
    candles = await paper.get_candles("BTCUSDT", interval="1h", limit=120)
    strat = AIDecisionStrategy()
    sig = strat.generate_signal("BTCUSDT", candles, allow_short=True)
    assert sig.symbol == "BTCUSDT"
    assert sig.price > 0
    assert "quant_score" in sig.metadata

    parsed = AIAdvisor._extract_json_object('```json\n{"action": "BUY", "confidence": 0.82, "reason": "Strong trend"}\n```')
    assert parsed["action"] == "BUY"
    assert parsed["confidence"] == 0.82
