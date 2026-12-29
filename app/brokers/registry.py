from __future__ import annotations

from typing import Any

from app.brokers.base import BaseBroker
from app.brokers.binance.futures import BinanceFuturesBroker
from app.brokers.binance.spot import BinanceSpotBroker
from app.brokers.capital.api import CapitalApiBroker
from app.brokers.exness.api import ExnessApiBroker
from app.brokers.paper import PaperBroker
from app.config import Settings, get_settings
from app.models import BrokerInfo, BrokerMode


class BrokerRegistry:
    """Central registry for all configured broker adapters."""

    def __init__(self, settings: Settings | None = None) -> None:
        cfg = settings or get_settings()
        self._brokers: dict[str, BaseBroker] = {
            "paper": PaperBroker(
                initial_balance=cfg.paper_initial_balance,
                commission_rate=cfg.paper_default_commission_rate,
                slippage_bps=cfg.paper_default_slippage_bps,
                supports_short=True,
            ),
            "binance": BinanceSpotBroker(
                mode=BrokerMode(cfg.binance_mode) if cfg.binance_mode in BrokerMode._value2member_map_ else BrokerMode.TESTNET,
                api_key=cfg.binance_api_key,
                api_secret=cfg.binance_api_secret,
            ),
            "binance_futures": BinanceFuturesBroker(
                mode=BrokerMode.PAPER,
                api_key=cfg.binance_api_key,
                api_secret=cfg.binance_api_secret,
            ),
            "exness": ExnessApiBroker(
                mode=BrokerMode.PAPER if not cfg.exness_api_key else BrokerMode(cfg.exness_mode),
                api_key=cfg.exness_api_key,
                api_secret=cfg.exness_api_secret,
                account_id=cfg.exness_account_id,
                base_url=cfg.exness_base_url,
            ),
            "capital": CapitalApiBroker(
                mode=BrokerMode.PAPER if not cfg.capital_api_key else BrokerMode(cfg.capital_mode),
                api_key=cfg.capital_api_key,
                identifier=cfg.capital_identifier,
                password=cfg.capital_password,
            ),
        }

    def get(self, broker_id: str) -> BaseBroker:
        if broker_id not in self._brokers:
            raise KeyError(f"Unknown broker '{broker_id}'. Available: {list(self._brokers.keys())}")
        return self._brokers[broker_id]

    def list_infos(self) -> list[BrokerInfo]:
        # Primary order matches Broker Management UI: binance, exness, capital, paper, binance_futures
        ordered = ["binance", "exness", "capital", "paper", "binance_futures"]
        return [self._brokers[k].get_info() for k in ordered if k in self._brokers]

    def export_config(self) -> dict[str, Any]:
        """Export sanitized broker configuration (never exposes secrets)."""
        return {
            broker_id: {
                "name": broker.display_name,
                "category": broker.category,
                "mode": broker.mode.value,
                "connected": broker.is_connected,
                "has_credentials": broker.get_info().has_credentials,
                "fee_profile": broker.get_info().fee_profile,
            }
            for broker_id, broker in self._brokers.items()
        }

    async def startup(self, store: Any = None) -> None:
        # Restore saved broker modes & Paper account state if present in SQLite
        if store is not None:
            saved_modes = store.get_state("broker_modes", {})
            if isinstance(saved_modes, dict):
                for b_id, mode_val in saved_modes.items():
                    if b_id in self._brokers and mode_val:
                        try:
                            self._brokers[b_id].configure(mode=mode_val)
                        except Exception:
                            pass
            paper_state = store.get_state("paper_state")
            paper_broker = self._brokers.get("paper")
            if paper_state and isinstance(paper_broker, PaperBroker):
                paper_broker.load_state(paper_state)

        # Connect Paper broker automatically on boot so paper trading & charts work immediately
        await self._brokers["paper"].connect()

    def persist_state(self, store: Any) -> None:
        if store is None:
            return
        modes = {b_id: b.mode.value for b_id, b in self._brokers.items()}
        store.set_state("broker_modes", modes)
        paper_broker = self._brokers.get("paper")
        if isinstance(paper_broker, PaperBroker):
            store.set_state("paper_state", paper_broker.export_state())

    async def shutdown(self) -> None:
        for broker in self._brokers.values():
            await broker.disconnect()
