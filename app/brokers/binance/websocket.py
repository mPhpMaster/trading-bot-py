from __future__ import annotations

import asyncio
import json
import logging
from typing import Any, Optional

import websockets

from app.brokers.base import MarketCallback

logger = logging.getLogger(__name__)


class BinanceWebSocket:
    """Auto-reconnecting WebSocket client for Binance Spot & Testnet kline/ticker streams."""

    LIVE_WS_URL = "wss://stream.binance.com:9443/ws"
    TESTNET_WS_URL = "wss://stream.testnet.binance.vision/ws"

    def __init__(self, testnet: bool = True) -> None:
        self.testnet = testnet
        self._tasks: list[asyncio.Task[Any]] = []
        self._running = False

    @property
    def base_url(self) -> str:
        return self.TESTNET_WS_URL if self.testnet else self.LIVE_WS_URL

    async def subscribe_kline(
        self,
        symbol: str,
        interval: str,
        callback: MarketCallback,
    ) -> asyncio.Task[Any]:
        stream = f"{symbol.lower()}@kline_{interval}"
        url = f"{self.base_url}/{stream}"
        self._running = True

        async def _runner() -> None:
            backoff = 1.0
            while self._running:
                try:
                    async with websockets.connect(url, ping_interval=20, ping_timeout=20) as ws:
                        backoff = 1.0
                        async for raw_msg in ws:
                            payload = json.loads(raw_msg)
                            k = payload.get("k", {})
                            if not k:
                                continue
                            await callback(
                                {
                                    "broker": "binance",
                                    "symbol": k.get("s", symbol.upper()),
                                    "interval": k.get("i", interval),
                                    "timestamp": int(k.get("t", 0)),
                                    "open": float(k.get("o", 0)),
                                    "high": float(k.get("h", 0)),
                                    "low": float(k.get("l", 0)),
                                    "close": float(k.get("c", 0)),
                                    "price": float(k.get("c", 0)),
                                    "volume": float(k.get("v", 0)),
                                    "is_closed": bool(k.get("x", False)),
                                }
                            )
                except asyncio.CancelledError:
                    break
                except Exception as exc:
                    logger.warning("Binance WebSocket disconnected (%s), retrying in %.1fs", exc, backoff)
                    await asyncio.sleep(backoff)
                    backoff = min(backoff * 2.0, 30.0)

        task = asyncio.create_task(_runner())
        self._tasks.append(task)
        task.add_done_callback(
            lambda t: self._tasks.remove(t) if t in self._tasks else None
        )
        return task

    async def close_all(self) -> None:
        self._running = False
        for task in self._tasks:
            task.cancel()
        self._tasks.clear()
