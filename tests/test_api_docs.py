"""Docs drift: the endpoint tables in docs/api.md and contracts/interfaces.md list exactly the
API's real routes, and every operation is documented in OpenAPI.

The brief marks down docs that describe things the repo doesn't contain; this test makes a
stale endpoint table fail CI instead.
"""

import re
from pathlib import Path

import pytest
from fastapi.routing import APIRoute

from src.api import main

ROOT = Path(__file__).resolve().parent.parent
# A markdown table row such as: | GET | `/claims/{claim_id}` | ...
ROW = re.compile(r"^\|\s*(GET|POST|PUT|PATCH|DELETE)\s*\|\s*`([^`]+)`", re.MULTILINE)


def api_routes() -> set[tuple[str, str]]:
    return {
        (method, route.path)
        for route in main.app.routes
        if isinstance(route, APIRoute) and route.include_in_schema
        for method in route.methods
    }


def documented(path: Path) -> set[tuple[str, str]]:
    return {(m, p.split("?")[0]) for m, p in ROW.findall(path.read_text(encoding="utf-8"))}


@pytest.mark.parametrize("doc", ["docs/api.md", "contracts/interfaces.md"])
def test_endpoint_tables_match_the_app(doc):
    in_doc, in_app = documented(ROOT / doc), api_routes()
    assert in_app - in_doc == set(), f"routes missing from {doc}"
    assert in_doc - in_app == set(), f"{doc} lists routes the API doesn't have"


def test_every_operation_has_summary_and_description():
    for path, operations in main.app.openapi()["paths"].items():
        for method, op in operations.items():
            assert op.get("summary") and op.get("description"), f"{method.upper()} {path}"
