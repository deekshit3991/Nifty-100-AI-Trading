from datetime import date
from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str = "postgresql+psycopg://nifty:nifty@db:5432/nifty"
    app_encryption_key: str = ""
    kite_api_key: str = ""
    kite_api_secret: str = ""
    research_repo: str = ""  # owner/name
    github_token: str = ""
    deep_research_task: str = ""  # trig_...
    deep_research_token: str = ""
    review_below_confidence: float = 0.4  # Claude items under this wait for approval
    history_start: date = date(2023, 1, 1)
    raw_dir: Path = Path("/data/raw")
    exchange_dir: Path = Path("/exchange")
    web_url: str = "http://localhost:3000"
    allowed_hosts: str = "localhost,127.0.0.1"
    nse_min_interval: float = 1.2
    kite_min_interval: float = 0.36


@lru_cache
def settings() -> Settings:
    return Settings()
