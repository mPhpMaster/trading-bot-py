from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app


def _make_client(tmp_path: Path) -> TestClient:
    settings = Settings(database_path=str(tmp_path / "test_bot.db"))
    app = create_app(settings)
    return TestClient(app)


def test_api_brokers_backtest_and_paper_order_flow(tmp_path: Path) -> None:
    with _make_client(tmp_path) as client:
        # Health
        assert client.get("/api/health").json() == {"status": "ok"}

        # List brokers
        brokers_resp = client.get("/api/brokers")
        assert brokers_resp.status_code == 200
        broker_ids = [b["id"] for b in brokers_resp.json()["brokers"]]
        assert "binance" in broker_ids
        assert "exness" in broker_ids
        assert "capital" in broker_ids
        assert "paper" in broker_ids

        # Place paper order & verify persisted in SQLite
        order_resp = client.post(
            "/api/brokers/paper/orders",
            json={
                "symbol": "XAUUSD",
                "side": "BUY",
                "order_type": "MARKET",
                "quantity": 0.5,
                "price": 2650.0,
            },
        )
        assert order_resp.status_code == 200
        assert order_resp.json()["order"]["status"] == "FILLED"

        orders_list = client.get("/api/orders").json()["orders"]
        assert len(orders_list) >= 1

        # Cost calculator endpoint
        cost_resp = client.post(
            "/api/cost-calculator",
            json={
                "trade_value_usd": 1000.0,
                "commission_pct": 0.10,
                "trades_per_day": 5,
                "spread_bps": 0.0,
                "days": 30,
            },
        )
        assert cost_resp.status_code == 200
        assert cost_resp.json()["custom"]["daily_cost"] == 10.0
        assert cost_resp.json()["custom"]["period_cost"] == 300.0

        # Multi-broker Backtest (uses offline synthetic XAUUSD quickly)
        bt_resp = client.post(
            "/api/backtest",
            json={
                "broker_id": "exness",
                "strategy_id": "ema_crossover",
                "symbol": "XAUUSD",
                "interval": "1h",
                "limit": 160,
                "initial_capital": 10000.0,
                "risk_per_trade_pct": 1.5,
                "compare_brokers": ["binance", "exness", "capital"],
            },
        )
        assert bt_resp.status_code == 200
        body = bt_resp.json()
        assert len(body["comparison"]) == 3
        assert len(body["result"]["equity_curve"]) == 160

        # Bot step never returns HTTP 500 even if balance is nearly exhausted
        step_resp = client.post(
            "/api/bot/step",
            json={
                "broker_id": "paper",
                "strategy_id": "ema_crossover",
                "symbol": "XAUUSD",
                "interval": "1h",
            },
        )
        assert step_resp.status_code in (200, 400)
        if step_resp.status_code == 200:
            assert "signal" in step_resp.json()
        else:
            assert "detail" in step_resp.json()

        # Closing a missing position returns clean detail without Python KeyError quotes
        missing_close = client.post("/api/brokers/paper/positions/pos-does-not-exist/close")
        assert missing_close.status_code == 404
        detail = missing_close.json()["detail"]
        assert not detail.startswith("'") and not detail.endswith("'")

        # Command Center analytics overview & emergency stop
        overview_resp = client.get("/api/analytics/overview?broker_id=paper&timeframe=1D&activity_window=30m")
        assert overview_resp.status_code == 200
        ov = overview_resp.json()
        assert "account" in ov and "equity_curve" in ov and "trades_tape" in ov
        assert "trade_quality" in ov and "how_trades_ended" in ov and "risk_limits" in ov

        stop_resp = client.post("/api/bot/emergency-stop")
        assert stop_resp.status_code == 200
        assert stop_resp.json()["stopped"] is True

        # Switch binance mode and ensure persistence across restart
        cfg_resp = client.post("/api/brokers/binance/configure", json={"mode": "paper"})
        assert cfg_resp.status_code == 200

    # New app instance using same SQLite DB must restore open paper position & broker mode
    with _make_client(tmp_path) as client2:
        acct = client2.get("/api/brokers/paper/account").json()
        assert len(acct["positions"]) >= 1
        brokers = {b["id"]: b for b in client2.get("/api/brokers").json()["brokers"]}
        assert brokers["binance"]["active_mode"] == "paper"
