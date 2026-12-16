"""Application configuration loaded from environment variables."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    t3_api_base_url: str = "https://apiv2.thetruetrade.io"
    telegram_bot_token: str | None = None
    telegram_channel_id: str | None = None
    log_level: str = "INFO"


settings = Settings()
