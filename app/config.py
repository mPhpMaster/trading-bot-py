from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "Multi-Broker Trading Bot"
    app_env: str = "development"
    app_host: str = "0.0.0.0"
    app_port: int = 8010
    database_path: str = "./data/trading_bot.db"

    # Security & CORS
    api_auth_token: str = ""
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173,http://localhost:3000,http://127.0.0.1:3000"

    # Paper trading defaults
    paper_initial_balance: float = 10000.0
    paper_default_commission_rate: float = 0.001  # 0.10%
    paper_default_slippage_bps: float = 2.0

    # Binance
    binance_mode: str = "testnet"  # paper | testnet | live
    binance_api_key: str = ""
    binance_api_secret: str = ""

    # Exness
    exness_mode: str = "demo"  # paper | demo | live
    exness_api_key: str = ""
    exness_api_secret: str = ""
    exness_account_id: str = ""
    exness_base_url: str = "https://api.exness.com"

    # Capital.com
    capital_mode: str = "demo"  # paper | demo | live
    capital_api_key: str = ""
    capital_identifier: str = ""
    capital_password: str = ""

    # Optional AI Decision Strategy (Gemini / OpenAI-compatible)
    ai_provider: str = "gemini"  # gemini | openai_compatible
    ai_model: str = "gemini-3.5-flash-lite"
    gemini_api_key: str = ""
    ai_api_key: str = ""
    ai_base_url: str = ""

    @property
    def cors_origin_list(self) -> list[str]:
        if self.app_env == "development" and not self.cors_origins.strip():
            return ["*"]
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def resolved_db_path(self) -> Path:
        path = Path(self.database_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        return path


@lru_cache
def get_settings() -> Settings:
    return Settings()
