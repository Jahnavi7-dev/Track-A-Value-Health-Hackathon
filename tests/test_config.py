"""Tests for src/config.py: .env loading and settings."""

import pytest

from src import config


def test_env_file_fills_unset_vars_but_never_overrides(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("LLM_PROVIDER=gemini\nLLM_MODEL=from-dotenv\nLLM_API_KEY=dotenv-key\n")
    monkeypatch.setenv("LLM_PROVIDER", "groq")   # already set: must win
    monkeypatch.delenv("LLM_MODEL")              # unset: taken from .env
    monkeypatch.delenv("LLM_API_KEY")

    assert config.load_env(env) is True
    s = config.get_settings()
    assert s.llm_provider == "groq"
    assert s.llm_model == "from-dotenv"
    assert s.llm_api_key == "dotenv-key"


def test_missing_env_file_is_fine(tmp_path):
    assert config.load_env(tmp_path / "nope.env") is False


def test_defaults(monkeypatch):
    for k in ("LLM_PROVIDER", "LLM_API_KEY", "LLM_MODEL", "LOG_LEVEL"):
        monkeypatch.delenv(k, raising=False)
    s = config.get_settings()
    assert (s.llm_provider, s.llm_api_key, s.llm_model, s.log_level) == ("none", "", "", "INFO")


def test_unknown_provider_is_a_clear_error(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    with pytest.raises(ValueError, match="not one of"):
        config.get_settings()


def test_repr_never_shows_the_key(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "sk-secret-123")
    text = repr(config.get_settings())
    assert "sk-secret-123" not in text and "<set>" in text


@pytest.mark.parametrize("value, expected", [("", 2), ("1", 1), ("8", 8)])
def test_llm_concurrency(monkeypatch, value, expected):
    monkeypatch.setenv("LLM_CONCURRENCY", value)
    assert config.get_settings().llm_concurrency == expected


@pytest.mark.parametrize("value", ["0", "-2", "four", "2.5"])
def test_bad_llm_concurrency_is_a_clear_error(monkeypatch, value):
    monkeypatch.setenv("LLM_CONCURRENCY", value)
    with pytest.raises(ValueError, match="LLM_CONCURRENCY"):
        config.get_settings()


@pytest.mark.parametrize("value, expected", [("", 5), ("1", 1), ("60", 60)])
def test_llm_rpm(monkeypatch, value, expected):
    monkeypatch.setenv("LLM_RPM", value)
    assert config.get_settings().llm_rpm == expected


@pytest.mark.parametrize("value", ["0", "-5", "fast"])
def test_bad_llm_rpm_is_a_clear_error(monkeypatch, value):
    monkeypatch.setenv("LLM_RPM", value)
    with pytest.raises(ValueError, match="LLM_RPM"):
        config.get_settings()
