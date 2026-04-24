from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


DEFAULT_UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:109.0) "
    "Gecko/20100101 Firefox/115.0"
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = "nba-cp-nas-service"
    log_level: str = "INFO"

    database_url: str
    out_base: Path = Path("/app/data/downloads")
    nas_mount_path: Path = Path("/home/nas/temp")
    nas_subdir: str = "nba-weibo"

    weibo_cookie_file: Path = Path("/app/secrets/weibo.cookie")
    ytdlp_weibo_ua: str = DEFAULT_UA
    ytdlp_extra: str = ""

    worker_enabled: bool = True
    worker_poll_seconds: float = 2.0
    worker_idle_seconds: float = 0.4
    job_running_timeout_seconds: int = 7200
    default_job_max_attempts: int = 2
    max_log_chars: int = Field(default=200_000, ge=5_000)


@lru_cache
def get_settings() -> Settings:
    return Settings()
