"""Logging system initialization: one-time config of handlers/formatters/filter, globally effective.

Output files:
  logs/app.log         - INFO+ runtime log (10MB x 5 rotation)
  logs/app.error.log   - ERROR+ error log (10MB x 5 rotation)
  logs/arag.jsonl      - one JSON line per /arag/* request (10MB x 5 rotation)

RequestIDFilter injects request_id_var into record.request_id for every log record,
so existing logger.info/debug/warning calls require no changes.
"""

import logging
import logging.handlers
from pathlib import Path

from app.core.request_context import request_id_var

_APP_FMT = "%(asctime)s [%(levelname)s] [req=%(request_id)s] %(name)s: %(message)s"
_APP_DATE_FMT = "%Y-%m-%d %H:%M:%S"
_MAX_BYTES = 10 * 1024 * 1024  # 10 MB
_BACKUP_COUNT = 5

ARAG_LOGGER_NAME = "arag.api"


class RequestIDFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.request_id = request_id_var.get()  # type: ignore[attr-defined]
        return True


def setup_logging(level: str = "INFO", log_dir: str = "logs") -> None:
    log_path = Path(log_dir)
    log_path.mkdir(parents=True, exist_ok=True)

    numeric_level = getattr(logging, level.upper(), logging.INFO)
    req_filter = RequestIDFilter()

    app_formatter = logging.Formatter(fmt=_APP_FMT, datefmt=_APP_DATE_FMT)
    raw_formatter = logging.Formatter("%(message)s")

    console_handler = logging.StreamHandler()
    console_handler.setLevel(numeric_level)
    console_handler.setFormatter(app_formatter)
    console_handler.addFilter(req_filter)

    app_handler = logging.handlers.RotatingFileHandler(
        log_path / "app.log",
        maxBytes=_MAX_BYTES,
        backupCount=_BACKUP_COUNT,
        encoding="utf-8",
    )
    app_handler.setLevel(numeric_level)
    app_handler.setFormatter(app_formatter)
    app_handler.addFilter(req_filter)

    error_handler = logging.handlers.RotatingFileHandler(
        log_path / "app.error.log",
        maxBytes=_MAX_BYTES,
        backupCount=_BACKUP_COUNT,
        encoding="utf-8",
    )
    error_handler.setLevel(logging.ERROR)
    error_handler.setFormatter(app_formatter)
    error_handler.addFilter(req_filter)

    root = logging.getLogger()
    root.setLevel(numeric_level)
    root.handlers.clear()
    root.addHandler(console_handler)
    root.addHandler(app_handler)
    root.addHandler(error_handler)

    for noisy in ("httpx", "httpcore", "uvicorn.access", "asyncio"):
        logging.getLogger(noisy).setLevel(logging.WARNING)

    arag_file_handler = logging.handlers.RotatingFileHandler(
        log_path / "arag.jsonl",
        maxBytes=_MAX_BYTES,
        backupCount=_BACKUP_COUNT,
        encoding="utf-8",
    )
    arag_file_handler.setLevel(logging.INFO)
    arag_file_handler.setFormatter(raw_formatter)

    arag_logger = logging.getLogger(ARAG_LOGGER_NAME)
    arag_logger.setLevel(logging.INFO)
    arag_logger.propagate = False
    arag_logger.handlers.clear()
    arag_logger.addHandler(arag_file_handler)


def get_arag_logger() -> logging.Logger:
    return logging.getLogger(ARAG_LOGGER_NAME)