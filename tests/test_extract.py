"""Tests for the LLM extractor. The LLM call is mocked: no network."""

import hashlib
import json
import logging

import pytest

from src.extract import extract as ex
from src.extract.regex_extract import extract_bill_regex

BILL = "Saravana Bhavan\nBill No: SB-4471\nDate: 03/11/2026 13:20\nMeals x2  540.00\nGST 5%  27.00\nTOTAL  567.00\nGSTIN 29ABCDE1234F1Z5"

GOOD = {
    "vendor": "Saravana Bhavan",
    "bill_number": "SB-4471",
    "bill_date": "2026-11-03",
    "bill_time": "13:20",
    "amount": 567.0,
    "amount_ambiguous": False,
    "category": "meal",
    "gst_number": "29ABCDE1234F1Z5",
    "nights": None,
    "train_class": None,
    "cab_route_tag": None,
    "has_alcohol": False,
}


class FakeLLM:
    """Stands in for _call_llm: returns the queued responses in order (an Exception is raised)."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = []

    def __call__(self, prompt, provider, model, api_key):
        self.calls.append({"prompt": prompt, "provider": provider, "model": model})
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


@pytest.fixture
def llm(monkeypatch, tmp_path):
    """LLM provider set to gemini, cache in a temp dir. Returns a function to install a FakeLLM."""
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    monkeypatch.setattr(ex, "CACHE_DIR", tmp_path / "cache")

    def install(*responses):
        fake = FakeLLM(*responses)
        monkeypatch.setattr(ex, "_call_llm", fake)
        return fake

    return install


def cache_file(tmp_cache_dir, raw_text):
    return tmp_cache_dir / f"{hashlib.sha256(raw_text.encode('utf-8')).hexdigest()}.json"


# --------------------------------------------------------------------------- provider = none

def test_provider_none_uses_regex_and_never_calls_llm(monkeypatch, tmp_path):
    monkeypatch.setenv("LLM_PROVIDER", "none")
    monkeypatch.setattr(ex, "CACHE_DIR", tmp_path / "cache")
    monkeypatch.setattr(ex, "_call_llm", lambda *a, **k: pytest.fail("LLM must not be called"))
    assert ex.extract_bill(BILL) == extract_bill_regex(BILL)
    assert not (tmp_path / "cache").exists()


def test_provider_unset_defaults_to_none(monkeypatch):
    monkeypatch.delenv("LLM_PROVIDER", raising=False)
    monkeypatch.setattr(ex, "_call_llm", lambda *a, **k: pytest.fail("LLM must not be called"))
    assert ex.extract_bill(BILL) == extract_bill_regex(BILL)


# --------------------------------------------------------------------------- valid JSON

def test_valid_json_is_returned_and_cached(llm, tmp_path):
    fake = llm(json.dumps(GOOD))
    assert ex.extract_bill(BILL) == GOOD
    assert len(fake.calls) == 1
    assert fake.calls[0]["model"] == "test-model" and BILL in fake.calls[0]["prompt"]
    entry = json.loads(cache_file(tmp_path / "cache", BILL).read_text())
    assert entry["extracted"] == GOOD and entry["provider"] == "gemini" and entry["model"] == "test-model"


def test_valid_json_is_normalised_like_the_regex_extractor(llm):
    llm(json.dumps({
        **GOOD,
        "bill_date": "03/11/2026",       # day-first
        "bill_time": "1:20 PM",
        "amount": "Rs 567.00",
        "category": "Meal",
        "gst_number": " 29abcde1234f1z5 ",
        "extra_key": "dropped",
    }))
    assert ex.extract_bill(BILL) == GOOD


def test_json_in_code_fence_is_accepted(llm):
    llm("```json\n" + json.dumps(GOOD) + "\n```")
    assert ex.extract_bill(BILL) == GOOD


def test_ambiguous_amount_is_nulled(llm):
    llm(json.dumps({**GOOD, "amount": 567.0, "amount_ambiguous": True}))
    out = ex.extract_bill(BILL)
    assert out["amount_ambiguous"] is True and out["amount"] is None


def test_missing_keys_become_null(llm):
    llm(json.dumps({"vendor": "Saravana Bhavan", "bill_number": None, "bill_date": None,
                    "amount": None, "category": None, "gst_number": None}))
    out = ex.extract_bill(BILL)
    assert set(out) == set(GOOD)
    assert out["bill_time"] is None and out["amount_ambiguous"] is False


# --------------------------------------------------------------------------- invalid -> retry -> fallback

def test_invalid_json_twice_falls_back_to_regex(llm, tmp_path, caplog):
    fake = llm("not json", "{still not json")
    with caplog.at_level(logging.WARNING, logger="src.extract.extract"):
        out = ex.extract_bill(BILL)
    assert out == extract_bill_regex(BILL)
    assert len(fake.calls) == 2                      # one try + one retry
    assert any(r.getMessage().startswith("extraction_fallback") for r in caplog.records)
    assert not cache_file(tmp_path / "cache", BILL).exists()   # fallbacks are not cached


def test_invalid_then_valid_on_retry(llm, caplog):
    fake = llm("oops", json.dumps(GOOD))
    with caplog.at_level(logging.WARNING, logger="src.extract.extract"):
        assert ex.extract_bill(BILL) == GOOD
    assert len(fake.calls) == 2
    assert not any(r.getMessage().startswith("extraction_fallback") for r in caplog.records)


@pytest.mark.parametrize("bad", [
    {**GOOD, "category": "food"},           # not in the enum
    {**GOOD, "gst_number": "NOT-A-GSTIN"},  # fails the pattern
    {**GOOD, "amount": -5},                 # below minimum
    {**GOOD, "bill_date": "sometime"},      # not a date
    [GOOD],                                 # not an object
])
def test_schema_invalid_response_falls_back(llm, bad):
    fake = llm(json.dumps(bad), json.dumps(bad))
    assert ex.extract_bill(BILL) == extract_bill_regex(BILL)
    assert len(fake.calls) == 2


def test_llm_error_falls_back(llm, caplog):
    llm(TimeoutError("rate limited"), ConnectionError("down"))
    with caplog.at_level(logging.WARNING, logger="src.extract.extract"):
        assert ex.extract_bill(BILL) == extract_bill_regex(BILL)
    assert any("extraction_fallback" in r.getMessage() for r in caplog.records)


def test_unknown_provider_falls_back_without_raising(monkeypatch, caplog):
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    with caplog.at_level(logging.WARNING, logger="src.extract.extract"):
        assert ex.extract_bill(BILL) == extract_bill_regex(BILL)
    assert any("extraction_fallback" in r.getMessage() for r in caplog.records)


@pytest.mark.parametrize("bad", [None, "", "   ", 42])
def test_never_raises_on_bad_input(llm, bad):
    llm()  # LLM must not be needed
    assert set(ex.extract_bill(bad)) == set(GOOD)


# --------------------------------------------------------------------------- cache

def test_cache_hit_skips_llm(llm, tmp_path):
    path = cache_file(tmp_path / "cache", BILL)
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps({"provider": "gemini", "model": "test-model",
                                "prompt_version": ex.PROMPT_VERSION, "extracted": GOOD}))
    fake = llm()  # no responses queued: any call would fail
    assert ex.extract_bill(BILL) == GOOD
    assert fake.calls == []


def test_second_call_uses_cache(llm):
    fake = llm(json.dumps(GOOD))
    assert ex.extract_bill(BILL) == GOOD
    assert ex.extract_bill(BILL) == GOOD
    assert len(fake.calls) == 1


@pytest.mark.parametrize("entry", [
    {"provider": "gemini", "model": "other-model", "prompt_version": "v1", "extracted": GOOD},  # other model
    {"provider": "gemini", "model": "test-model", "prompt_version": "v0", "extracted": GOOD},   # old prompt
    {"provider": "gemini", "model": "test-model", "prompt_version": "v1", "extracted": {"x": 1}},  # invalid
])
def test_stale_or_corrupt_cache_is_ignored(llm, tmp_path, entry):
    path = cache_file(tmp_path / "cache", BILL)
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(entry))
    fake = llm(json.dumps(GOOD))
    assert ex.extract_bill(BILL) == GOOD
    assert len(fake.calls) == 1


def test_unreadable_cache_file_is_ignored(llm, tmp_path):
    path = cache_file(tmp_path / "cache", BILL)
    path.parent.mkdir(parents=True)
    path.write_text("{corrupt")
    llm(json.dumps(GOOD))
    assert ex.extract_bill(BILL) == GOOD


# --------------------------------------------------------------------------- extract_claim

def test_extract_claim_fills_every_bill_without_mutating(monkeypatch, mock_claims):
    monkeypatch.setenv("LLM_PROVIDER", "none")
    claim = next(c for c in mock_claims if len(c["bills"]) > 1)   # CLM-9002 has 2 bills
    blanked = json.loads(json.dumps(claim))
    for bill in blanked["bills"]:
        bill["extracted"] = {k: None for k in GOOD}
    before = json.dumps(blanked, sort_keys=True)

    out = ex.extract_claim(blanked)

    assert json.dumps(blanked, sort_keys=True) == before          # input untouched
    assert [b["extracted"] for b in out["bills"]] == [b["extracted"] for b in claim["bills"]]


@pytest.mark.parametrize("bad", [{}, {"bills": None}, {"bills": [{"bill_id": "BILL-1"}]}, None])
def test_extract_claim_never_raises(monkeypatch, bad):
    monkeypatch.setenv("LLM_PROVIDER", "none")
    ex.extract_claim(bad)


# --------------------------------------------------------------------------- logging

SECRET = "sk-secret-123"


def test_info_logs_provider_and_model_once(llm, monkeypatch, caplog):
    monkeypatch.setattr(ex, "_announced", set())
    llm(json.dumps(GOOD), json.dumps(GOOD))
    with caplog.at_level(logging.INFO, logger="src.extract.extract"):
        ex.extract_bill(BILL)
        ex.extract_bill(BILL + "\n")  # second bill, same provider/model
    info = [r.getMessage() for r in caplog.records if r.levelno == logging.INFO]
    assert info == ["extraction_provider provider=gemini model=test-model"]


def test_info_logs_regex_for_provider_none(monkeypatch, caplog):
    monkeypatch.setattr(ex, "_announced", set())
    with caplog.at_level(logging.INFO, logger="src.extract.extract"):
        ex.extract_bill(BILL)
    assert "extraction_provider provider=none model=regex" in [r.getMessage() for r in caplog.records]


def test_fallback_warning_has_reason_and_hides_key(llm, monkeypatch, caplog):
    monkeypatch.setenv("LLM_API_KEY", SECRET)
    llm(PermissionError(f"API key {SECRET} not valid"), PermissionError(f"API key {SECRET} not valid"))
    with caplog.at_level(logging.WARNING, logger="src.extract.extract"):
        ex.extract_bill(BILL)
    fallback = [r for r in caplog.records if r.getMessage().startswith("extraction_fallback")]
    assert len(fallback) == 1 and fallback[0].levelno == logging.WARNING
    msg = fallback[0].getMessage()
    assert "provider=gemini" in msg and "PermissionError" in msg and "not valid" in msg
    assert all(SECRET not in r.getMessage() for r in caplog.records)


def test_empty_key_falls_back_without_calling_llm(llm, monkeypatch, caplog):
    monkeypatch.setenv("LLM_API_KEY", "")
    fake = llm()
    with caplog.at_level(logging.WARNING, logger="src.extract.extract"):
        assert ex.extract_bill(BILL) == extract_bill_regex(BILL)
    assert fake.calls == []
    assert any("LLM_API_KEY is empty" in r.getMessage() for r in caplog.records)
