"""LLM bill extractor (Level 1): bill text -> the "extracted" block of contracts/claim.schema.json.

- LLM_PROVIDER=none: the regex extractor directly.
- Otherwise: cache -> LLM (JSON only) -> normalise -> validate against the schema.
- Every provider call (retries included) first takes a slot from one rate limiter shared by all
  threads: at most LLM_RPM calls per minute, spaced 60/LLM_RPM seconds apart.
- Failures (each logged; the final fallback is a WARNING "extraction_fallback" with the reason):
    * HTTP 429 with a suggested retry delay <= 60 s: wait that long once (all threads pause), retry;
      a longer suggestion, or a second such 429, falls back
    * HTTP 429 without a suggestion, or 503: up to 2 retries, waiting 2 s then 5 s
    * invalid JSON or schema-invalid output:   1 retry
    * timeout (TIMEOUT_SECONDS) or any other error: no retry
  then the regex extractor.
- Only validated LLM results are cached (data/cache/<sha256(raw_text)>.json); a regex fallback is
  never cached, so a later run tries the LLM again.
- Gemini runs with thinking switched off (extraction needs no reasoning) and an HTTP timeout.
- extract_claim / extract_claims run bills in parallel (LLM_CONCURRENCY threads, default 4).
- Never raises.
"""

from __future__ import annotations

import copy
import hashlib
import json
import logging
import os
import re
import threading
import time
import urllib.error
import urllib.request
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from jsonschema import Draft202012Validator

from src.config import DEFAULT_LLM_CONCURRENCY, DEFAULT_LLM_RPM, get_settings
from src.extract.regex_extract import (
    _ALCOHOL_RE,
    _CURRENCY_AMOUNT_RE,
    _NUMBER_RE,
    _bill_time,
    _find_dates,
    _to_float,
    extract_bill_regex,
)

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parents[2]
CACHE_DIR = ROOT / "data" / "cache"
_CLAIM_SCHEMA = json.loads((ROOT / "contracts" / "claim.schema.json").read_text(encoding="utf-8"))
EXTRACTED_SCHEMA = _CLAIM_SCHEMA["properties"]["bills"]["items"]["properties"]["extracted"]
EXTRACTED_FIELDS = list(EXTRACTED_SCHEMA["properties"])
# format_checker: without it jsonschema ignores "format": "date" and accepts any string.
_VALIDATOR = Draft202012Validator(EXTRACTED_SCHEMA, format_checker=Draft202012Validator.FORMAT_CHECKER)

# Bump when the prompt changes, so old cache entries are not reused.
PROMPT_VERSION = "v2"  # v2: currency field (R15, policy v1.1)
# Used only when LLM_MODEL is blank; LLM_MODEL from .env / the environment always wins.
DEFAULT_MODELS = {
    "gemini": "gemini-2.5-flash",
    "groq": "llama-3.3-70b-versatile",
    "ollama": "llama3.1",
}
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
OLLAMA_URL = "http://localhost:11434/api/chat"

TIMEOUT_SECONDS = 30                 # every provider call, Gemini included
RETRYABLE_STATUS = frozenset({429, 503})
BACKOFF_SECONDS = (2, 5)             # waits before retry 1 and retry 2 on 429/503
INVALID_OUTPUT_RETRIES = 1           # invalid JSON / schema: one more try
MAX_SUGGESTED_WAIT_SECONDS = 60      # a 429 asking for a longer wait falls back instead
_sleep = time.sleep                  # backoff / suggested waits; tests replace this
_rate_sleep = time.sleep             # rate-limiter waits; tests replace this
_clock = time.monotonic              # tests replace this

PROMPT_TEMPLATE = """You extract fields from one expense bill. Return JSON ONLY: one object with exactly these keys and nothing else.

{{
  "vendor": string or null,          // merchant name as printed
  "bill_number": string or null,     // bill / invoice / receipt / trip / PNR number
  "bill_date": string or null,       // YYYY-MM-DD; dates like 03/11/2026 are day-first; hotels: the check-out date
  "bill_time": string or null,       // HH:MM, 24-hour (for cabs: the ride start time)
  "amount": number or null,          // final payable total in the bill's own currency, digits only, no sign; never convert
  "amount_ambiguous": true or false, // true if more than one possible total appears and you cannot tell which is payable
  "category": "meal" | "cab" | "hotel" | "train" | null,
  "gst_number": string or null,      // 15-character GSTIN exactly as printed
  "nights": integer or null,         // hotel bills only
  "train_class": "SL" | "3A" | "2A" | "1A" | "CC" | "EC" | null,  // train bills only
  "cab_route_tag": "airport" | "railway_station" | "other" | null, // cab bills only: trip to/from an airport, a railway station, or neither
  "has_alcohol": true | false | null, // true if any alcoholic drink is on the bill
  "currency": string or null         // 3-letter ISO code of the amount: ₹ / Rs / INR -> "INR", $ / USD -> "USD", € / EUR -> "EUR"; null if not shown or unclear
}}

Rules:
- Use null when a field is not present on the bill. Do not guess and do not compute missing values.
- If more than one possible total appears (e.g. a subtotal and a total that disagree, or a corrected figure) and you cannot tell which is payable, set amount_ambiguous to true and amount to null.
- Do not decide whether the expense is allowed. Only extract.

Bill:
<<<
{bill}
>>>"""


# --------------------------------------------------------------------------- normalisation

def _norm_str(v):
    if v is None:
        return None
    s = str(v).strip()
    return s or None


def _norm_date(v):
    s = _norm_str(v)
    if s is None:
        return None
    dates = _find_dates(s)
    return dates[0][1].isoformat() if dates else s  # unparseable -> left as is, schema rejects it


def _norm_time(v):
    s = _norm_str(v)
    if s is None:
        return None
    return _bill_time(s) or s


def _norm_amount(v):
    if v is None or isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip()
    if not s:
        return None
    m = _CURRENCY_AMOUNT_RE.search(s) or _NUMBER_RE.search(s)
    return _to_float(m.group(1), m.group(2)) if m else s


def _norm_lower(v):
    s = _norm_str(v)
    return s.lower().replace(" ", "_") if s else None


def _norm_upper(v):
    s = _norm_str(v)
    return s.upper().replace(" ", "") if s else None


def _norm_train_class(v):
    s = _norm_upper(v)
    return {"1AC": "1A", "2AC": "2A", "3AC": "3A"}.get(s, s) if s else None


def _norm_int(v):
    if v is None or isinstance(v, bool):
        return v
    if isinstance(v, float) and v.is_integer():
        return int(v)
    if isinstance(v, str) and v.strip().isdigit():
        return int(v.strip())
    return v


_CURRENCY_ALIASES = {
    "₹": "INR", "RS": "INR", "RS.": "INR", "RUPEE": "INR", "RUPEES": "INR",
    "$": "USD", "US$": "USD", "DOLLAR": "USD", "DOLLARS": "USD",
    "€": "EUR", "EURO": "EUR", "EUROS": "EUR",
}


def _norm_currency(v):
    """₹/Rs/INR -> INR, $/USD -> USD, €/EUR -> EUR; any other 3-letter code kept; anything else -> None (unclear)."""
    s = _norm_str(v)
    if s is None:
        return None
    key = s.upper().replace(" ", "")
    if key in _CURRENCY_ALIASES:
        return _CURRENCY_ALIASES[key]
    return key if re.fullmatch(r"[A-Z]{3}", key) else None


def _norm_bool(v):
    if isinstance(v, str) and v.strip().lower() in ("true", "false"):
        return v.strip().lower() == "true"
    return v


def normalise(data: dict, raw_text: str = "") -> dict:
    """Same output conventions as the regex extractor. Missing keys -> None; extra keys dropped."""
    out = {
        "vendor": _norm_str(data.get("vendor")),
        "bill_number": _norm_str(data.get("bill_number")),
        "bill_date": _norm_date(data.get("bill_date")),
        "bill_time": _norm_time(data.get("bill_time")),
        "amount": _norm_amount(data.get("amount")),
        "amount_ambiguous": _norm_bool(data.get("amount_ambiguous", False)),
        "category": _norm_lower(data.get("category")),
        "gst_number": _norm_upper(data.get("gst_number")),
        "nights": _norm_int(data.get("nights")),
        "train_class": _norm_train_class(data.get("train_class")),
        "cab_route_tag": _norm_lower(data.get("cab_route_tag")),
        "has_alcohol": _norm_bool(data.get("has_alcohol")),
        "currency": _norm_currency(data.get("currency")),
    }
    if out["amount_ambiguous"] is None:
        out["amount_ambiguous"] = False
    if out["amount_ambiguous"] is True:
        out["amount"] = None  # same convention as the regex extractor: no guessed total
    # A meal bill whose text has no alcohol words: false, as the regex extractor says. Only a null is
    # replaced; an LLM "true" stays (it may know a brand name the keyword list lacks).
    if out["category"] == "meal" and out["has_alcohol"] is None and not _ALCOHOL_RE.search(raw_text or ""):
        out["has_alcohol"] = False
    return {k: out[k] for k in EXTRACTED_FIELDS}


def _parse(text: str) -> dict:
    """LLM text -> dict. Tolerates ```json fences; raises ValueError otherwise."""
    s = (text or "").strip()
    fence = re.match(r"^```(?:json)?\s*(.*?)\s*```$", s, re.DOTALL | re.IGNORECASE)
    if fence:
        s = fence.group(1)
    data = json.loads(s)
    if not isinstance(data, dict):
        raise ValueError("LLM response is not a JSON object")
    return data


def _validate(data: dict) -> None:
    errors = sorted(_VALIDATOR.iter_errors(data), key=lambda e: list(e.path))
    if errors:
        raise ValueError("; ".join(f"{'/'.join(map(str, e.path)) or '<root>'}: {e.message}" for e in errors[:5]))


# --------------------------------------------------------------------------- error classification

def _status_code(exc: BaseException) -> int | None:
    """HTTP status of a provider error: google.genai APIError.code, urllib HTTPError.code, or None."""
    for attr in ("code", "status_code"):
        value = getattr(exc, attr, None)
        if isinstance(value, int):
            return value
    return None


def _is_timeout(exc: BaseException) -> bool:
    if isinstance(exc, TimeoutError):  # includes socket.timeout
        return True
    if isinstance(exc, urllib.error.URLError) and isinstance(exc.reason, TimeoutError):
        return True
    return "timeout" in type(exc).__name__.lower()  # e.g. httpx.ReadTimeout from the Gemini SDK


class InvalidOutput(ValueError):
    """The provider answered, but not with a valid extracted block."""


class ThinkingConfigRejected(Exception):
    """A model answered 400 to a request with a thinking setting. The model is now remembered in
    _NO_THINKING_CONFIG, so the retry loop's next attempt (which takes its own rate-limiter slot)
    goes without the setting. Raised at most once per model."""


def _suggested_delay(exc: BaseException) -> float | None:
    """Seconds the provider asks us to wait before retrying (429), or None if it doesn't say.

    Gemini: RetryInfo.retryDelay ("52s") in the error details, else "Please retry in 52.27s" in the
    message. Groq (urllib HTTPError): the Retry-After header.
    """
    details = getattr(exc, "details", None)
    if isinstance(details, dict):
        for item in (details.get("error") or {}).get("details") or []:
            if isinstance(item, dict) and "RetryInfo" in str(item.get("@type", "")):
                m = re.fullmatch(r"\s*([\d.]+)s\s*", str(item.get("retryDelay", "")))
                if m:
                    return float(m.group(1))
    m = re.search(r"retry in ([\d.]+)\s*s", str(getattr(exc, "message", None) or exc), re.IGNORECASE)
    if m:
        return float(m.group(1))
    headers = getattr(exc, "headers", None)
    retry_after = headers.get("Retry-After") if headers is not None else None
    try:
        return float(retry_after) if retry_after is not None else None
    except (TypeError, ValueError):
        return None


# --------------------------------------------------------------------------- rate limiter

class RateLimiter:
    """At most `rpm` call starts per minute across all threads, spaced 60/rpm seconds apart.

    Spacing (rather than bursts within a window) keeps us under per-minute quotas even when
    the provider counts minutes differently from us.
    """

    def __init__(self, rpm: int) -> None:
        self.rpm = rpm
        self.interval = 60.0 / rpm
        self._next = float("-inf")  # first call goes straight away
        self._lock = threading.Lock()

    def acquire(self) -> float:
        """Block until this caller's slot; return the seconds waited."""
        with self._lock:
            now = _clock()
            start = max(now, self._next)
            self._next = start + self.interval
        wait = start - now
        if wait > 0:
            _rate_sleep(wait)  # outside the lock: other threads can book their slots meanwhile
        return wait

    def defer(self, seconds: float) -> None:
        """No call (from any thread) starts within the next `seconds`: the provider asked us to wait."""
        with self._lock:
            self._next = max(self._next, _clock() + seconds)


_limiter: RateLimiter | None = None
_limiter_lock = threading.Lock()


def _get_limiter(rpm: int) -> RateLimiter:
    """The process-wide limiter; rebuilt only if LLM_RPM changes."""
    global _limiter
    with _limiter_lock:
        if _limiter is None or _limiter.rpm != rpm:
            _limiter = RateLimiter(rpm)
        return _limiter


# --------------------------------------------------------------------------- LLM call

def _post_json(url: str, body: dict, headers: dict) -> dict:
    req = urllib.request.Request(
        url, data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers}, method="POST",
    )
    with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:  # noqa: S310 (fixed https/localhost URLs)
        return json.loads(resp.read().decode("utf-8"))


def _thinking_budget(model: str) -> int:
    """Lowest thinking budget the model accepts: 0 (off) for Flash / Flash-Lite; Pro can't go below 128."""
    return 128 if "pro" in model.lower() else 0


_NO_THINKING_CONFIG: set[str] = set()  # models that rejected a thinking config; called without one


def _gemini_text(prompt: str, model: str, api_key: str) -> str:
    from google import genai  # imported lazily: only needed for this provider
    from google.genai import types

    client = genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(timeout=TIMEOUT_SECONDS * 1000),  # milliseconds
    )

    def generate(with_thinking: bool) -> str:
        config = types.GenerateContentConfig(
            temperature=0,
            response_mime_type="application/json",
            thinking_config=types.ThinkingConfig(thinking_budget=_thinking_budget(model)) if with_thinking else None,
        )
        resp = client.models.generate_content(model=model, contents=prompt, config=config)
        parts = (resp.candidates[0].content.parts or []) if resp.candidates and resp.candidates[0].content else []
        # Join only the text parts: avoids the SDK's "non-text parts" warning on thought signatures.
        return "".join(p.text for p in parts if getattr(p, "text", None) and not getattr(p, "thought", False))

    if model in _NO_THINKING_CONFIG:
        return generate(with_thinking=False)
    try:
        return generate(with_thinking=True)
    except Exception as exc:
        # Any 400 to a request that carried a thinking setting: remember to send none for this model and let
        # the retry loop try again, so the retry takes a rate-limiter slot like every other call. Gemini 3.x
        # answers a bare "400 Request contains an invalid argument" to thinking_budget=0. If the retry
        # without the setting fails too, that error is handled like any other (a 400: fall back).
        if _status_code(exc) == 400:
            _NO_THINKING_CONFIG.add(model)
            logger.info("extraction_thinking_config_dropped model=%s error=%s", model, type(exc).__name__)
            raise ThinkingConfigRejected(model) from exc
        raise


def _call_llm(prompt: str, provider: str, model: str, api_key: str) -> str:
    """Send the prompt, return the raw text response. Raises on any provider error."""
    if provider == "gemini":
        return _gemini_text(prompt, model, api_key)
    if provider == "groq":
        data = _post_json(
            GROQ_URL,
            {
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "temperature": 0,
                "response_format": {"type": "json_object"},
            },
            {"Authorization": f"Bearer {api_key}"},
        )
        return data["choices"][0]["message"]["content"]
    if provider == "ollama":
        data = _post_json(
            OLLAMA_URL,
            {
                "model": model,
                "messages": [{"role": "user", "content": prompt}],
                "format": "json",
                "stream": False,
                "options": {"temperature": 0},
            },
            {},
        )
        return data["message"]["content"]
    raise ValueError(f"unsupported provider {provider!r}")


# --------------------------------------------------------------------------- cache

def _cache_path(raw_text: str) -> Path:
    return CACHE_DIR / f"{hashlib.sha256(raw_text.encode('utf-8')).hexdigest()}.json"


def _read_cache(raw_text: str, provider: str, model: str) -> dict | None:
    path = _cache_path(raw_text)
    try:
        entry = json.loads(path.read_text(encoding="utf-8"))
        if (entry.get("provider"), entry.get("model"), entry.get("prompt_version")) != (provider, model, PROMPT_VERSION):
            return None  # made by another model or prompt: don't reuse
        extracted = entry["extracted"]
        _validate(extracted)
        return extracted
    except FileNotFoundError:
        return None
    except Exception as exc:  # corrupt or outdated entry: ignore it
        logger.warning("extraction_cache_unreadable path=%s error=%s", path, exc)
        return None


def _write_cache(raw_text: str, provider: str, model: str, extracted: dict) -> None:
    """Called only for validated LLM results, never for a regex fallback."""
    path = _cache_path(raw_text)
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        entry = {"provider": provider, "model": model, "prompt_version": PROMPT_VERSION, "extracted": extracted}
        tmp = path.with_name(f"{path.stem}.{os.getpid()}.{uuid.uuid4().hex}.tmp")  # unique per thread
        tmp.write_text(json.dumps(entry, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)  # atomic: a crash never leaves a half-written cache file
    except Exception as exc:
        logger.warning("extraction_cache_write_failed path=%s error=%s", path, exc)


# --------------------------------------------------------------------------- logging helpers

_announced: set[tuple[str, str]] = set()
_announce_lock = threading.Lock()


def _announce(provider: str, model: str) -> None:
    """Log at INFO which provider and model extraction uses (once per process per pair)."""
    with _announce_lock:
        if (provider, model) in _announced:
            return
        _announced.add((provider, model))
    logger.info("extraction_provider provider=%s model=%s", provider, model)


def _redact(value: object, secret: str) -> str:
    """str(value) with the API key masked, so provider errors can be logged safely."""
    text = str(value)
    return text.replace(secret, "***") if secret else text


def _describe(exc: BaseException, secret: str) -> str:
    status = _status_code(exc)
    return f"{type(exc).__name__}{f'({status})' if status else ''}: {_redact(exc, secret)}"


# --------------------------------------------------------------------------- extraction

def _llm_extract(raw_text: str, provider: str, model: str, secret: str, sha: str, limiter: RateLimiter) -> dict:
    """Call the LLM with the rate limit and retry policy; return a validated block or raise the last error."""
    prompt = PROMPT_TEMPLATE.format(bill=raw_text)
    backoffs = list(BACKOFF_SECONDS)
    invalid_retries = INVALID_OUTPUT_RETRIES
    waited_as_asked = False
    attempt = 0
    while True:
        attempt += 1
        limiter.acquire()
        try:
            text = _call_llm(prompt, provider, model, secret)
        except ThinkingConfigRejected:
            continue  # once per model: the next attempt goes without the setting, after its own slot
        except Exception as exc:
            status = _status_code(exc)
            suggested = _suggested_delay(exc) if status == 429 else None
            if suggested is not None:
                if waited_as_asked or suggested > MAX_SUGGESTED_WAIT_SECONDS:
                    raise  # already waited once, or asked to wait too long: fall back
                waited_as_asked = True
                limiter.defer(suggested)  # every thread pauses: the quota is shared
                logger.warning("extraction_retry sha=%s provider=%s attempt=%d wait=%.1fs (provider asked) error=%s",
                               sha, provider, attempt, suggested, _describe(exc, secret))
                _sleep(suggested)
                continue
            if status in RETRYABLE_STATUS and backoffs:
                wait = backoffs.pop(0)
                logger.warning("extraction_retry sha=%s provider=%s attempt=%d wait=%ss error=%s",
                               sha, provider, attempt, wait, _describe(exc, secret))
                _sleep(wait)
                continue
            raise  # timeout, auth, bad request, connection, or retries used up
        try:
            extracted = normalise(_parse(text), raw_text)
            _validate(extracted)
            return extracted
        except Exception as exc:
            if invalid_retries > 0:
                invalid_retries -= 1
                logger.warning("extraction_invalid sha=%s provider=%s attempt=%d error=%s",
                               sha, provider, attempt, _describe(exc, secret))
                continue
            raise InvalidOutput(f"invalid output after {attempt} attempts: {exc}") from exc


def extract_bill(raw_text: str) -> dict:
    """Bill text -> the claim.schema.json 'extracted' block. Never raises."""
    if not isinstance(raw_text, str) or not raw_text.strip():
        return extract_bill_regex(raw_text)
    sha = hashlib.sha256(raw_text.encode("utf-8")).hexdigest()[:12]
    provider, secret = "unknown", ""
    try:
        settings = get_settings()
        provider, secret = settings.llm_provider, settings.llm_api_key
        if provider == "none":
            _announce("none", "regex")
            return extract_bill_regex(raw_text)
        model = settings.llm_model or DEFAULT_MODELS[provider]
        _announce(provider, model)
        if provider in ("gemini", "groq") and not secret:
            raise ValueError(f"LLM_API_KEY is empty for provider {provider}")

        cached = _read_cache(raw_text, provider, model)
        if cached is not None:
            logger.debug("extraction_cache_hit sha=%s", sha)
            return cached

        extracted = _llm_extract(raw_text, provider, model, secret, sha, _get_limiter(settings.llm_rpm))
        _write_cache(raw_text, provider, model, extracted)
        return extracted
    except Exception as exc:  # timeout, 429/503 after retries, invalid output, unknown provider, empty key, ...
        reason = "timeout" if _is_timeout(exc) else _describe(exc, secret)
        logger.warning("extraction_fallback sha=%s provider=%s reason=%s", sha, provider, reason)
    return extract_bill_regex(raw_text)  # never cached


# --------------------------------------------------------------------------- claims (parallel)

def _concurrency() -> int:
    try:
        return get_settings().llm_concurrency
    except Exception as exc:
        logger.warning("extraction_concurrency_default value=%d reason=%s", DEFAULT_LLM_CONCURRENCY, exc)
        return DEFAULT_LLM_CONCURRENCY


def _safe_extract(raw_text) -> dict:
    try:
        return extract_bill(raw_text)
    except Exception as exc:  # extract_bill never raises; belt and braces for the thread pool
        logger.warning("extraction_fallback reason=unexpected %s", type(exc).__name__)
        return extract_bill_regex(raw_text)


def extract_claims(claims: list[dict]) -> list[dict]:
    """Copies of the claims with every bill's 'extracted' block filled, bills extracted in parallel.

    Uses LLM_CONCURRENCY worker threads. Order of claims and bills is preserved. Every provider call
    has a timeout and extract_bill never raises, so one failing bill can't block the others.
    """
    out = []
    for claim in claims:
        try:
            out.append(copy.deepcopy(claim))
        except Exception:
            logger.warning("extract_claim_bad_input type=%s", type(claim).__name__)
            out.append(claim)
    bills = [b for c in out if isinstance(c, dict) for b in (c.get("bills") or []) if isinstance(b, dict)]
    if not bills:
        return out
    texts = [b.get("raw_text") or "" for b in bills]
    workers = max(1, min(_concurrency(), len(bills)))
    if workers == 1:
        results = [_safe_extract(t) for t in texts]
    else:
        with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="extract") as pool:
            results = list(pool.map(_safe_extract, texts))  # map keeps input order
    for bill, extracted in zip(bills, results):
        bill["extracted"] = extracted
    return out


def extract_claim(claim: dict) -> dict:
    """Return a copy of the claim with every bill's 'extracted' block filled. Never raises."""
    return extract_claims([claim])[0]


__all__ = ["extract_bill", "extract_claim", "extract_claims", "normalise"]
