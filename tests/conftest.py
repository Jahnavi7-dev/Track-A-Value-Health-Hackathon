"""Shared pytest fixtures: the contract samples in contracts/samples/."""

import csv
import json
from pathlib import Path

import pytest

SAMPLES_DIR = Path(__file__).resolve().parent.parent / "contracts" / "samples"


def _load_mock_claims() -> dict[str, dict]:
    """mock_*.json (claim.schema.json format), keyed by claim_id."""
    claims = {}
    for path in sorted(SAMPLES_DIR.glob("mock_*.json")):
        claim = json.loads(path.read_text(encoding="utf-8"))
        claims[claim["claim_id"]] = claim
    return claims


MOCK_CLAIMS = _load_mock_claims()


@pytest.fixture(autouse=True)
def _no_real_llm(monkeypatch):
    """Every test starts with LLM_PROVIDER=none and no key, whatever the developer's .env says.

    src/config.py loads .env into os.environ at import; without this, a test that forgets to set
    the provider could call the real API with the real key. Tests that need a provider set it.
    """
    monkeypatch.setenv("LLM_PROVIDER", "none")
    monkeypatch.setenv("LLM_API_KEY", "")
    monkeypatch.setenv("LLM_MODEL", "")


@pytest.fixture(autouse=True)
def _memory_storage(request, monkeypatch):
    """API tests use in-memory storage, whatever DATABASE_URL points at; integration tests choose their own."""
    if request.node.get_closest_marker("integration") is None:
        from src.api import storage

        monkeypatch.setattr(storage, "BACKEND", storage.MEMORY)


@pytest.fixture
def mock_claims() -> list[dict]:
    """All mock claims in (submitted_on, claim_id) order, the processing order in interfaces.md §2."""
    return sorted(MOCK_CLAIMS.values(), key=lambda c: (c["submitted_on"], c["claim_id"]))


@pytest.fixture(params=sorted(MOCK_CLAIMS), ids=str)
def mock_claim(request) -> dict:
    """Each mock claim in turn (parametrised by claim_id)."""
    return MOCK_CLAIMS[request.param]


@pytest.fixture
def expected_decisions() -> dict[str, dict]:
    """expected_decisions.csv keyed by claim_id: {"decision", "rule_id", "why"}."""
    with (SAMPLES_DIR / "expected_decisions.csv").open(newline="", encoding="utf-8") as f:
        return {row["claim_id"]: row for row in csv.DictReader(f)}


@pytest.fixture
def submission_example() -> dict:
    """submission_example.json (claim_submission.schema.json format, for POST /claims)."""
    return json.loads((SAMPLES_DIR / "submission_example.json").read_text(encoding="utf-8"))
