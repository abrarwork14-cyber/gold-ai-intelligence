from functools import lru_cache
from pathlib import Path
from typing import List
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parents[2]
ENV_PATH = BASE_DIR / ".env"


class Settings(BaseSettings):
    APP_NAME: str = "GOLD AI INTELLIGENCE"
    APP_ENV: str = "development"
    HOST: str = "0.0.0.0"
    PORT: int = 8000
    LOG_LEVEL: str = "INFO"
    DEFAULT_TIMEZONE: str = "UTC"

    DATABASE_URL: str = f"sqlite:///{(BASE_DIR / 'data' / 'gold_intelligence.db').as_posix()}"
    CORS_ORIGINS: str = "http://localhost:5173,http://127.0.0.1:5173,http://192.168.110.51:5173"

    # Market & Macro Data Providers
    FRED_API_KEY: str = ""
    ALPHA_VANTAGE_API_KEY: str = ""
    FINNHUB_API_KEY: str = ""
    FMP_API_KEY: str = ""
    TRADING_ECONOMICS_API_KEY: str = ""

    # News & Social Providers
    NEWSAPI_KEY: str = ""
    REDDIT_CLIENT_ID: str = ""
    REDDIT_CLIENT_SECRET: str = ""
    REDDIT_USER_AGENT: str = "GoldAIIntelligence/1.0"
    X_BEARER_TOKEN: str = ""
    YOUTUBE_API_KEY: str = ""

    # Optional LLM Enrichment
    OPENAI_API_KEY: str = ""
    GEMINI_API_KEY: str = ""

    # Notification Channels
    TELEGRAM_BOT_TOKEN: str = ""
    TELEGRAM_CHAT_ID: str = ""
    SMTP_HOST: str = ""
    SMTP_PORT: int = 587
    SMTP_USER: str = ""
    SMTP_PASSWORD: str = ""
    ALERT_EMAIL_TO: str = ""

    # Scheduler Intervals (minutes)
    MARKET_SYNC_INTERVAL_MIN: int = 5
    NEWS_SYNC_INTERVAL_MIN: int = 15
    CALENDAR_SYNC_INTERVAL_MIN: int = 60
    SENTIMENT_SYNC_INTERVAL_MIN: int = 30
    INSTITUTIONAL_SYNC_INTERVAL_MIN: int = 360

    model_config = SettingsConfigDict(
        env_file=str(ENV_PATH) if ENV_PATH.exists() else None,
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def cors_origin_list(self) -> List[str]:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
