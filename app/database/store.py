from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


class DatabaseStore:
    """Lightweight SQLite store for executed orders, backtest runs, and persistent app state."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=5.0)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA busy_timeout=5000")
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS orders (
                    id TEXT PRIMARY KEY,
                    broker TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    side TEXT NOT NULL,
                    order_type TEXT NOT NULL,
                    quantity REAL NOT NULL,
                    price REAL NOT NULL,
                    commission REAL NOT NULL,
                    status TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    raw_json TEXT
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS backtest_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    broker TEXT NOT NULL,
                    strategy TEXT NOT NULL,
                    symbol TEXT NOT NULL,
                    interval TEXT NOT NULL,
                    initial_capital REAL NOT NULL,
                    final_equity REAL NOT NULL,
                    return_pct REAL NOT NULL,
                    total_fees REAL NOT NULL,
                    total_trades INTEGER NOT NULL,
                    win_rate_pct REAL NOT NULL,
                    max_drawdown_pct REAL NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS kv_state (
                    key TEXT PRIMARY KEY,
                    value_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )

    def set_state(self, key: str, value: Any) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO kv_state (key, value_json, updated_at)
                VALUES (?, ?, ?)
                """,
                (key, json.dumps(value), datetime.now(timezone.utc).isoformat()),
            )

    def get_state(self, key: str, default: Any = None) -> Any:
        with self._connect() as conn:
            row = conn.execute("SELECT value_json FROM kv_state WHERE key = ?", (key,)).fetchone()
        if row is None:
            return default
        try:
            return json.loads(row["value_json"])
        except Exception:
            return default

    def save_order(self, order_data: dict[str, Any]) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO orders
                (id, broker, symbol, side, order_type, quantity, price, commission, status, created_at, raw_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    order_data["id"],
                    order_data["broker"],
                    order_data["symbol"],
                    order_data["side"],
                    order_data["order_type"],
                    float(order_data["quantity"]),
                    float(order_data["price"]),
                    float(order_data.get("commission", 0.0)),
                    order_data["status"],
                    str(order_data.get("created_at", datetime.now(timezone.utc).isoformat())),
                    json.dumps(order_data.get("raw", {})),
                ),
            )

    def list_orders(self, limit: int = 50, broker: str | None = None) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if broker:
                rows = conn.execute(
                    "SELECT * FROM orders WHERE broker = ? ORDER BY created_at DESC LIMIT ?",
                    (broker, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM orders ORDER BY created_at DESC LIMIT ?", (limit,)
                ).fetchall()
        return [dict(r) for r in rows]

    def clear_orders(self, broker: str | None = None) -> int:
        with self._connect() as conn:
            if broker:
                cur = conn.execute("DELETE FROM orders WHERE broker = ?", (broker,))
            else:
                cur = conn.execute("DELETE FROM orders")
            return int(cur.rowcount)

    def get_daily_realized_pnl(self, broker: str | None = None) -> float:
        today_iso = datetime.now(timezone.utc).replace(
            hour=0, minute=0, second=0, microsecond=0
        ).isoformat()
        with self._connect() as conn:
            if broker:
                rows = conn.execute(
                    "SELECT raw_json FROM orders WHERE broker = ? AND created_at >= ?",
                    (broker, today_iso),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT raw_json FROM orders WHERE created_at >= ?", (today_iso,)
                ).fetchall()
        total = 0.0
        for row in rows:
            raw_str = row["raw_json"]
            if not raw_str:
                continue
            try:
                raw = json.loads(raw_str)
                if isinstance(raw, dict) and "realized_pnl" in raw:
                    total += float(raw["realized_pnl"])
            except Exception:
                continue
        return round(total, 4)

    def save_backtest_run(self, summary: dict[str, Any]) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO backtest_runs
                (broker, strategy, symbol, interval, initial_capital, final_equity, return_pct,
                 total_fees, total_trades, win_rate_pct, max_drawdown_pct, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    summary["broker_id"],
                    summary["strategy_id"],
                    summary["symbol"],
                    summary["interval"],
                    float(summary["initial_capital"]),
                    float(summary["final_equity"]),
                    float(summary["return_pct"]),
                    float(summary["total_fees"]),
                    int(summary["total_trades"]),
                    float(summary["win_rate_pct"]),
                    float(summary["max_drawdown_pct"]),
                    datetime.now(timezone.utc).isoformat(),
                ),
            )

    def list_backtest_runs(self, limit: int = 20) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM backtest_runs ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [dict(r) for r in rows]
