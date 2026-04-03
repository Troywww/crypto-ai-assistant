"""Central configuration placeholder."""

from dataclasses import dataclass


@dataclass(slots=True)
class AppSettings:
    app_env: str = "development"
    app_host: str = "0.0.0.0"
    app_port: int = 8000
    timezone: str = "Asia/Shanghai"


def load_settings() -> AppSettings:
    return AppSettings()

