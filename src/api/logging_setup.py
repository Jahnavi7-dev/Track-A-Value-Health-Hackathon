"""One logging setup for the API: key=value lines on stderr, level from LOG_LEVEL."""

from __future__ import annotations

import logging

FORMAT = "%(asctime)s level=%(levelname)s logger=%(name)s %(message)s"


def setup_logging(level: str = "INFO") -> None:
    """Configure the root logger once (later calls only change the level)."""
    root = logging.getLogger()
    if not any(getattr(h, "_claims_api", False) for h in root.handlers):
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter(FORMAT))
        handler._claims_api = True  # marks our handler so it isn't added twice
        root.addHandler(handler)
    root.setLevel(getattr(logging, str(level).upper(), logging.INFO))
    for noisy in ("httpx", "google_genai.models", "google.auth"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
