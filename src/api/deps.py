"""FastAPI dependencies: the collaborators the routes get injected.

Production wiring lives here and nowhere else. Tests swap any of them without touching
module internals:

    app.dependency_overrides[deps.get_decider] = lambda: fake_decide
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

from src.api import services, storage
from src.engine import decide as engine
from src.extract.extract import extract_claim


def get_db() -> Iterator[Any]:
    """Claim storage with Member 1's function signatures: Postgres when it's set up, else memory."""
    yield from storage.open_db()


def get_extractor() -> services.Extractor:
    return extract_claim


def get_decider() -> services.Decider:
    return engine.decide


def get_db_ping() -> services.DbPing:
    return services.ping_database
