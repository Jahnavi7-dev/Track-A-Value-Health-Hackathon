# Expense Claim Checker: one-command setup, run, test, eval. Needs Python 3.10+ (e.g. make setup PYTHON=python3.11).
PYTHON ?= python3
VENV   := .venv
BIN    := $(VENV)/bin
HOST   ?= 127.0.0.1
PORT   ?= 8000

.DEFAULT_GOAL := help
.PHONY: help setup run test eval

help:  ## list the targets
	@grep -E '^[a-z]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  make %-6s %s\n", $$1, $$2}'

setup:  ## create .venv (if missing), install pinned requirements, create .env from .env.example (if missing)
	@if [ ! -x $(BIN)/python ]; then \
	  $(PYTHON) -c 'import sys; sys.exit(sys.version_info < (3, 10))' || \
	    { echo "Python 3.10+ needed; $(PYTHON) is $$($(PYTHON) --version 2>&1). Try: make setup PYTHON=python3.11"; exit 1; }; \
	  $(PYTHON) -m venv $(VENV); \
	fi
	$(BIN)/python -m pip install --quiet --upgrade pip
	$(BIN)/python -m pip install --quiet -r requirements.txt
	@[ -f .env ] || { cp .env.example .env && echo "Created .env from .env.example (LLM_PROVIDER=none: regex only)"; }
	@echo "Setup done: $$($(BIN)/python --version)"

run:  ## start the API (default http://127.0.0.1:8000, docs at /docs)
	GIT_SHA=$$(git rev-parse --short HEAD 2>/dev/null || echo unknown) \
	  $(BIN)/uvicorn src.api.main:app --host $(HOST) --port $(PORT)

test:  ## run every automated test
	$(BIN)/python -m pytest -q

eval:  ## evaluate the main system on the contract samples (reports/eval_samples_main.md)
	$(BIN)/python -m src.eval.evaluate --split samples
