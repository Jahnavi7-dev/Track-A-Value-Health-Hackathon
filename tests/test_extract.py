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
    "currency": None,  # v1.1 (R15); null = INR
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
    got = [dict(b["extracted"]) for b in out["bills"]]
    for g in got:  # the samples predate v1.1: no currency key, which means INR
        assert g.pop("currency") in (None, "INR")
    assert got == [b["extracted"] for b in claim["bills"]]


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


# =========================================================================== retries, timeout, parallel, Gemini call

import threading
import time
from types import SimpleNamespace

import httpx
from google.genai import errors as genai_errors


def server_error(code=503):
    cls = genai_errors.ServerError if code >= 500 else genai_errors.ClientError
    status = {503: "UNAVAILABLE", 429: "RESOURCE_EXHAUSTED", 400: "INVALID_ARGUMENT"}.get(code, "ERROR")
    return cls(code, {"error": {"code": code, "message": "This model is currently experiencing high demand.", "status": status}})


class FakeClock:
    """Thread-safe fake monotonic clock; sleeping advances it instantly."""

    def __init__(self):
        self.t = 1000.0
        self.lock = threading.Lock()

    def now(self):
        with self.lock:
            return self.t

    def advance(self, seconds):
        with self.lock:
            self.t += seconds


@pytest.fixture(autouse=True)
def clock(monkeypatch):
    """Fake time for the module: backoff waits and rate-limiter waits are recorded, not slept."""
    c = FakeClock()
    c.sleeps, c.rate_waits = [], []
    monkeypatch.setattr(ex, "_clock", c.now)
    monkeypatch.setattr(ex, "_sleep", lambda s: (c.sleeps.append(s), c.advance(s)))
    monkeypatch.setattr(ex, "_rate_sleep", lambda s: (c.rate_waits.append(s), c.advance(s)))
    monkeypatch.setattr(ex, "_limiter", None)  # a fresh limiter per test
    return c


@pytest.fixture
def sleeps(clock):
    """Backoff / provider-asked waits (not rate-limiter spacing)."""
    return clock.sleeps


def fallback_messages(caplog):
    return [r.getMessage() for r in caplog.records if r.getMessage().startswith("extraction_fallback")]


# --------------------------------------------------------------------------- timeout

def test_timeout_falls_back_without_retry_and_without_cache(llm, tmp_path, sleeps, caplog):
    fake = llm(httpx.ReadTimeout("timed out"))
    with caplog.at_level(logging.WARNING, logger="src.extract.extract"):
        assert ex.extract_bill(BILL) == extract_bill_regex(BILL)
    assert len(fake.calls) == 1 and sleeps == []
    msgs = fallback_messages(caplog)
    assert len(msgs) == 1 and "reason=timeout" in msgs[0]
    assert caplog.records[-1].levelno == logging.WARNING
    assert not cache_file(tmp_path / "cache", BILL).exists()


def test_builtin_timeout_error_is_a_timeout_too(llm, caplog):
    llm(TimeoutError("read timed out"))
    with caplog.at_level(logging.WARNING, logger="src.extract.extract"):
        ex.extract_bill(BILL)
    assert "reason=timeout" in fallback_messages(caplog)[0]


# --------------------------------------------------------------------------- 503 / 429 backoff

@pytest.mark.parametrize("code", [503, 429])
def test_transient_error_then_success(llm, tmp_path, sleeps, caplog, code):
    fake = llm(server_error(code), json.dumps(GOOD))
    with caplog.at_level(logging.WARNING, logger="src.extract.extract"):
        assert ex.extract_bill(BILL) == GOOD
    assert len(fake.calls) == 2 and sleeps == [2]
    assert fallback_messages(caplog) == []
    assert cache_file(tmp_path / "cache", BILL).exists()      # LLM result cached


@pytest.mark.parametrize("code", [503, 429])
def test_transient_error_every_time_falls_back_after_two_retries(llm, tmp_path, sleeps, caplog, code):
    fake = llm(server_error(code), server_error(code), server_error(code), json.dumps(GOOD))
    with caplog.at_level(logging.WARNING, logger="src.extract.extract"):
        assert ex.extract_bill(BILL) == extract_bill_regex(BILL)
    assert len(fake.calls) == 3                                # 1 try + 2 retries, never a 4th
    assert sleeps == [2, 5]
    msgs = fallback_messages(caplog)
    assert len(msgs) == 1 and f"({code})" in msgs[0]
    assert not cache_file(tmp_path / "cache", BILL).exists()  # fallback never cached


@pytest.mark.parametrize("exc", [server_error(400), server_error(401), ConnectionError("refused")])
def test_other_errors_fall_back_without_retry(llm, sleeps, exc):
    fake = llm(exc, json.dumps(GOOD))
    assert ex.extract_bill(BILL) == extract_bill_regex(BILL)
    assert len(fake.calls) == 1 and sleeps == []


def test_no_cache_on_any_fallback_and_next_run_tries_llm_again(llm, tmp_path):
    llm("not json", "still not json")
    ex.extract_bill(BILL)
    assert not cache_file(tmp_path / "cache", BILL).exists()
    fake = llm(json.dumps(GOOD))                               # a later run
    assert ex.extract_bill(BILL) == GOOD and len(fake.calls) == 1


# --------------------------------------------------------------------------- has_alcohol normalisation

@pytest.mark.parametrize("text, llm_value, category, expected", [
    ("Paradise Biryani\nTotal Rs 640", None, "meal", False),   # meal, no alcohol words -> false
    ("Bar\nBeer x2 400\nTotal 400", None, "meal", None),        # alcohol word present: leave the LLM's null
    ("Pub\nKingfisher 300", True, "meal", True),                # LLM's true is kept
    ("QuickRide Cabs\nFare 420", None, "cab", None),            # not a meal: unknown stays null
])
def test_has_alcohol_normalisation(text, llm_value, category, expected):
    out = ex.normalise({**GOOD, "category": category, "has_alcohol": llm_value}, text)
    assert out["has_alcohol"] is expected


# --------------------------------------------------------------------------- parallel extraction

class SlowLLM:
    """Answers from the bill text after a per-bill delay; tracks how many calls run at once."""

    def __init__(self, delays, fail=()):
        self.delays, self.fail = delays, set(fail)
        self.active = self.max_active = 0
        self.lock = threading.Lock()

    def __call__(self, prompt, provider, model, api_key):
        vendor = prompt.split("<<<\n", 1)[1].split("\n", 1)[0]
        with self.lock:
            self.active += 1
            self.max_active = max(self.max_active, self.active)
        try:
            time.sleep(self.delays[vendor])
            if vendor in self.fail:
                raise httpx.ReadTimeout("timed out")
            return json.dumps({**GOOD, "vendor": vendor})
        finally:
            with self.lock:
                self.active -= 1


def bill_claim(claim_id, vendors):
    return {"claim_id": claim_id, "bills": [
        {"bill_id": f"BILL-{claim_id[-1]}{i:04d}", "raw_text": f"{v}\nTOTAL 567.00", "extracted": {}}
        for i, v in enumerate(vendors)]}


def test_parallel_extraction_keeps_claim_and_bill_order(llm, monkeypatch):
    monkeypatch.setenv("LLM_CONCURRENCY", "4")
    vendors = [f"Vendor {i}" for i in range(8)]
    slow = SlowLLM({v: 0.02 * (8 - i) for i, v in enumerate(vendors)})   # first bill is slowest
    monkeypatch.setattr(ex, "_call_llm", slow)
    claims = [bill_claim("CLM-0001", vendors[:3]), bill_claim("CLM-0002", vendors[3:])]
    out = ex.extract_claims(claims)
    got = [[b["extracted"]["vendor"] for b in c["bills"]] for c in out]
    assert got == [vendors[:3], vendors[3:]]
    assert 1 < slow.max_active <= 4


def test_concurrency_setting_is_respected(llm, monkeypatch):
    monkeypatch.setenv("LLM_CONCURRENCY", "1")
    vendors = [f"Vendor {i}" for i in range(4)]
    slow = SlowLLM({v: 0.01 for v in vendors})
    monkeypatch.setattr(ex, "_call_llm", slow)
    ex.extract_claim(bill_claim("CLM-0001", vendors))
    assert slow.max_active == 1


def test_one_failing_bill_does_not_block_the_others(llm, monkeypatch):
    monkeypatch.setenv("LLM_CONCURRENCY", "4")
    vendors = ["Slow Fail", "Fast A", "Fast B"]
    slow = SlowLLM({"Slow Fail": 0.05, "Fast A": 0.0, "Fast B": 0.0}, fail={"Slow Fail"})
    monkeypatch.setattr(ex, "_call_llm", slow)
    out = ex.extract_claim(bill_claim("CLM-0001", vendors))
    bills = out["bills"]
    assert bills[0]["extracted"] == extract_bill_regex(bills[0]["raw_text"])   # fell back
    assert [b["extracted"]["vendor"] for b in bills[1:]] == ["Fast A", "Fast B"]  # LLM


def test_extract_claim_still_returns_input_shape(llm, monkeypatch, mock_claims):
    monkeypatch.setenv("LLM_PROVIDER", "none")
    assert [ex.extract_claim(c)["claim_id"] for c in mock_claims] == [c["claim_id"] for c in mock_claims]


# --------------------------------------------------------------------------- the Gemini call itself (SDK faked)

class FakeGenaiClient:
    """Stands in for google.genai.Client; records how it was built and called."""

    instances = []

    def __init__(self, api_key=None, http_options=None):
        self.api_key, self.http_options, self.configs = api_key, http_options, []
        FakeGenaiClient.instances.append(self)
        self.models = SimpleNamespace(generate_content=self._generate)

    def _generate(self, model, contents, config):
        self.configs.append(config)
        if FakeGenaiClient.always_400 or (FakeGenaiClient.reject_all_thinking and config.thinking_config is not None):
            raise genai_errors.ClientError(400, {"error": {"code": 400, "status": "INVALID_ARGUMENT",
                                                          "message": FakeGenaiClient.message_400}})
        parts = [SimpleNamespace(text="thinking...", thought=True), SimpleNamespace(text=json.dumps(GOOD), thought=None)]
        return SimpleNamespace(candidates=[SimpleNamespace(content=SimpleNamespace(parts=parts))])


@pytest.fixture
def fake_genai(monkeypatch):
    from google import genai
    FakeGenaiClient.instances = []
    FakeGenaiClient.reject_all_thinking = False
    FakeGenaiClient.always_400 = False
    FakeGenaiClient.message_400 = "Thinking is not supported by this model."
    monkeypatch.setattr(genai, "Client", FakeGenaiClient)
    monkeypatch.setattr(ex, "_NO_THINKING_CONFIG", set())
    return FakeGenaiClient


@pytest.mark.parametrize("model, budget", [("gemini-2.5-flash-lite", 0), ("gemini-2.5-flash", 0), ("gemini-2.5-pro", 128)])
def test_gemini_call_uses_timeout_and_minimal_thinking(fake_genai, model, budget):
    text = ex._call_llm("prompt", "gemini", model, "key")
    client = fake_genai.instances[0]
    assert client.http_options.timeout == ex.TIMEOUT_SECONDS * 1000            # milliseconds
    assert client.configs[0].thinking_config.thinking_budget == budget
    assert json.loads(text) == GOOD                                            # thought parts ignored


def test_gemini_call_signals_a_rejected_thinking_setting_and_remembers_the_model(fake_genai):
    """The Gemini call itself doesn't retry: it remembers the model and signals the retry loop."""
    fake_genai.reject_all_thinking = True
    with pytest.raises(ex.ThinkingConfigRejected):
        ex._call_llm("prompt", "gemini", "old-model", "key")
    assert "old-model" in ex._NO_THINKING_CONFIG
    assert json.loads(ex._call_llm("prompt", "gemini", "old-model", "key")) == GOOD   # no setting now
    assert [c.thinking_config is None for client in fake_genai.instances for c in client.configs] == [False, True]


def all_configs(fake_genai):
    return [c for client in fake_genai.instances for c in client.configs]


def test_bare_400_to_a_thinking_request_retries_once_without_it(llm, fake_genai, monkeypatch, clock, caplog):
    """What gemini-3.5-flash-lite really does: a bare 400 with no mention of thinking.

    The retry without the setting goes through the retry loop, so it waits for its own rate-limiter slot.
    """
    monkeypatch.setenv("LLM_MODEL", "gemini-3.5-flash-lite")   # LLM_RPM default 5: slots 12 s apart
    fake_genai.reject_all_thinking = True
    fake_genai.message_400 = "Request contains an invalid argument."
    with caplog.at_level(logging.INFO, logger="src.extract.extract"):
        assert ex.extract_bill(BILL) == GOOD
    assert [c.thinking_config is None for c in all_configs(fake_genai)] == [False, True]
    assert clock.rate_waits == [12.0]          # the retry took a limiter slot
    assert clock.sleeps == []                  # and no backoff
    assert "gemini-3.5-flash-lite" in ex._NO_THINKING_CONFIG
    assert any("extraction_thinking_config_dropped" in r.getMessage() for r in caplog.records)
    assert fallback_messages(caplog) == []

    ex.extract_bill(BILL + "\n")                # another bill: remembered, one call, no setting
    assert [c.thinking_config is None for c in all_configs(fake_genai)] == [False, True, True]
    fake_genai.reject_all_thinking = False                         # a model that accepts the setting
    ex._call_llm("prompt", "gemini", "gemini-2.5-flash", "key")   # other models unaffected
    assert all_configs(fake_genai)[-1].thinking_config.thinking_budget == 0


def test_bare_400_without_thinking_too_retries_only_once_then_falls_back(llm, fake_genai, monkeypatch, sleeps, clock):
    """A 400 that isn't about thinking: exactly one retry without it, then the regex fallback.

    `llm` sets provider/key/cache; the real _call_llm runs against the fake Gemini client.
    """
    fake_genai.always_400 = True
    fake_genai.message_400 = "Request contains an invalid argument."
    assert ex.extract_bill(BILL) == extract_bill_regex(BILL)
    configs = [c for client in fake_genai.instances for c in client.configs]
    assert [c.thinking_config is None for c in configs] == [False, True]      # 2 calls, no more
    assert sleeps == []
    assert clock.rate_waits == [12.0]                                         # both calls took a slot


def test_model_comes_from_env_not_hard_coded(llm, monkeypatch):
    monkeypatch.setenv("LLM_MODEL", "gemini-2.5-flash-lite")
    fake = llm(json.dumps(GOOD))
    ex.extract_bill(BILL)
    assert fake.calls[0]["model"] == "gemini-2.5-flash-lite"


# =========================================================================== rate limiter + provider-asked waits

def quota_error(retry_delay=None, message_delay=None):
    """A Gemini 429 like the real one: RetryInfo in details and/or 'Please retry in Ns' in the message."""
    message = "You exceeded your current quota." + (f"\nPlease retry in {message_delay}s." if message_delay else "")
    details = [{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": f"{retry_delay}s"}] if retry_delay else []
    return genai_errors.ClientError(429, {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED",
                                                    "message": message, "details": details}})


# --------------------------------------------------------------------------- suggested delay parsing

@pytest.mark.parametrize("exc, expected", [
    (quota_error(retry_delay=52), 52.0),
    (quota_error(retry_delay="1.5"), 1.5),
    (quota_error(message_delay=57.65), 57.65),          # no RetryInfo: read the message
    (quota_error(), None),
    (server_error(503), None),
])
def test_suggested_delay(exc, expected):
    assert ex._suggested_delay(exc) == expected


def test_suggested_delay_from_retry_after_header():
    import urllib.error
    exc = urllib.error.HTTPError("https://x", 429, "Too Many Requests", {"Retry-After": "7"}, None)
    assert ex._suggested_delay(exc) == 7.0


# --------------------------------------------------------------------------- 429 with a suggested delay

def test_429_with_short_suggested_delay_waits_once_then_succeeds(llm, sleeps, caplog):
    fake = llm(quota_error(retry_delay=30), json.dumps(GOOD))
    with caplog.at_level(logging.WARNING, logger="src.extract.extract"):
        assert ex.extract_bill(BILL) == GOOD
    assert len(fake.calls) == 2 and sleeps == [30.0]
    assert any("wait=30.0s (provider asked)" in r.getMessage() for r in caplog.records)


def test_429_suggested_delay_exactly_60s_is_waited(llm, sleeps):
    llm(quota_error(retry_delay=60), json.dumps(GOOD))
    assert ex.extract_bill(BILL) == GOOD and sleeps == [60.0]


def test_429_with_long_suggested_delay_falls_back_without_waiting(llm, tmp_path, sleeps, caplog):
    fake = llm(quota_error(retry_delay=61), json.dumps(GOOD))
    with caplog.at_level(logging.WARNING, logger="src.extract.extract"):
        assert ex.extract_bill(BILL) == extract_bill_regex(BILL)
    assert len(fake.calls) == 1 and sleeps == []
    msgs = fallback_messages(caplog)
    assert len(msgs) == 1 and "(429)" in msgs[0]
    assert not cache_file(tmp_path / "cache", BILL).exists()


def test_429_suggested_delay_is_waited_only_once(llm, sleeps):
    fake = llm(quota_error(retry_delay=10), quota_error(retry_delay=10), json.dumps(GOOD))
    assert ex.extract_bill(BILL) == extract_bill_regex(BILL)
    assert len(fake.calls) == 2 and sleeps == [10.0]


def test_429_pauses_every_thread(llm, clock):
    """After a 429 asking for 30 s, the shared limiter starts no call (from any thread) for 30 s."""
    limiter = ex._get_limiter(5)
    t0 = clock.now()
    limiter.defer(30)
    limiter.acquire()
    assert clock.now() - t0 >= 30


# --------------------------------------------------------------------------- the limiter itself

def test_limiter_spaces_calls_60_over_rpm(clock):
    limiter = ex.RateLimiter(5)                       # 12 s apart
    starts = []
    for _ in range(4):
        limiter.acquire()
        starts.append(clock.now())
    assert [b - a for a, b in zip(starts, starts[1:])] == [12.0, 12.0, 12.0]
    assert clock.rate_waits == [12.0, 12.0, 12.0]     # the first call didn't wait


def test_limiter_does_not_wait_when_calls_are_already_slow(clock):
    limiter = ex.RateLimiter(60)                      # 1 s apart
    limiter.acquire()
    clock.advance(5)                                  # the call itself took 5 s
    assert limiter.acquire() == 0 and clock.rate_waits == []


def test_every_call_including_retries_takes_a_slot(llm, monkeypatch, clock):
    monkeypatch.setenv("LLM_RPM", "6")                # 10 s apart
    llm(server_error(503), json.dumps(GOOD))
    ex.extract_bill(BILL)
    # call 1 at t0; backoff 2 s; call 2 had to wait the remaining 8 s of its 10 s slot
    assert clock.sleeps == [2] and clock.rate_waits == [8.0]


def test_limiter_is_shared_by_all_threads_real_time(llm, monkeypatch):
    """Real clock, real threads: with LLM_RPM=600 no two calls start less than 0.1 s apart."""
    monkeypatch.setattr(ex, "_clock", time.monotonic)
    monkeypatch.setattr(ex, "_rate_sleep", time.sleep)
    monkeypatch.setenv("LLM_RPM", "600")
    monkeypatch.setenv("LLM_CONCURRENCY", "4")
    starts, lock = [], threading.Lock()

    def fast(prompt, provider, model, api_key):
        with lock:
            starts.append(time.monotonic())
        return json.dumps({**GOOD, "vendor": prompt.split("<<<\n", 1)[1].split("\n", 1)[0]})

    monkeypatch.setattr(ex, "_call_llm", fast)
    vendors = [f"Vendor {i}" for i in range(6)]
    out = ex.extract_claim(bill_claim("CLM-0001", vendors))
    assert [b["extracted"]["vendor"] for b in out["bills"]] == vendors
    starts.sort()
    assert min(b - a for a, b in zip(starts, starts[1:])) >= 0.095


def test_limiter_follows_llm_rpm_changes(monkeypatch):
    assert ex._get_limiter(5).interval == 12.0
    assert ex._get_limiter(30).interval == 2.0
    assert ex._get_limiter(30) is ex._get_limiter(30)
