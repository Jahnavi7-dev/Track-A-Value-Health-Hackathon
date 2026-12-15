"""Tests for the settings Member 3 added to src/config.py (database, data version, seed, log level).

Member 2's tests/test_config.py covers the LLM settings and .env loading.
"""

import pytest

from src import config


@pytest.fixture
def clean_env(monkeypatch):
    for name in ("DATABASE_URL", "DATA_VERSION", "SEED", "LOG_LEVEL", "GIT_SHA"):
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def test_defaults(clean_env):
    s = config.get_settings()
    assert (s.database_url, s.data_version, s.seed, s.log_level) == ("", "T", 42, "INFO")


@pytest.mark.parametrize(
    "name, raw, field, expected",
    [
        ("DATA_VERSION", "O", "data_version", "O"),
        ("DATA_VERSION", " o ", "data_version", "O"),
        ("LOG_LEVEL", "debug", "log_level", "DEBUG"),
        ("SEED", "0", "seed", 0),
        ("SEED", "7", "seed", 7),
        ("DATABASE_URL", "postgresql://u:p@h:5432/d", "database_url", "postgresql://u:p@h:5432/d"),
        ("GIT_SHA", " 377a0a0 ", "git_sha", "377a0a0"),
    ],
)
def test_values_are_read_and_normalised(clean_env, name, raw, field, expected):
    clean_env.setenv(name, raw)
    assert getattr(config.get_settings(), field) == expected


@pytest.mark.parametrize(
    "name, raw, message",
    [
        ("DATA_VERSION", "X", "DATA_VERSION='X' is not one of O, T"),
        ("LOG_LEVEL", "LOUD", "LOG_LEVEL='LOUD' is not one of"),
        ("SEED", "-1", "SEED='-1' must be a whole number >= 0"),
        ("SEED", "abc", "SEED='abc' must be a whole number >= 0"),
    ],
)
def test_bad_values_name_the_variable(clean_env, name, raw, message):
    clean_env.setenv(name, raw)
    with pytest.raises(ValueError, match=message):
        config.get_settings()


def test_missing_database_url_says_how_to_fix_it(clean_env):
    with pytest.raises(ValueError, match="DATABASE_URL is not set. Copy .env.example to .env"):
        config.get_settings().require_database_url()


def test_require_database_url_returns_it(clean_env):
    clean_env.setenv("DATABASE_URL", "postgresql://u:p@h/d")
    assert config.get_settings().require_database_url() == "postgresql://u:p@h/d"


def test_repr_hides_db_password(clean_env):
    clean_env.setenv("DATABASE_URL", "postgresql://claims:hunter2@localhost/claims")
    text = repr(config.get_settings())
    assert "hunter2" not in text and "database_url='<set>'" not in text and "database_url=<set>" in text


def test_env_example_lists_every_setting():
    """.env.example documents every variable get_settings() reads (interfaces.md §5)."""
    example = (config.ROOT / ".env.example").read_text(encoding="utf-8")
    names = {line.split("=", 1)[0] for line in example.splitlines() if "=" in line and not line.startswith("#")}
    read = {
        "LLM_PROVIDER",
        "LLM_API_KEY",
        "LLM_MODEL",
        "LOG_LEVEL",
        "LLM_CONCURRENCY",
        "LLM_RPM",
        "DATABASE_URL",
        "DATA_VERSION",
        "SEED",
    }
    assert read <= names, f"missing from .env.example: {sorted(read - names)}"


@pytest.mark.parametrize(
    ("git_sha", "render", "expected"),
    [
        ("1a2b3c4", "ffffffffffff", "1a2b3c4"),  # make run / docker build argument wins
        ("unknown", "abcdef1234567", "abcdef1"),  # Docker default + Render: Render's commit, short
        ("", "abcdef1234567", "abcdef1"),
        ("", "", ""),  # neither: /version falls back to git in the repo
    ],
)
def test_git_sha_from_build_or_render(monkeypatch, git_sha, render, expected):
    monkeypatch.setenv("GIT_SHA", git_sha)
    monkeypatch.setenv("RENDER_GIT_COMMIT", render)
    assert config.get_settings().git_sha == expected
