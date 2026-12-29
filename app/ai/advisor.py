from __future__ import annotations

import json
import re
from typing import Any, Optional

import httpx

from app.config import Settings
from app.database.store import DatabaseStore
from app.models import Candle, Signal, SignalAction


class AIAdvisor:
    """Optional pluggable LLM trading advisor supporting Gemini and OpenAI-compatible endpoints.

    - Configuration is persisted in SQLite (`kv_state["ai_settings"]`).
    - Every AI decision is strictly parsed into BUY / SELL / CLOSE / HOLD and still
      governed by ATR SL/TP and RiskManager (AI can never bypass risk limits).
    - If disabled, unconfigured, or unreachable, execution falls back safely to the
      deterministic multi-factor quantitative signal.
    """

    STATE_KEY = "ai_settings"

    def __init__(self, store: DatabaseStore, settings: Optional[Settings] = None) -> None:
        self.store = store
        self._defaults = settings
        self._config: dict[str, Any] = self._load_config()

    def _load_config(self) -> dict[str, Any]:
        env_key = ""
        env_provider = "gemini"
        env_model = "gemini-3.5-flash-lite"
        env_base = ""
        if self._defaults is not None:
            env_key = (
                self._defaults.gemini_api_key.strip()
                or self._defaults.ai_api_key.strip()
            )
            env_provider = self._defaults.ai_provider.strip() or "gemini"
            env_model = self._defaults.ai_model.strip() or "gemini-3.5-flash-lite"
            env_base = self._defaults.ai_base_url.strip()

        saved = self.store.get_state(self.STATE_KEY, {})
        if not isinstance(saved, dict):
            saved = {}
        model_val = str(saved.get("model") or env_model)
        # Auto-migrate deprecated Gemini models to supported gemini-3.5-flash-lite
        if model_val in {"gemini-2.0-flash", "gemini-2.5-flash"}:
            model_val = "gemini-3.5-flash-lite"
        return {
            "enabled": bool(saved.get("enabled", bool(env_key))),
            "provider": str(saved.get("provider") or env_provider),  # gemini | openai_compatible
            "model": model_val,
            "api_key": str(saved.get("api_key") or env_key),
            "base_url": str(saved.get("base_url") or env_base),
            "min_confidence": float(saved.get("min_confidence", 0.60)),
        }

    def get_public_config(self) -> dict[str, Any]:
        return {
            "enabled": bool(self._config.get("enabled", False)),
            "provider": self._config.get("provider", "gemini"),
            "model": self._config.get("model", "gemini-3.5-flash-lite"),
            "api_key_set": bool(self._config.get("api_key")),
            "base_url": self._config.get("base_url", ""),
            "min_confidence": float(self._config.get("min_confidence", 0.60)),
        }

    def update_config(self, updates: dict[str, Any]) -> dict[str, Any]:
        for key in ("enabled", "provider", "model", "base_url", "min_confidence"):
            if key in updates and updates[key] is not None:
                self._config[key] = updates[key]
        if "api_key" in updates and updates["api_key"] is not None:
            val = str(updates["api_key"]).strip()
            if val:
                self._config["api_key"] = val
        self.store.set_state(self.STATE_KEY, self._config)
        return self.get_public_config()

    @property
    def is_ready(self) -> bool:
        return bool(self._config.get("enabled") and str(self._config.get("api_key", "")).strip())

    @staticmethod
    def _extract_json_object(text: str) -> dict[str, Any]:
        cleaned = text.strip()
        fenced = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, flags=re.DOTALL)
        if fenced:
            cleaned = fenced.group(1)
        else:
            start = cleaned.find("{")
            end = cleaned.rfind("}")
            if start != -1 and end != -1 and end > start:
                cleaned = cleaned[start : end + 1]
        data = json.loads(cleaned)
        if not isinstance(data, dict):
            raise ValueError("AI response is not a JSON object.")
        return data

    @staticmethod
    def _extract_provider_error(provider: str, resp: httpx.Response) -> str:
        """Parse provider JSON error cleanly without dumping raw/truncated JSON."""
        try:
            payload = resp.json()
            if isinstance(payload, dict):
                err = payload.get("error")
                if isinstance(err, dict) and err.get("message"):
                    return f"{provider} error ({resp.status_code}): {err['message']}"
                if isinstance(err, str) and err:
                    return f"{provider} error ({resp.status_code}): {err}"
                if payload.get("message"):
                    return f"{provider} error ({resp.status_code}): {payload['message']}"
        except Exception:
            pass
        return f"{provider} error ({resp.status_code}): {resp.text[:200].strip()}"

    async def _query_llm(self, system_prompt: str, user_prompt: str) -> dict[str, Any]:
        provider = str(self._config.get("provider", "gemini")).lower()
        model = str(self._config.get("model", "gemini-3.5-flash-lite")).strip()
        api_key = str(self._config.get("api_key", "")).strip()
        base_url = str(self._config.get("base_url", "")).strip().rstrip("/")

        if not api_key:
            raise ValueError("AI API key is not configured.")

        try:
            async with httpx.AsyncClient(timeout=25.0) as client:
                if provider == "gemini":
                    url = (
                        f"{base_url or 'https://generativelanguage.googleapis.com'}/v1beta/models/"
                        f"{model}:generateContent"
                    )
                    resp = await client.post(
                        url,
                        params={"key": api_key},
                        json={
                            "system_instruction": {"parts": [{"text": system_prompt}]},
                            "contents": [{"role": "user", "parts": [{"text": user_prompt}]}],
                            "generationConfig": {
                                "temperature": 0.1,
                                "responseMimeType": "application/json",
                            },
                        },
                    )
                    if resp.status_code >= 400:
                        raise ValueError(self._extract_provider_error("Gemini API", resp))
                    body = resp.json()
                    parts = body.get("candidates", [{}])[0].get("content", {}).get("parts", [])
                    text = "".join(str(p.get("text", "")) for p in parts)
                    return self._extract_json_object(text)
                else:
                    url = f"{base_url or 'https://api.openai.com/v1'}/chat/completions"
                    resp = await client.post(
                        url,
                        headers={
                            "Authorization": f"Bearer {api_key}",
                            "Content-Type": "application/json",
                        },
                        json={
                            "model": model,
                            "temperature": 0.1,
                            "messages": [
                                {"role": "system", "content": system_prompt},
                                {"role": "user", "content": user_prompt},
                            ],
                        },
                    )
                    if resp.status_code >= 400:
                        raise ValueError(self._extract_provider_error("AI API", resp))
                    body = resp.json()
                    text = body.get("choices", [{}])[0].get("message", {}).get("content", "")
                    return self._extract_json_object(str(text))
        except httpx.TimeoutException as exc:
            raise ValueError(
                f"AI request timed out for model '{model}' — try a faster model like gemini-3.5-flash-lite."
            ) from exc

    async def test_connection(self) -> dict[str, Any]:
        if not str(self._config.get("api_key", "")).strip():
            return {"ok": False, "reason": "Enter an AI API key (Gemini or OpenAI-compatible) first."}
        try:
            res = await self._query_llm(
                "Return strict JSON only: {\"status\": \"ok\", \"action\": \"HOLD\", \"confidence\": 0.5}",
                "Health check ping.",
            )
            return {"ok": True, "provider": self._config["provider"], "model": self._config["model"], "reply": res}
        except Exception as exc:
            return {"ok": False, "reason": str(exc)}

    async def refine_signal(
        self,
        symbol: str,
        interval: str,
        candles: list[Candle],
        base_signal: Signal,
        allow_short: bool = False,
    ) -> Signal:
        """Optionally refine an AIDecisionStrategy signal using the configured LLM."""
        if not self.is_ready:
            return base_signal

        recent = candles[-12:]
        snapshot = {
            "symbol": symbol.upper(),
            "interval": interval,
            "allow_short": allow_short,
            "last_price": base_signal.price,
            "quant_baseline": {
                "action": base_signal.action.value,
                "confidence": base_signal.confidence,
                "reason": base_signal.reason,
                "indicators": base_signal.metadata,
            },
            "recent_closes": [round(c.close, 5) for c in recent],
        }
        allowed = "BUY, SELL, CLOSE, HOLD" if allow_short else "BUY, CLOSE, HOLD"
        system_prompt = (
            "You are a disciplined institutional quantitative trading assistant. "
            f"Analyze the JSON market snapshot and return ONLY valid JSON with keys: "
            f"\"action\" (one of {allowed}), \"confidence\" (float 0.0-1.0), and \"reason\" (concise <=120 chars). "
            "Prefer HOLD when trend and momentum conflict."
        )
        try:
            decision = await self._query_llm(system_prompt, json.dumps(snapshot))
            raw_action = str(decision.get("action", "HOLD")).upper().strip()
            confidence = max(0.0, min(1.0, float(decision.get("confidence", 0.5))))
            reason = str(decision.get("reason", "AI decision"))[:160]
            min_conf = float(self._config.get("min_confidence", 0.60))

            if raw_action not in {"BUY", "SELL", "CLOSE", "HOLD"}:
                raw_action = "HOLD"
            if raw_action == "SELL" and not allow_short:
                raw_action = "CLOSE"
            if raw_action in {"BUY", "SELL"} and confidence < min_conf:
                raw_action = "HOLD"
                reason = f"AI confidence {confidence:.2f} < threshold {min_conf:.2f} ({reason})"

            action = SignalAction(raw_action)
            atr_val = float(base_signal.metadata.get("atr", base_signal.price * 0.015)) or base_signal.price * 0.015
            sl = base_signal.stop_loss
            tp = base_signal.take_profit
            if action == SignalAction.BUY:
                sl = round(base_signal.price - atr_val * 1.6, 5)
                tp = round(base_signal.price + atr_val * 2.8, 5)
            elif action == SignalAction.SELL:
                sl = round(base_signal.price + atr_val * 1.6, 5)
                tp = round(base_signal.price - atr_val * 2.8, 5)
            else:
                sl = None
                tp = None

            return Signal(
                action=action,
                symbol=symbol.upper(),
                price=base_signal.price,
                confidence=round(confidence, 2),
                reason=f"AI ({self._config.get('model')}): {reason}",
                stop_loss=sl,
                take_profit=tp,
                metadata={**base_signal.metadata, "ai_used": True, "ai_provider": self._config.get("provider")},
            )
        except Exception as exc:
            return Signal(
                action=base_signal.action,
                symbol=base_signal.symbol,
                price=base_signal.price,
                confidence=base_signal.confidence,
                reason=f"{base_signal.reason} [AI fallback: {str(exc)[:80]}]",
                stop_loss=base_signal.stop_loss,
                take_profit=base_signal.take_profit,
                metadata={**base_signal.metadata, "ai_used": False, "ai_error": str(exc)[:120]},
            )
