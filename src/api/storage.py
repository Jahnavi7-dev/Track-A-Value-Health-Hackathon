"""Where the API stores claims and decisions: PostgreSQL when it is there, else memory.

The API only talks to a BoundDB: Member 1's functions (contracts/interfaces.md §3) with the connection
filled in. The backend is chosen once, at first use:

- **postgres**: DATABASE_URL is set, the database answers, and the schema is loaded (`make setup`).
  Each request gets its own connection (autocommit; every write runs in `transaction(db)`), closed after.
- **memory**: anything else, for example a fresh clone without Docker. Claims live in the process
  (src/engine/fake_db.py) and are lost on restart. A warning in the log says why.

/health reports the backend; with postgres it returns 503 when the database goes away.
"""

from __future__ import annotations

import contextlib
import logging
import threading
from collections.abc import Iterator

from src.api.logging_setup import log_event
from src.config import get_settings
from src.engine import fake_db
from src.engine.bound_db import BoundDB

logger = logging.getLogger(__name__)

MEMORY, POSTGRES = "memory", "postgres"

BACKEND: str | None = None  # decided by backend() at first use; tests may set it
_memory_db: BoundDB | None = None
_lock = threading.Lock()


def _postgres_ready() -> tuple[bool, str]:
    """(usable, why not). Usable = DATABASE_URL set, connects, and the claims table exists."""
    if not get_settings().database_url:
        return False, "DATABASE_URL is not set"
    try:
        from src.db import queries  # psycopg is only needed when a database is configured

        with queries.get_connection(autocommit=True) as conn:
            queries.list_claim_ids(conn)  # fails if the schema isn't loaded
    except Exception as exc:  # noqa: BLE001 - any failure means "use memory", and the log says why
        return False, f"database not usable ({type(exc).__name__}); run `make setup`"
    return True, ""


def backend() -> str:
    """'postgres' or 'memory', decided once per process."""
    global BACKEND
    with _lock:
        if BACKEND is None:
            ready, why = _postgres_ready()
            BACKEND = POSTGRES if ready else MEMORY
            if ready:
                log_event(logger, "storage_selected", backend=BACKEND)
            else:
                log_event(logger, "storage_selected", logging.WARNING, backend=BACKEND, reason=why)
        return BACKEND


def uses_database() -> bool:
    """True when claims live in Postgres, so the API cannot work without it (/health then returns 503)."""
    return backend() == POSTGRES


def get_db() -> BoundDB:
    """The in-memory store (one per process). With postgres, use open_db() instead."""
    global _memory_db
    with _lock:
        if _memory_db is None:
            _memory_db = BoundDB(fake_db, fake_db.get_connection())
        return _memory_db


def open_db() -> Iterator[BoundDB]:
    """A FastAPI dependency: the storage for one request. A Postgres connection is closed afterwards."""
    if backend() != POSTGRES:
        yield get_db()
        return
    from src.db import queries

    conn = queries.get_connection(autocommit=True)
    try:
        yield BoundDB(queries, conn)
    finally:
        conn.close()


def transaction(db: BoundDB) -> contextlib.AbstractContextManager:
    """One database transaction around a write (commit on success, rollback on error); no-op in memory."""
    begin = getattr(getattr(db, "conn", None), "transaction", None)  # psycopg connections have it
    return begin() if callable(begin) else contextlib.nullcontext()


def reset() -> None:
    """Empty the in-memory store (tests)."""
    global _memory_db
    with _lock:
        _memory_db = None
