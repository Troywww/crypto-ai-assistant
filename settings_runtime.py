"""Runtime settings loader for WSL, Linux, and Docker."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


BASE_DIR = Path(__file__).resolve().parent
ENV_FILE = BASE_DIR / ".env"


def _load_dotenv_file(path: Path) -> None:
    if not path.exists():
        return

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip())


def _get_bool(name: str, default: bool) -> bool:
    value = os.getenv(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _get_int(name: str, default: int) -> int:
    value = os.getenv(name)
    if value is None:
        return default
    return int(value)


@dataclass(slots=True)
class Settings:
    app_env: str
    app_host: str
    app_port: int
    timezone: str
    database_url: str
    log_level: str
    binance_base_url: str
    binance_ws_url: str
    ai_api_base: str
    ai_api_key: str
    ai_model: str
    telegram_bot_token: str
    telegram_chat_id: str
    global_proxy: str
    ai_proxy: str
    telegram_proxy: str
    binance_proxy: str
    request_timeout_seconds: int
    request_retries: int
    allow_direct_fallback: bool

    @property
    def sqlite_path(self) -> Path:
        prefix = "sqlite:///"
        if self.database_url.startswith(prefix):
            relative = self.database_url[len(prefix) :]
            return (BASE_DIR / relative).resolve()
        raise ValueError(f"Unsupported database URL: {self.database_url}")


def load_settings() -> Settings:
    _load_dotenv_file(ENV_FILE)
    return Settings(
        app_env=os.getenv("APP_ENV", "development"),
        app_host=os.getenv("APP_HOST", "0.0.0.0"),
        app_port=_get_int("APP_PORT", 8000),
        timezone=os.getenv("APP_TIMEZONE", "Asia/Shanghai"),
        database_url=os.getenv("DATABASE_URL", "sqlite:///./data/market.db"),
        log_level=os.getenv("LOG_LEVEL", "INFO"),
        binance_base_url=os.getenv("BINANCE_BASE_URL", "https://fapi.binance.com"),
        binance_ws_url=os.getenv("BINANCE_WS_URL", "wss://fstream.binance.com"),
        ai_api_base=os.getenv("AI_API_BASE", "https://api.openai.com/v1"),
        ai_api_key=os.getenv("AI_API_KEY", ""),
        ai_model=os.getenv("AI_MODEL", ""),
        telegram_bot_token=os.getenv("TELEGRAM_BOT_TOKEN", ""),
        telegram_chat_id=os.getenv("TELEGRAM_CHAT_ID", ""),
        global_proxy=os.getenv("GLOBAL_PROXY", ""),
        ai_proxy=os.getenv("AI_PROXY", ""),
        telegram_proxy=os.getenv("TELEGRAM_PROXY", ""),
        binance_proxy=os.getenv("BINANCE_PROXY", ""),
        request_timeout_seconds=_get_int("REQUEST_TIMEOUT_SECONDS", 30),
        request_retries=_get_int("REQUEST_RETRIES", 3),
        allow_direct_fallback=_get_bool("ALLOW_DIRECT_FALLBACK", True),
    )
