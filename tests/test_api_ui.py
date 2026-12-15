"""The showcase page at /ui/: served by the API, outside the API contract, and safe by construction."""

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src.api import main

UI = Path(__file__).resolve().parent.parent / "src" / "api" / "ui"


@pytest.fixture
def client():
    with TestClient(main.app) as c:
        yield c


def test_root_redirects_to_the_ui(client):
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"] == "/ui/"


@pytest.mark.parametrize(
    "path, content_type",
    [("/ui/", "text/html"), ("/ui/app.js", "javascript"), ("/ui/styles.css", "text/css")],
)
def test_ui_files_are_served(client, path, content_type):
    r = client.get(path)
    assert r.status_code == 200 and content_type in r.headers["content-type"]


def test_contract_samples_are_served_read_only(client):
    assert client.get("/ui/samples/mock_01_approve_meal.json").json()["claim_id"] == "CLM-9001"
    assert client.get("/ui/samples/expected_decisions.csv").text.startswith("claim_id,decision,rule_id")
    assert client.post("/ui/samples/mock_01_approve_meal.json").status_code == 405


def test_samples_listed_in_the_page_exist():
    names = re.findall(r'"(mock_\d+_[a-z_]+\.json)"', (UI / "app.js").read_text(encoding="utf-8"))
    assert len(names) == 6
    for name in names:
        assert (UI.parents[2] / "contracts" / "samples" / name).is_file(), name


def test_ui_is_not_part_of_the_api_contract():
    paths = main.app.openapi()["paths"]
    assert not any(p == "/" or p.startswith("/ui") for p in paths)


def test_page_only_calls_documented_endpoints():
    """Every API path the page fetches exists in OpenAPI (besides its own static files)."""
    js = (UI / "app.js").read_text(encoding="utf-8")
    called = {
        re.sub(r"\$\{[^}]+\}", "{x}", p)
        for p in re.findall(r'["`](/(?:claims|health|version|employees)[^"`]*)["`]', js)
    }
    documented = {re.sub(r"\{[^}]+\}", "{x}", p) for p in main.app.openapi()["paths"]}
    assert called and called <= documented, called - documented


def test_page_never_renders_server_data_as_html():
    """Bill text and reasons come from users: the page must not inject them as markup."""
    js = (UI / "app.js").read_text(encoding="utf-8")
    assert not re.search(r"\.(inner|outer)HTML\b|insertAdjacentHTML|document\.write", js)


def test_no_dom_ids_that_shadow_form_methods():
    """An element with id="reset" or id="submit" inside a form hides form.reset()/form.submit()."""
    html = (UI / "index.html").read_text(encoding="utf-8")
    assert not re.search(r'id="(reset|submit|action|method|elements|length|name)"', html)
