"""LLM bill extractor (Level 1): bill text -> the "extracted" block of contracts/claim.schema.json.

- LLM_PROVIDER=none: the regex extractor directly.
- Otherwise: cache -> LLM (JSON only) -> normalise -> validate against the schema.
  Invalid or failed -> retry once -> regex fallback, logged as "extraction_fallback".
- Only validated LLM results are cached (data/cache/<sha256(raw_text)>.json), so a
  rate-limited run is retried next time instead of caching the regex fallback.
- Never raises.
"""

from __future__ import annotations

import copy
import hashlib
import json
import logging
import re
import urllib.request
from pathlib import Path

from jsonschema import Draft202012Validator

from src.config import get_settings
from src.extract.regex_extract import (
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
PROMPT_VERSION = "v1"
DEFAULT_MODELS = {
    "gemini": "gemini-2.5-flash",
    "groq": "llama-3.3-70b-versatile",
    "ollama": "llama3.1",
}
GROQ_URL = "https://api.groq.com/openai/v1/chat/completions"
OLLAMA_URL = "http://localhost:11434/api/chat"
TIMEOUT_SECONDS = 30
MAX_ATTEMPTS = 2  # first try + one retry

PROMPT_TEMPLATE = """You extract fields from one expense bill. Return JSON ONLY: one object with exactly these keys and nothing else.

{{
  "vendor": string or null,          // merchant name as printed
  "bill_number": string or null,     // bill / invoice / receipt / trip / PNR number
  "bill_date": string or null,       // YYYY-MM-DD; dates like 03/11/2026 are day-first; hotels: the check-out date
  "bill_time": string or null,       // HH:MM, 24-hour (for cabs: the ride start time)
  "amount": number or null,          // final payable total in INR, digits only, no currency sign
  "amount_ambiguous": true or false, // true if more than one possible total appears and you cannot tell which is payable
  "category": "meal" | "cab" | "hotel" | "train" | null,
  "gst_number": string or null,      // 15-character GSTIN exactly as printed
  "nights": integer or null,         // hotel bills only
  "train_class": "SL" | "3A" | "2A" | "1A" | "CC" | "EC" | null,  // train bills only
  "cab_route_tag": "airport" | "railway_station" | "other" | null, // cab bills only: trip to/from an airport, a railway station, or neither
  "has_alcohol": true | false | null // true if any alcoholic drink is on the bill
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


def _norm_bool(v):
    if isinstance(v, str) and v.strip().lower() in ("true", "false"):
        return v.strip().lower() == "true"
    return v


def normalise(data: dict) -> dict:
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
    }
    if out["amount_ambiguous"] is None:
        out["amount_ambiguous"] = False
    if out["amount_ambiguous"] is True:
        out["amount"] = None  # same convention as the regex extractor: no guessed total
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


# --------------------------------------------------------------------------- LLM call

def _post_json(url: str, body: dict, headers: dict) -> dict:
    req = urllib.request.Request(
        url, data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers}, method="POST",
    )
    with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as resp:  # noqa: S310 (fixed https/localhost URLs)
        return json.loads(resp.read().decode("utf-8"))


def _call_llm(prompt: str, provider: str, model: str, api_key: str) -> str:
    """Send the prompt, return the raw text response. Raises on any provider error."""
    if provider == "gemini":
        from google import genai  # imported lazily: only needed for this provider
        from google.genai import types

        client = genai.Client(api_key=api_key)
        resp = client.models.generate_content(
            model=model,
            contents=prompt,
            config=types.GenerateContentConfig(temperature=0, response_mime_type="application/json"),
        )
        return resp.text or ""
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
    path = _cache_path(raw_text)
    try:
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        entry = {"provider": provider, "model": model, "prompt_version": PROMPT_VERSION, "extracted": extracted}
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(entry, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)  # atomic: a crash never leaves a half-written cache file
    except Exception as exc:
        logger.warning("extraction_cache_write_failed path=%s error=%s", path, exc)


# --------------------------------------------------------------------------- logging helpers

_announced: set[tuple[str, str]] = set()


def _announce(provider: str, model: str) -> None:
    """Log at INFO which provider and model extraction uses (once per process per pair)."""
    if (provider, model) not in _announced:
        _announced.add((provider, model))
        logger.info("extraction_provider provider=%s model=%s", provider, model)


def _redact(value: object, secret: str) -> str:
    """str(value) with the API key masked, so provider errors can be logged safely."""
    text = str(value)
    return text.replace(secret, "***") if secret else text


# --------------------------------------------------------------------------- public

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

        prompt = PROMPT_TEMPLATE.format(bill=raw_text)
        last_error = None
        for attempt in range(1, MAX_ATTEMPTS + 1):
            try:
                extracted = normalise(_parse(_call_llm(prompt, provider, model, settings.llm_api_key)))
                _validate(extracted)
                _write_cache(raw_text, provider, model, extracted)
                return extracted
            except Exception as exc:
                last_error = exc
                logger.warning(
                    "extraction_invalid sha=%s provider=%s attempt=%d/%d error=%s: %s",
                    sha, provider, attempt, MAX_ATTEMPTS, type(exc).__name__, _redact(exc, secret),
                )
        reason = last_error
    except Exception as exc:  # e.g. unknown LLM_PROVIDER, empty key
        reason = exc
    logger.warning(
        "extraction_fallback sha=%s provider=%s reason=%s: %s",
        sha, provider, type(reason).__name__, _redact(reason, secret),
    )
    return extract_bill_regex(raw_text)


def extract_claim(claim: dict) -> dict:
    """Return a copy of the claim with every bill's 'extracted' block filled. Never raises."""
    try:
        out = copy.deepcopy(claim)
    except Exception:
        logger.warning("extract_claim_bad_input type=%s", type(claim).__name__)
        return claim
    if not isinstance(out, dict):
        return out
    for bill in out.get("bills") or []:
        if isinstance(bill, dict):
            bill["extracted"] = extract_bill(bill.get("raw_text") or "")
    return out


__all__ = ["extract_bill", "extract_claim", "normalise"]
