"""Currency extraction for R15 (v1.1): regex extractor, LLM normalisation, prompt, and cache invalidation."""

import hashlib
import json

import pytest

from src.extract import extract as ex
from src.extract.regex_extract import extract_bill_regex

# --------------------------------------------------------------------------- regex extractor


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Total Rs 640", "INR"),
        ("Total Rs. 640", "INR"),
        ("₹540.00", "INR"),
        ("INR 540/-", "INR"),
        ("Total $120.50", "USD"),
        ("Total US$ 99", "USD"),
        ("Amount USD 99", "USD"),
        ("€80", "EUR"),
        ("Total EUR 75", "EUR"),
        ("Amount 310", None),  # no marker: null, which the rules treat as INR
        ("Mrs Rao\nTotal 100", None),  # "Mrs" is not rupees
        ("Paid $20 (Rs 1,660)", None),  # two currencies: unclear
    ],
)
def test_regex_currency(text, expected):
    assert extract_bill_regex(text)["currency"] == expected


def test_regex_currency_doesnt_change_the_amount():
    out = extract_bill_regex("Cafe\nTotal $120.50")
    assert (out["amount"], out["currency"]) == (120.5, "USD")


# --------------------------------------------------------------------------- LLM normalisation


@pytest.mark.parametrize(
    "value, expected",
    [
        ("₹", "INR"),
        ("Rs", "INR"),
        ("rs.", "INR"),
        ("INR", "INR"),
        ("inr", "INR"),
        ("rupees", "INR"),
        ("$", "USD"),
        ("US$", "USD"),
        ("usd", "USD"),
        ("dollars", "USD"),
        ("€", "EUR"),
        ("eur", "EUR"),
        ("Euro", "EUR"),
        ("GBP", "GBP"),  # any other ISO-style code is kept (R15 fires)
        (None, None),
        ("", None),
        ("¥", None),  # unclear -> null
        ("US Dollar", None),
        (12, None),
    ],
)
def test_normalise_currency(value, expected):
    assert ex.normalise({"currency": value})["currency"] == expected


def test_prompt_asks_for_currency_and_amount_without_conversion():
    assert '"currency": string or null' in ex.PROMPT_TEMPLATE
    assert "never convert" in ex.PROMPT_TEMPLATE


# --------------------------------------------------------------------------- cache: old prompt version is not reused

BILL = "Cafe\nTotal $120.50"


def test_cache_from_prompt_v1_is_ignored(monkeypatch, tmp_path):
    """A v1 entry has no currency; reusing it would hide a USD bill from R15."""
    monkeypatch.setenv("LLM_PROVIDER", "gemini")
    monkeypatch.setenv("LLM_API_KEY", "test-key")
    monkeypatch.setenv("LLM_MODEL", "test-model")
    monkeypatch.setattr(ex, "CACHE_DIR", tmp_path)
    monkeypatch.setattr(ex, "_rate_sleep", lambda s: None)
    old = {k: None for k in ex.EXTRACTED_FIELDS if k != "currency"}
    old.update(vendor="Cafe", amount=120.5, amount_ambiguous=False, category="meal", has_alcohol=False)
    path = tmp_path / f"{hashlib.sha256(BILL.encode()).hexdigest()}.json"
    path.write_text(json.dumps({"provider": "gemini", "model": "test-model", "prompt_version": "v1", "extracted": old}))
    calls = []

    def llm(prompt, provider, model, api_key):
        calls.append(prompt)
        return json.dumps({**old, "currency": "$"})

    monkeypatch.setattr(ex, "_call_llm", llm)
    out = ex.extract_bill(BILL)
    assert len(calls) == 1 and out["currency"] == "USD"
    assert ex.PROMPT_VERSION == "v2" and json.loads(path.read_text())["prompt_version"] == "v2"
