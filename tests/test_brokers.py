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
    assert {"binance", "exness", "capital", "paper"}.issubset(ids)
