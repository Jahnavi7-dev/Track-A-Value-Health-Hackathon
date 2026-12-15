"""Service endpoints: /health and /version."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from src.api import deps, services, storage
from src.api.schemas import HealthOut, VersionOut
from src.config import get_settings
from src.engine import decide as engine

router = APIRouter(tags=["service"])


@router.get(
    "/health",
    response_model=HealthOut,
    summary="Service and database status",
    description="Pings the database with `SELECT 1` when `DATABASE_URL` is set and reports the result in `db`. "
    "Returns **503** only when the API cannot serve requests: the claims are stored in the database "
    "(`storage` is `postgres`) and it doesn't answer. With `storage` = `memory` the database isn't used, so a "
    "database that is down is reported (`db` = `down`) but the API is healthy (200).",
    responses={503: {"model": HealthOut, "description": "Claims are stored in the database and it is down"}},
)
def health(ping: services.DbPing = Depends(deps.get_db_ping)):
    status, body = services.health(get_settings().database_url, storage.uses_database(), storage.backend(), ping)
    return body if status == 200 else JSONResponse(status_code=status, content=body)


@router.get(
    "/version",
    response_model=VersionOut,
    summary="Commit SHA and model version",
    description="`commit_sha` comes from the `GIT_SHA` environment variable (set by `make run` and the Docker "
    "build), else `git rev-parse --short HEAD`, else `unknown`. `model_version` is the rules version plus the "
    "extraction model.",
)
def version():
    return {
        "commit_sha": get_settings().git_sha or services.git_sha_from_repo(),
        "model_version": engine.MODEL_VERSION,
    }
