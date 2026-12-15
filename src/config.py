"""Settings from environment variables (contracts/interfaces.md §5).

The repo-root .env file is loaded once, when this module is imported. Variables that are
already set in the environment always win (override=False), so a shell export, CI or
Docker setting is never replaced by .env.

Minimal version created by Member 2 for the extractor; Member 3 owns this file and
may replace it (e.g. with pydantic-settings) as long as get_settings() keeps these fields.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = ROOT / ".env"
LLM_PROVIDERS = ("none", "gemini", "groq", "ollama")
DEFAULT_LLM_CONCURRENCY = 2  # parallel LLM calls
DEFAULT_LLM_RPM = 5          # LLM calls per minute, shared by all threads (Gemini free tier: 5)


def load_env(path: Path | str = ENV_FILE) -> bool:
    """Load a .env file into os.environ without overriding variables that are already set.

    Returns True if the file existed. A missing file is fine: the defaults apply.
    """
    return load_dotenv(path, override=False)


load_env()


@dataclass(frozen=True)
class Settings:
    llm_provider: str
    llm_api_key: str
    llm_model: str
    log_level: str
    llm_concurrency: int = DEFAULT_LLM_CONCURRENCY
    llm_rpm: int = DEFAULT_LLM_RPM
    database_url: str = ""  # empty = no database configured

    def __repr__(self) -> str:  # never show the API key in logs or tracebacks
        return (
            f"Settings(llm_provider={self.llm_provider!r}, llm_model={self.llm_model!r}, "
            f"llm_api_key={'<set>' if self.llm_api_key else '<empty>'}, log_level={self.log_level!r}, "
            f"llm_concurrency={self.llm_concurrency}, llm_rpm={self.llm_rpm}, "
            f"database_url={'<set>' if self.database_url else '<empty>'})"  # the URL holds a password
        )


def get_settings() -> Settings:
    """Read settings from the environment on every call, so changes take effect immediately.

    Raises ValueError with a clear message for an unknown LLM_PROVIDER or a bad LLM_CONCURRENCY / LLM_RPM.
    """
    concurrency = _positive_int("LLM_CONCURRENCY", DEFAULT_LLM_CONCURRENCY)
    rpm = _positive_int("LLM_RPM", DEFAULT_LLM_RPM)
    provider = os.environ.get("LLM_PROVIDER", "none").strip().lower() or "none"
    if provider not in LLM_PROVIDERS:
        raise ValueError(f"LLM_PROVIDER={provider!r} is not one of {', '.join(LLM_PROVIDERS)}")
    return Settings(
        llm_provider=provider,
        llm_api_key=os.environ.get("LLM_API_KEY", "").strip(),
        llm_model=os.environ.get("LLM_MODEL", "").strip(),
        log_level=os.environ.get("LOG_LEVEL", "INFO").strip().upper() or "INFO",
        llm_concurrency=concurrency,
        llm_rpm=rpm,
        database_url=os.environ.get("DATABASE_URL", "").strip(),
    )


def _positive_int(name: str, default: int) -> int:
    raw = os.environ.get(name, "").strip()
    try:
        value = int(raw) if raw else default
    except ValueError:
        value = 0
    if value < 1:
        raise ValueError(f"{name}={raw!r} must be a whole number >= 1")
    return value
