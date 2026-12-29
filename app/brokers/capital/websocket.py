from __future__ import annotations

import asyncio
import json
import logging
from typing import Any

import websockets

from app.brokers.base import MarketCallback

logger = logging.getLogger(__name__)


class CapitalWebSocket:
    """Capital.com streaming WebSocket with automatic keep-alive pings (prevents 10-min expiry)."""

    WS_URL = "wss://api-streaming-capital.backend-capital.com/connect"

    def __init__(self) -> None:
        self._tasks: list[asyncio.Task[Any]] = []
        self._running = False

    async def subscribe(
        self,
        symbol: str,
        cst: str,
        security_token: str,
        callback: MarketCallback,
    ) -> asyncio.Task[Any]:
        self._running = True

        async def _runner() -> None:
            while self._running:
                try:
                    async with websockets.connect(self.WS_URL) as ws:
                        sub_payload = {
                            "destination": "marketData.subscribe",
                            "correlationId": "1",
                            "cst": cst,
                            "securityToken": security_token,
                            "payload": {"epics": [symbol.upper()]},
                        }
                        await ws.send(json.dumps(sub_payload))

                        async def _ping() -> None:
                            while self._running:
                                await asyncio.sleep(480)  # Ping every 8 min (< 10 min timeout)
                                await ws.send(
                                    json.dumps(
                                        {
                                            "destination": "ping",
                                            "correlationId": "ping",
                                            "cst": cst,
                                            "securityToken": security_token,
                                        }
                                    )
                                )

                        ping_task = asyncio.create_task(_ping())
                        try:
                            async for raw in ws:
                                msg = json.loads(raw)
                                payload = msg.get("payload", {})
                                if "bid" in payload or "ofr" in payload:
                                    bid = float(payload.get("bid", 0))
                                    ask = float(payload.get("ofr", bid))
                                    await callback(
                                        {
                                            "broker": "capital",
                                            "symbol": payload.get("epic", symbol.upper()),
                                            "price": round((bid + ask) / 2.0, 5),
                                            "bid": bid,
                                            "ask": ask,
                                            "timestamp": payload.get("timestamp"),
                                        }
                                    )
                        finally:
                            ping_task.cancel()
                except asyncio.CancelledError:
                    break
                except Exception as exc:
                    logger.warning("Capital.com WS error: %s", exc)
                    await asyncio.sleep(5.0)

        task = asyncio.create_task(_runner())
        self._tasks.append(task)
        return task

    async def close_all(self) -> None:
        self._running = False
        for t in self._tasks:
            t.cancel()
        self._tasks.clear()
