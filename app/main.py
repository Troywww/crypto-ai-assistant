"""Bootstrap entrypoint for local WebUI development."""

from __future__ import annotations

import uvicorn

from app.web.app import create_web_app
from settings_runtime import load_settings


def main() -> None:
    settings = load_settings()
    uvicorn.run(
        create_web_app(),
        host=settings.app_host,
        port=settings.app_port,
    )


if __name__ == "__main__":
    main()
