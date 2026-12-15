"""Where the API stores claims and decisions.

The API only talks to a BoundDB: Member 1's functions (contracts/interfaces.md §3) with the connection
filled in. Until src/db/queries.py is merged, that's the in-memory fake database (lost on restart).

Swapping to Postgres is ONE change in get_db():
    from src.db import queries
    return BoundDB(queries, queries.get_connection())
"""

from __future__ import annotations

import threading

from src.engine import fake_db
from src.engine.bound_db import BoundDB

BACKEND = "memory"  # "postgres" after the swap; shown by /health


def uses_database() -> bool:
    """True when claims live in Postgres, so the API cannot work without it (/health then returns 503)."""
    return BACKEND == "postgres"


_db: BoundDB | None = None
_lock = threading.Lock()


def get_db() -> BoundDB:
    """The storage the API uses (a FastAPI dependency)."""
    global _db
    with _lock:
        if _db is None:
            _db = BoundDB(fake_db, fake_db.get_connection())
        return _db


def reset() -> None:
    """Empty the in-memory store (tests)."""
    global _db
    with _lock:
        _db = None
