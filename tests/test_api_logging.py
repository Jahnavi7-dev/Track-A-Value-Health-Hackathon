"""Tests for src/api/logging_setup.py: JSON lines, request ID, no duplicate handlers."""

import json
import logging

import pytest

from src.api.logging_setup import JsonFormatter, setup_logging, log_event, request_id_var


@pytest.fixture
def records():
    """Capture formatted lines from a dedicated logger, independent of the root handlers."""
    lines: list[str] = []

    class ListHandler(logging.Handler):
        def emit(self, record):
            lines.append(self.format(record))

    handler = ListHandler()
    handler.setFormatter(JsonFormatter())
    logger = logging.getLogger("test.logging_setup")
    logger.setLevel(logging.DEBUG)
    logger.addHandler(handler)
    logger.propagate = False
    yield logger, lines
    logger.removeHandler(handler)


def test_event_fields_become_top_level_json_keys(records):
    logger, lines = records
    log_event(logger, "decision", claim_id="CLM-0001", decision="APPROVE", rule_id="R0")
    entry = json.loads(lines[0])
    assert entry["event"] == "decision"
    assert entry["level"] == "INFO"
    assert entry["logger"] == "test.logging_setup"
    assert (entry["claim_id"], entry["decision"], entry["rule_id"]) == ("CLM-0001", "APPROVE", "R0")
    assert entry["request_id"] == "-"  # outside a request


def test_request_id_from_context(records):
    logger, lines = records
    token = request_id_var.set("req-123")
    try:
        log_event(logger, "x")
    finally:
        request_id_var.reset(token)
    assert json.loads(lines[0])["request_id"] == "req-123"


def test_reserved_field_names_do_not_crash(records):
    logger, lines = records
    log_event(logger, "x", message="hi", name="n")  # would raise KeyError in plain logging
    entry = json.loads(lines[0])
    assert (entry["field_message"], entry["field_name"]) == ("hi", "n")


def test_non_json_values_are_stringified(records):
    from datetime import date

    logger, lines = records
    log_event(logger, "x", day=date(2026, 12, 3))
    assert json.loads(lines[0])["day"] == "2026-12-03"


def test_exception_logged_with_type(records):
    logger, lines = records
    try:
        raise RuntimeError("boom")
    except RuntimeError:
        logger.exception("failed")
    entry = json.loads(lines[0])
    assert entry["exc_type"] == "RuntimeError" and "boom" in entry["traceback"]


def test_setup_logging_is_idempotent():
    root = logging.getLogger()
    setup_logging("WARNING")
    setup_logging("DEBUG")
    ours = [h for h in root.handlers if h.get_name() == "claims-json"]
    assert len(ours) == 1
    assert root.level == logging.DEBUG


def test_unknown_level_falls_back_to_info():
    setup_logging("LOUD")
    assert logging.getLogger().level == logging.INFO


def test_noisy_third_party_loggers_are_quietened():
    setup_logging("DEBUG")
    assert logging.getLogger("httpx").level == logging.WARNING
