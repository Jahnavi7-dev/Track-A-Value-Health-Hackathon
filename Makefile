# Expense Claim Checker: the ONLY setup / run entry point (contracts/interfaces.md §1).
# Needs Python 3.10+ (e.g. `make setup PYTHON=python3.10`) and, for the database steps, Docker.
#
# Database and data steps run only when their files are in the repo (Member 1's
# docker-compose.yml, db/*.sql and scripts/, Member 2's scripts/). A missing one is reported as
# "skipped" and setup carries on, so a fresh clone always ends with a working API and tests.
# Committed claims, bills and labels are loaded, never regenerated.

SHELL      := /bin/bash
PYTHON     ?= python3
VENV       := .venv
BIN        := $(VENV)/bin
PY         := $(BIN)/python
HOST       ?= 127.0.0.1
PORT       ?= 8000
# The database service as named in docker-compose.yml (read from it; `postgres` if it can't be read).
DB_SERVICE ?= $(or $(shell sed -n 's/^  \([a-zA-Z0-9_-]*\):$$/\1/p' docker-compose.yml 2>/dev/null | head -1),postgres)
IMAGE      ?= expense-claim-checker
GIT_SHA    := $(shell git rev-parse --short HEAD 2>/dev/null || echo unknown)
# DATA_VERSION from .env (or .env.example on a fresh clone); an exported DATA_VERSION wins.
DATA_VERSION ?= $(or $(shell sed -n 's/^DATA_VERSION=//p' .env 2>/dev/null),$(shell sed -n 's/^DATA_VERSION=//p' .env.example),T)
# `docker compose` (plugin) if present, else the standalone `docker-compose`; empty if neither.
COMPOSE    := $(shell if docker compose version >/dev/null 2>&1; then echo 'docker compose'; \
                 elif command -v docker-compose >/dev/null 2>&1; then echo docker-compose; fi)
# Host port of the database container (docker-compose.yml publishes POSTGRES_PORT, default 5433).
DB_PORT    ?= $(or $(shell sed -n 's/^POSTGRES_PORT=//p' .env 2>/dev/null),$(shell sed -n 's/^POSTGRES_PORT=//p' .env.example 2>/dev/null),5433)

# Run `python script` if the file exists, else say who it is waiting for.
define run_if_present
	@if [ -f $(1) ]; then echo "→ $(1)"; $(PY) $(1) $(2); else echo "  skipped: $(1) is not in the repo yet ($(3))"; fi
endef

.DEFAULT_GOAL := help
.PHONY: help doctor setup venv env db db-wait db-reset schema data run test lint lint-all fmt fuzz eval decide predict \
        docker-build docker-run clean

help:  ## list the targets
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-13s %s\n", $$1, $$2}'

doctor:  ## check this machine before setup: Python 3.10+, Docker, git, free ports
	@ok=1; \
	if $(PYTHON) -c 'import sys; sys.exit(sys.version_info < (3, 10))' 2>/dev/null; then \
	  echo "  ok    $(PYTHON): $$($(PYTHON) --version 2>&1)"; \
	else echo "  FAIL  $(PYTHON) is missing or older than 3.10 (try: make setup PYTHON=python3.10)"; ok=0; fi; \
	if command -v git >/dev/null; then echo "  ok    git"; else echo "  FAIL  git not found"; ok=0; fi; \
	if [ ! -f docker-compose.yml ]; then echo "  info  no docker-compose.yml yet: the API uses in-memory storage"; \
	elif docker info >/dev/null 2>&1; then echo "  ok    Docker is running"; \
	else echo "  FAIL  Docker is not running (needed for the database)"; ok=0; fi; \
	if (exec 3<>/dev/tcp/127.0.0.1/$(PORT)) 2>/dev/null; then echo "  warn  port $(PORT) is in use: make run PORT=8001"; \
	else echo "  ok    port $(PORT) is free (API)"; fi; \
	if [ -z "$(COMPOSE)" ]; then echo "  FAIL  neither 'docker compose' nor 'docker-compose' found"; ok=0; \
	else echo "  ok    compose: $(COMPOSE) (service $(DB_SERVICE))"; fi; \
	if [ -n "$$($(COMPOSE) ps -q $(DB_SERVICE) 2>/dev/null)" ]; then echo "  ok    database container is running (port $(DB_PORT))"; \
	elif (exec 3<>/dev/tcp/127.0.0.1/$(DB_PORT)) 2>/dev/null; then \
	  echo "  warn  port $(DB_PORT) is in use by something else: set POSTGRES_PORT (and DATABASE_URL) in .env"; \
	else echo "  ok    port $(DB_PORT) is free (database)"; fi; \
	echo "  info  DATA_VERSION=$(DATA_VERSION)"; \
	[ $$ok = 1 ] || { echo "doctor: fix the FAIL lines first"; exit 1; }

setup: venv env db schema data  ## everything: venv, pinned packages, .env, database, schema, data
	@echo "Setup done: $$($(PY) --version), DATA_VERSION=$(DATA_VERSION). Next: make test, make run"

venv:  ## create .venv (if missing) and install the pinned requirements
	@if [ ! -x $(PY) ]; then \
	  $(PYTHON) -c 'import sys; sys.exit(sys.version_info < (3, 10))' || \
	    { echo "Python 3.10+ needed; $(PYTHON) is $$($(PYTHON) --version 2>&1). Try: make setup PYTHON=python3.10"; exit 1; }; \
	  $(PYTHON) -m venv $(VENV); \
	fi
	@$(PY) -m pip --version >/dev/null 2>&1 || $(PY) -m ensurepip --upgrade >/dev/null  # venvs made by uv have no pip
	@$(PY) -m pip install --quiet --upgrade pip
	@$(PY) -m pip install --quiet -r requirements.txt
	@echo "→ packages installed ($$($(PY) --version))"

env:  ## create .env from .env.example if missing (LLM_PROVIDER=none: no key needed)
	@[ -f .env ] || { cp .env.example .env && echo "→ created .env from .env.example (LLM_PROVIDER=none: regex only)"; }

db:  ## start PostgreSQL (docker compose) and wait until it is healthy
	@if [ ! -f docker-compose.yml ]; then echo "  skipped: docker-compose.yml is not in the repo yet (Member 1); API storage stays in memory"; \
	elif [ -z "$(COMPOSE)" ]; then echo "neither 'docker compose' nor 'docker-compose' found: install Docker"; exit 1; \
	else $(COMPOSE) up -d $(DB_SERVICE) && $(MAKE) --no-print-directory db-wait; fi

db-reset:  ## drop the database (all claims, decisions, history) and load it again from the repo
	@read -r -p "Drop the database volume and reload it from the repo? [y/N] " ok && [ "$$ok" = y ] || { echo "cancelled"; exit 1; }
	$(COMPOSE) down -v
	@$(MAKE) --no-print-directory db schema data

db-wait:
	@for i in $$(seq 60); do \
	  id=$$($(COMPOSE) ps -q $(DB_SERVICE) 2>/dev/null); \
	  [ -n "$$id" ] && [ "$$(docker inspect -f '{{.State.Health.Status}}' $$id 2>/dev/null)" = healthy ] && { echo "→ database is healthy"; exit 0; }; \
	  sleep 1; \
	done; echo "database did not become healthy in 60 s: $(COMPOSE) logs $(DB_SERVICE)"; exit 1

schema:  ## apply db/schema.sql, db/migrations/*.sql (in order), db/indexes.sql
	@if [ ! -f docker-compose.yml ] || [ ! -f db/schema.sql ]; then echo "  skipped: db/schema.sql is not in the repo yet (Member 1)"; \
	else for f in db/schema.sql $$(ls db/migrations/*.sql 2>/dev/null | sort) $$(ls db/indexes.sql 2>/dev/null); do \
	  echo "→ $$f"; \
	  $(COMPOSE) exec -T $(DB_SERVICE) sh -c 'psql -v ON_ERROR_STOP=1 -q -U "$$POSTGRES_USER" -d "$$POSTGRES_DB"' < $$f || exit 1; \
	done; fi

data:  ## load the data for DATA_VERSION: T = history (seeded), O = import provided; then extract + load
ifeq ($(DATA_VERSION),O)
	$(call run_if_present,scripts/import_provided.py,,Member 1)
else
	$(call run_if_present,scripts/generate_history.py,,Member 1)
endif
	$(call run_if_present,scripts/extract_all.py,,Member 2)
	$(call run_if_present,scripts/load.py,,Member 1)

run:  ## start the API (default http://127.0.0.1:8000, docs at /docs; HOST=, PORT= to change)
	GIT_SHA=$(GIT_SHA) $(BIN)/uvicorn src.api.main:app --host $(HOST) --port $(PORT)

test:  ## run every automated test (no database or LLM key needed)
	$(PY) -m pytest -q

API_CODE := src/api src/config.py tests/test_api_*.py

lint:  ## ruff on the API code: lint + format check (blocking in CI)
	$(BIN)/ruff check $(API_CODE)
	$(BIN)/ruff format --check $(API_CODE)

lint-all:  ## ruff lint on the whole repo (reported in CI, not blocking)
	$(BIN)/ruff check .

fmt:  ## ruff: fix lint where safe and format the API code
	$(BIN)/ruff check --fix $(API_CODE)
	$(BIN)/ruff format $(API_CODE)

fuzz:  ## deeper API fuzzing (Schemathesis, 500 cases per endpoint)
	FUZZ_EXAMPLES=500 $(PY) -m pytest -q tests/test_api_fuzz.py

eval:  ## evaluate on the dev split (falls back to the contract samples); never writes to the DB
	@$(PY) -m src.eval.evaluate --split dev; rc=$$?; \
	if [ $$rc = 2 ]; then echo "no dev data yet: evaluating the contract samples"; $(PY) -m src.eval.evaluate --split samples; \
	else exit $$rc; fi

decide:  ## decide every stored claim (stores decisions with actor='batch')
	$(call run_if_present,scripts/decide_all.py,,Member 2)

predict:  ## write predictions/test_predictions.csv (T: the sealed test split; run once, after all tuning)
	@if [ -f scripts/predict.py ]; then $(PY) scripts/predict.py; \
	elif [ "$(DATA_VERSION)" = T ]; then $(PY) -m src.eval.evaluate --split test --system main --confirm-final; \
	else echo "Version O: the organisers' template needs scripts/predict.py (Member 2)"; exit 1; fi

docker-build:  ## build the API image (non-root; GIT_SHA baked in for /version)
	docker build --build-arg GIT_SHA=$(GIT_SHA) -t $(IMAGE):$(GIT_SHA) -t $(IMAGE):latest .

docker-run:  ## run the API image with .env (port 8000; PORT= to change)
	docker run --rm -p $(PORT):8000 --env-file .env $(IMAGE):latest

clean:  ## remove caches and the venv (keeps .env and the database)
	rm -rf $(VENV) .pytest_cache .ruff_cache .hypothesis htmlcov .coverage
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
