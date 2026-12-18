"""Application configuration loaded from environment variables."""

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    t3_api_base_url: str = "https://apiv2.thetruetrade.io"
    t3_api_key: str | None = Field(default=None, repr=False)
    t3_api_secret: str | None = Field(default=None, repr=False)
    telegram_bot_token: str | None = Field(default=None, repr=False)
    telegram_channel_id: str | None = None
    telegram_admin_ids: str = ""
    telegram_webapp_url: str | None = "https://hamirperfum111-hub.github.io/HAMIR-AI/"
    telegram_publish_enabled: bool = False
    log_level: str = "INFO"
    scanner_max_spread_pct: float = 0.15
    scanner_require_two_sided_book: bool = True


settings = Settings()
