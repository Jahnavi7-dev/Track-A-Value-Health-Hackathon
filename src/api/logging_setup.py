"""Structured logging: one JSON object per line, level from LOG_LEVEL.

    setup_logging()                      # once, at start-up (the API does it in main.py)
    log = logging.getLogger(__name__)
    log_event(log, "decision", claim_id="CLM-0001", decision="APPROVE", rule_id="R0")

    {"ts": "2026-12-15T10:02:11.123+00:00", "level": "INFO", "logger": "src.api.main",
     "event": "decision", "request_id": "3f2a...", "claim_id": "CLM-0001", ...}

The request ID is held in a contextvar. The API middleware sets it for each request, so
every line logged while that request runs carries it, including lines from the engine and
the extractor, which know nothing about HTTP. Outside a request it is "-".

Standard library only, so every script can use it without extra packages.
"""

from __future__ import annotations

import contextvars
import json
import logging
import sys
from datetime import datetime, timezone
from typing import Any

from src.config import get_settings

request_id_var: contextvars.ContextVar[str] = contextvars.ContextVar("request_id", default="-")

# Attributes every LogRecord has; anything else on a record came from `extra=` and is logged.
_RECORD_ATTRS = frozenset(vars(logging.LogRecord("", 0, "", 0, "", (), None))) | {"message", "asctime"}
_HANDLER_NAME = "claims-json"
# Third-party loggers that are chatty at INFO (one line per HTTP call); kept at WARNING.
_NOISY_LOGGERS = ("httpx", "google_genai.models", "google.auth")


class JsonFormatter(logging.Formatter):
    """Formats a record as one JSON line. Values that aren't JSON types are logged with str()."""

    def format(self, record: logging.LogRecord) -> str:
        entry: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "event": record.getMessage(),
            "request_id": request_id_var.get(),
        }
        for key, value in vars(record).items():
            if key not in _RECORD_ATTRS and not key.startswith("_"):
                entry[key] = value
        if record.exc_info:
            entry["exc_type"] = record.exc_info[0].__name__ if record.exc_info[0] else None
            entry["traceback"] = self.formatException(record.exc_info)
        return json.dumps(entry, default=str, ensure_ascii=False)


def setup_logging(level: str | None = None) -> None:
    """Send all logs to stderr as JSON lines at `level` (default: LOG_LEVEL; an unknown name means INFO).

    Safe to call more than once: it replaces its own handler instead of adding a second one,
    so tests and uvicorn reloads never print each line twice.
    """
    root = logging.getLogger()
    root.setLevel(getattr(logging, str(level or get_settings().log_level).upper(), logging.INFO))
    for handler in list(root.handlers):
        if handler.get_name() == _HANDLER_NAME:
            root.removeHandler(handler)
    handler = logging.StreamHandler(sys.stderr)
    handler.set_name(_HANDLER_NAME)
    handler.setFormatter(JsonFormatter())
    root.addHandler(handler)
    for name in _NOISY_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)


def log_event(logger: logging.Logger, event: str, level: int = logging.INFO, **fields: Any) -> None:
    """Log `event` with `fields` as top-level JSON keys.

    Field names that clash with LogRecord attributes (e.g. "message", "name") would make
    logging raise, so they get a "field_" prefix instead.
    """
    safe = {(f"field_{k}" if k in _RECORD_ATTRS else k): v for k, v in fields.items()}
    logger.log(level, event, extra=safe)
