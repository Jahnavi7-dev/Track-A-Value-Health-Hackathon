"""BoundDB: the `db` object the rules receive.

Member 1's functions in src/db/queries.py (and the stand-ins in src/engine/fake_db.py) take
`conn` as their first argument (contracts/interfaces.md §3). Rules shouldn't handle
connections, so BoundDB fixes the connection:

    db = BoundDB(fake_db, fake_db.get_connection())      # before PR #1 is merged
    db = BoundDB(queries, queries.get_connection())      # after: the only line that changes

    db.meal_total_for_day(employee_id, day, claim_id)    # == queries.meal_total_for_day(conn, ...)
"""

from __future__ import annotations

import functools
from types import ModuleType


class BoundDB:
    def __init__(self, module: ModuleType, conn) -> None:
        self._module = module
        self.conn = conn

    def __getattr__(self, name: str):
        fn = getattr(self._module, name)  # AttributeError if the module lacks it
        if not callable(fn):
            return fn
        return functools.partial(fn, self.conn)

    def __repr__(self) -> str:
        return f"BoundDB({self._module.__name__})"
