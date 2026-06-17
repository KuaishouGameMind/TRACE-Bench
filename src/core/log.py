from __future__ import annotations

import logging
from pathlib import Path
from typing import Any


def setup_logging(config: dict[str, Any]) -> None:
    log_cfg = config.get("logging") or {}
    level = getattr(logging, str(log_cfg.get("level", "INFO")).upper(), logging.INFO)
    fmt = log_cfg.get(
        "format", "%(asctime)s [%(levelname)s] %(name)s - %(message)s"
    )

    handlers: list[logging.Handler] = [logging.StreamHandler()]
    log_file = log_cfg.get("file")
    if log_file:
        p = Path(log_file)
        p.parent.mkdir(parents=True, exist_ok=True)
        handlers.append(logging.FileHandler(p, encoding="utf-8"))

    logging.basicConfig(level=level, format=fmt, handlers=handlers, force=True)

    for lib in ("httpx", "httpcore", "urllib3", "openai", "LiteLLM", "litellm"):
        logging.getLogger(lib).setLevel(logging.WARNING)
