"""Settings from environment variables (contracts/interfaces.md §5). The ONE config module.

The repo-root .env file is loaded once, when this module is imported. Variables that are
already set in the environment always win (override=False), so a shell export, CI or
Docker setting is never replaced by .env.

get_settings() reads the environment on every call, so a changed variable takes effect
immediately (tests rely on this). Every value is validated, and a bad one raises
ValueError naming the variable, so a misconfigured run fails at start-up with a clear
message instead of deep inside a request.

Started by Member 2 for the extractor (LLM_* fields); extended by Member 3 with the
database, data-version and seed settings.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[1]
ENV_FILE = ROOT / ".env"
LLM_PROVIDERS = ("none", "gemini", "groq", "ollama")
DATA_VERSIONS = ("O", "T")  # O = organisers' data, T = our generated data (interfaces.md §0)
LOG_LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")
DEFAULT_LLM_CONCURRENCY = 2  # parallel LLM calls
DEFAULT_LLM_RPM = 5  # LLM calls per minute, shared by all threads (Gemini free tier: 5)
DEFAULT_DATA_VERSION = "T"
DEFAULT_SEED = 42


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
    database_url: str = ""
    data_version: str = DEFAULT_DATA_VERSION
    seed: int = DEFAULT_SEED
    git_sha: str = ""  # set by `make run` / the Docker build, never by hand; /version reports it

    def __repr__(self) -> str:  # never show the API key or the DB password in logs or tracebacks
        return (
            f"Settings(llm_provider={self.llm_provider!r}, llm_model={self.llm_model!r}, "
            f"llm_api_key={'<set>' if self.llm_api_key else '<empty>'}, log_level={self.log_level!r}, "
            f"llm_concurrency={self.llm_concurrency}, llm_rpm={self.llm_rpm}, "
            f"database_url={'<set>' if self.database_url else '<empty>'}, "
            f"data_version={self.data_version!r}, seed={self.seed}, git_sha={self.git_sha!r})"
        )

    def require_database_url(self) -> str:
        """DATABASE_URL, or a ValueError that says how to fix it.

        Not checked in get_settings(): the rule tests and the regex extractor run without a
        database, so only code that actually connects asks for it.
        """
        if not self.database_url:
            raise ValueError(
                "DATABASE_URL is not set. Copy .env.example to .env (make setup does this) "
                "or export DATABASE_URL=postgresql://user:password@host:5432/dbname"
            )
        return self.database_url


def get_settings() -> Settings:
    """Read and validate settings from the environment on every call.

    Raises ValueError with a clear message for an unknown LLM_PROVIDER, DATA_VERSION or
    LOG_LEVEL, or a bad LLM_CONCURRENCY / LLM_RPM / SEED.
    """
    provider = _choice("LLM_PROVIDER", "none", LLM_PROVIDERS, str.lower)
    return Settings(
        llm_provider=provider,
        llm_api_key=_str("LLM_API_KEY"),
        llm_model=_str("LLM_MODEL"),
        log_level=_choice("LOG_LEVEL", "INFO", LOG_LEVELS, str.upper),
        llm_concurrency=_int("LLM_CONCURRENCY", DEFAULT_LLM_CONCURRENCY, minimum=1),
        llm_rpm=_int("LLM_RPM", DEFAULT_LLM_RPM, minimum=1),
        database_url=_str("DATABASE_URL"),
        data_version=_choice("DATA_VERSION", DEFAULT_DATA_VERSION, DATA_VERSIONS, str.upper),
        seed=_int("SEED", DEFAULT_SEED, minimum=0),
        git_sha=_git_sha(),
    )


def _str(name: str) -> str:
    return os.environ.get(name, "").strip()


def _git_sha() -> str:
    """GIT_SHA (make run, Docker build), else the commit a host deployed (Render: RENDER_GIT_COMMIT), short."""
    sha = _str("GIT_SHA")
    if sha and sha != "unknown":  # the Dockerfile's default when no build argument was given
        return sha
    return _str("RENDER_GIT_COMMIT")[:7]


def _choice(name: str, default: str, allowed: tuple[str, ...], normalise) -> str:
    value = normalise(_str(name)) or default
    if value not in allowed:
        raise ValueError(f"{name}={value!r} is not one of {', '.join(allowed)}")
    return value


def _int(name: str, default: int, minimum: int) -> int:
    raw = _str(name)
    try:
        value = int(raw) if raw else default
    except ValueError:
        value = minimum - 1
    if value < minimum:
        raise ValueError(f"{name}={raw!r} must be a whole number >= {minimum}")
    return value
