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
        health_body = client.get("/api/health").json()
        assert health_body["status"] == "ok"
        assert health_body["service"] == "multi-broker-trading-bot"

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

        # Risk settings persistence + Backtest optimizer + Multi-symbol sleeves + Paper Reset
        r_upd = client2.put(
            "/api/settings/risk",
            json={"risk_per_trade_pct": 2.0, "max_open_positions": 8, "max_daily_drawdown_pct": 4.0},
        )
        assert r_upd.status_code == 200
        assert r_upd.json()["risk"]["risk_per_trade_pct"] == 2.0

        opt = client2.post(
            "/api/backtest/optimize",
            json={
                "broker_id": "exness",
                "strategy_id": "bollinger_breakout",
                "symbol": "XAUUSD",
                "interval": "1h",
                "limit": 120,
            },
        )
        assert opt.status_code == 200
        assert len(opt.json()["top_results"]) > 0

        # Start 2 parallel sleeves and verify both run simultaneously
        s1 = client2.post("/api/bot/start", json={"broker_id": "paper", "strategy_id": "ema_crossover", "symbol": "XAUUSD", "interval": "1h"})
        s2 = client2.post("/api/bot/start", json={"broker_id": "paper", "strategy_id": "trend_pullback", "symbol": "EURUSD", "interval": "1h"})
        assert s1.status_code == 200 and s2.status_code == 200
        assert s2.json()["active_count"] == 2

        # Stop only XAUUSD sleeve; EURUSD remains running
        stop_one = client2.post("/api/bot/stop", json={"sleeve_id": "paper:XAUUSD"})
        assert stop_one.status_code == 200
        assert stop_one.json()["active_count"] == 1
        em_stop = client2.post("/api/bot/emergency-stop")
        assert em_stop.status_code == 200
        assert em_stop.json()["stopped_count"] == 1

        # Start All resumes configured sleeves
        start_all = client2.post("/api/bot/start-all", json={"broker_id": "paper"})
        assert start_all.status_code == 200
        assert start_all.json()["started_count"] >= 2
        client2.post("/api/bot/emergency-stop")

        # Reset Paper account
        rst = client2.post("/api/brokers/paper/reset-paper", json={"initial_balance": 10000.0})
        assert rst.status_code == 200
        assert len(client2.get("/api/brokers/paper/account").json()["positions"]) == 0

        # Broker live diagnostic verify endpoint
        ver = client2.post("/api/brokers/paper/verify", json={"symbol": "XAUUSD"})
        assert ver.status_code == 200
        assert ver.json()["report"]["overall_ok"] is True
        assert len(ver.json()["report"]["checks"]) >= 4

        # Binance PAPER mode OCO endpoint
        oco = client2.post(
            "/api/brokers/binance/oco",
            json={
                "symbol": "BTCUSDT",
                "side": "SELL",
                "quantity": 0.05,
                "take_profit": 55000.0,
                "stop_loss": 48000.0,
            },
        )
        assert oco.status_code == 200
        assert oco.json()["oco"]["mode"] == "paper"

        # CSV export endpoints (orders + backtest history) with UTF-8 BOM
        orders_csv = client2.get("/api/export/orders.csv")
        assert orders_csv.status_code == 200
        assert "text/csv" in orders_csv.headers["content-type"]
        assert "id,created_at,broker,symbol" in orders_csv.content.decode("utf-8-sig")

        bt_csv = client2.get("/api/export/backtest-history.csv")
        assert bt_csv.status_code == 200
        assert "id,created_at,broker,strategy" in bt_csv.content.decode("utf-8-sig")
        assert "ema_crossover" in bt_csv.content.decode("utf-8-sig")

        # AI Decision Strategy registered + backtestable + AI settings persisted
        strat_ids = [s["id"] for s in client2.get("/api/strategies").json()["strategies"]]
        assert "ai_decision" in strat_ids

        ai_bt = client2.post(
            "/api/backtest",
            json={
                "broker_id": "exness",
                "strategy_id": "ai_decision",
                "symbol": "XAUUSD",
                "interval": "1h",
                "limit": 120,
                "compare_brokers": ["exness"],
            },
        )
        assert ai_bt.status_code == 200

        ai_upd = client2.put(
            "/api/settings/ai",
            json={
                "enabled": False,
                "provider": "gemini",
                "model": "gemini-2.0-flash",
                "api_key": "dummy-secret-key",
                "min_confidence": 0.65,
            },
        )
        assert ai_upd.status_code == 200
        assert ai_upd.json()["ai"]["api_key_set"] is True
        assert ai_upd.json()["ai"]["min_confidence"] == 0.65
        assert "dummy-secret-key" not in str(ai_upd.json())


def test_optional_api_auth_token_guard(tmp_path: Path) -> None:
    settings = Settings(database_path=str(tmp_path / "auth_bot.db"), api_auth_token="secret-xyz")
    with TestClient(create_app(settings)) as client:
        # Read endpoints stay accessible
        assert client.get("/api/health").status_code == 200
        # Write endpoint without token is rejected with 401
        unauth = client.put("/api/settings/risk", json={"risk_per_trade_pct": 1.5})
        assert unauth.status_code == 401
        # Write endpoint with Bearer token succeeds
        auth = client.put(
            "/api/settings/risk",
            json={"risk_per_trade_pct": 1.5},
            headers={"Authorization": "Bearer secret-xyz"},
        )
        assert auth.status_code == 200
        # Write endpoint with X-API-Key header (used by frontend Settings UI) also succeeds
        auth_key = client.put(
            "/api/settings/risk",
            json={"risk_per_trade_pct": 1.8},
            headers={"X-API-Key": "secret-xyz"},
        )
        assert auth_key.status_code == 200
