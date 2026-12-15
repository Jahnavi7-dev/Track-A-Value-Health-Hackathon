"""Property-based fuzzing of the API from its own OpenAPI schema (Schemathesis).

Schemathesis reads /openapi.json, which carries contracts/claim_submission.schema.json for
POST /claims, and generates requests for every operation: valid ones, and ones that break
the schema (wrong types, missing fields, odd strings, huge numbers). For each response it
checks, among others:
  - not_a_server_error: no 5xx, whatever the input ("no crashes" from the brief)
  - status_code_conformance: the status code is one the operation documents
  - content_type_conformance / response_schema_conformance: the body matches what /docs promises
  - unsupported_method: a 405 lists the allowed methods in `Allow`

One check is left out: positive_data_acceptance ("a schema-valid request must succeed"). The
API deliberately rejects some schema-valid input with a documented 422, for rules JSON Schema
cannot express: an empty or corrupt `pdf_base64` (the file is unreadable) and an `end` date
before `start`. Those cases are pinned down in tests/test_api_contract.py instead.

Runs in-process (ASGI), with no network and no LLM. Seeded (derandomize) so CI is
reproducible; FUZZ_EXAMPLES raises the number of cases per operation for a deeper run:
    FUZZ_EXAMPLES=500 pytest tests/test_api_fuzz.py
"""

import os

import pytest
import schemathesis
from hypothesis import HealthCheck, settings
from schemathesis.checks import positive_data_acceptance

from src.api import main, storage

EXAMPLES = int(os.environ.get("FUZZ_EXAMPLES", "60"))  # test-only knob, not an app setting

schema = schemathesis.openapi.from_asgi("/openapi.json", main.app)


@pytest.fixture(autouse=True, scope="module")
def _fresh_storage():
    storage.reset()
    yield
    storage.reset()


@schema.parametrize()
@settings(
    max_examples=EXAMPLES,
    deadline=None,
    derandomize=True,
    suppress_health_check=[HealthCheck.too_slow, HealthCheck.filter_too_much],
)
def test_api_never_breaks_its_own_contract(case):
    case.call_and_validate(excluded_checks=[positive_data_acceptance])
