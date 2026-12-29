from __future__ import annotations

from app.brokers.binance.spot import BinanceSpotBroker
from app.models import BrokerInfo, BrokerMode, TradingRules


class BinanceFuturesBroker(BinanceSpotBroker):
    """Binance USDT-M Futures adapter supporting native Short selling and Testnet."""

    broker_id = "binance_futures"
    display_name = "Binance Futures (USDT-M)"
    category = "Crypto Derivatives"
    supported_modes = [BrokerMode.PAPER, BrokerMode.TESTNET, BrokerMode.LIVE]

    LIVE_BASE_URL = "https://fapi.binance.com"
    TESTNET_BASE_URL = "https://testnet.binancefuture.com"

    def __init__(
        self,
        mode: BrokerMode = BrokerMode.TESTNET,
        api_key: str = "",
        api_secret: str = "",
        max_leverage: float = 5.0,
    ) -> None:
        super().__init__(mode=mode, api_key=api_key, api_secret=api_secret)
        self.max_leverage = max_leverage
        self._paper_delegate.supports_short = True
        self._paper_delegate.commission_rate = 0.0004  # 0.04% Futures taker

    async def get_trading_rules(self, symbol: str) -> TradingRules:
        return TradingRules(
            symbol=symbol.upper(),
            min_qty=0.001,
            max_qty=50_000.0,
            step_size=0.001,
            tick_size=0.1,
            min_notional=5.0,
            maker_fee=0.0002,
            taker_fee=0.0005,
            typical_spread_bps=1.0,
            supports_short=True,
            max_leverage=self.max_leverage,
        )

    def get_info(self) -> BrokerInfo:
        info = super().get_info()
        info.supports_short = True
        info.capabilities["short_selling"] = True
        info.fee_profile = {
            "maker_fee": 0.0002,
            "taker_fee": 0.0005,
            "spread_bps": 1.0,
        }
        return info
