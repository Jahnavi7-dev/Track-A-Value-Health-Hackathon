"""Expense Claim Checker API (contracts/interfaces.md §3).

Run:  make run   (or: uvicorn src.api.main:app)      Docs: http://localhost:8000/docs

create_app() assembles the service:
  - RequestContextMiddleware   X-Request-ID on every response, one access-log line per request
  - register_error_handlers    one JSON error shape; no traceback ever reaches the client
  - routes.system              /health, /version
  - routes.claims              /claims, /claims/{id}/decide, /claims/{id}, /employees/{id}/claims
  - mount_ui                   the showcase page at /ui/ (and / redirects there)

Layers: routes (HTTP only) -> services (what the API does) -> injected collaborators from
deps.py (storage, extractor, decision engine, database ping).
"""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from src.api.errors import register_error_handlers
from src.api.logging_setup import setup_logging
from src.api.middleware import RequestContextMiddleware
from src.api.routes import claims, system
from src.config import get_settings

UI_DIR = Path(__file__).resolve().parent / "ui"
SAMPLES_DIR = Path(__file__).resolve().parents[2] / "contracts" / "samples"

DESCRIPTION = (
    "Reviews employee expense claims against the reimbursement policy. "
    "**The LLM extracts, the code decides:** bills are read into fields (LLM or regex fallback), "
    "then deterministic rules return APPROVE, REJECT or NEEDS_INFO with the rule relied on and a one-line reason.\n\n"
    "Typical flow: `POST /claims` → `POST /claims/{claim_id}/decide` → `GET /claims/{claim_id}`.\n\n"
    'Every response carries an `X-Request-ID` header; errors are JSON `{"error", "detail"}`. '
    "`/health` shows where claims are stored."
)


def create_app() -> FastAPI:
    try:
        setup_logging(get_settings().log_level)
    except ValueError:  # a bad setting must not stop the API from starting; it is reported where it is used
        setup_logging("INFO")

    app = FastAPI(title="Expense Claim Checker", version="0.2.0", description=DESCRIPTION)
    app.add_middleware(RequestContextMiddleware)
    register_error_handlers(app)
    app.include_router(system.router)
    app.include_router(claims.router)
    mount_ui(app)
    return app


def mount_ui(app: FastAPI) -> None:
    """The showcase page at /ui/ (static files, no build step), and / redirecting to it.

    The contract samples are served read-only at /ui/samples/ for the page's "load sample" and
    "run all samples". Neither appears in OpenAPI: they are not part of the API contract.
    """
    app.mount("/ui/samples", StaticFiles(directory=SAMPLES_DIR), name="ui-samples")  # before /ui: first match wins
    app.mount("/ui", StaticFiles(directory=UI_DIR, html=True), name="ui")

    @app.get("/", include_in_schema=False)
    def home() -> RedirectResponse:
        return RedirectResponse("/ui/")


app = create_app()
