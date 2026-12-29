from __future__ import annotations

import logging
from typing import Any

import httpx

from app.database.store import DatabaseStore

logger = logging.getLogger(__name__)

DEFAULT_NOTIFICATION_SETTINGS: dict[str, Any] = {
    "enabled": False,
    "telegram_bot_token": "",
    "telegram_chat_id": "",
    "discord_webhook_url": "",
    "notify_on_order": True,
    "notify_on_sl_tp": True,
    "notify_on_risk_lock": True,
}


class AlertNotifier:
    """Sends asynchronous trade & risk notifications to Telegram and/or Discord."""

    STATE_KEY = "notification_settings"

    def __init__(self, store: DatabaseStore) -> None:
        self.store = store
        saved = store.get_state(self.STATE_KEY, {})
        self.config: dict[str, Any] = {**DEFAULT_NOTIFICATION_SETTINGS, **(saved if isinstance(saved, dict) else {})}

    def get_public_config(self) -> dict[str, Any]:
        return {
            "enabled": bool(self.config.get("enabled")),
            "telegram_bot_token_set": bool(self.config.get("telegram_bot_token")),
            "telegram_chat_id": str(self.config.get("telegram_chat_id", "")),
            "discord_webhook_set": bool(self.config.get("discord_webhook_url")),
            "notify_on_order": bool(self.config.get("notify_on_order", True)),
            "notify_on_sl_tp": bool(self.config.get("notify_on_sl_tp", True)),
            "notify_on_risk_lock": bool(self.config.get("notify_on_risk_lock", True)),
        }

    def update_config(self, updates: dict[str, Any]) -> dict[str, Any]:
        for key, val in updates.items():
            if key not in DEFAULT_NOTIFICATION_SETTINGS or val is None:
                continue
            # Keep existing secret if blank mask passed unless explicitly cleared
            self.config[key] = val
        self.store.set_state(self.STATE_KEY, self.config)
        return self.get_public_config()

    async def send(self, title: str, message: str, event_type: str = "order", force: bool = False) -> dict[str, Any]:
        if not force:
            if not self.config.get("enabled"):
                return {"sent": False, "reason": "disabled"}
            if event_type == "order" and not self.config.get("notify_on_order", True):
                return {"sent": False, "reason": "filtered"}
            if event_type == "sl_tp" and not self.config.get("notify_on_sl_tp", True):
                return {"sent": False, "reason": "filtered"}
            if event_type == "risk_lock" and not self.config.get("notify_on_risk_lock", True):
                return {"sent": False, "reason": "filtered"}

        results: dict[str, Any] = {"sent": False, "channels": {}}
        tg_token = str(self.config.get("telegram_bot_token", "")).strip()
        tg_chat = str(self.config.get("telegram_chat_id", "")).strip()
        discord_url = str(self.config.get("discord_webhook_url", "")).strip()

        if not (tg_token and tg_chat) and not discord_url:
            return {"sent": False, "reason": "No Telegram or Discord webhook configured."}

        text = f"🤖 **{title}**\n{message}"

        async with httpx.AsyncClient(timeout=8.0) as client:
            if tg_token and tg_chat:
                try:
                    resp = await client.post(
                        f"https://api.telegram.org/bot{tg_token}/sendMessage",
                        json={"chat_id": tg_chat, "text": f"{title}\n{message}"},
                    )
                    ok = resp.status_code == 200
                    results["channels"]["telegram"] = "ok" if ok else f"HTTP {resp.status_code}"
                    if ok:
                        results["sent"] = True
                except Exception as exc:
                    logger.warning("Telegram notify failed: %s", exc)
                    results["channels"]["telegram"] = str(exc)

            if discord_url:
                try:
                    resp = await client.post(discord_url, json={"content": text})
                    ok = resp.status_code in (200, 204)
                    results["channels"]["discord"] = "ok" if ok else f"HTTP {resp.status_code}"
                    if ok:
                        results["sent"] = True
                except Exception as exc:
                    logger.warning("Discord notify failed: %s", exc)
                    results["channels"]["discord"] = str(exc)

        return results
