"""Tests for src/eval: metrics on small hand-made inputs, and the evaluate CLI guards."""

import csv

import pytest

from src.eval import evaluate, metrics


def rec(cid, decision, rule, reason="r"):
    return {"claim_id": cid, "decision": decision, "rule_id": rule, "reason": reason}


# 5 labelled claims
EXPECTED = {
    "C1": rec("C1", "APPROVE", "R0"),
    "C2": rec("C2", "REJECT", "R6"),
    "C3": rec("C3", "REJECT", "R8"),
    "C4": rec("C4", "NEEDS_INFO", "R1"),
    "C5": rec("C5", "NEEDS_INFO", "R10"),
}
PREDICTED = {
    "C1": rec("C1", "APPROVE", "R0"),        # right, right rule
    "C2": rec("C2", "REJECT", "R5"),         # right decision, wrong rule
    "C3": rec("C3", "APPROVE", "R0"),        # wrong decision
    "C4": rec("C4", "NEEDS_INFO", "R1"),     # right, right rule
    "C5": rec("C5", "REJECT", "R7"),         # wrong decision
}


# --------------------------------------------------------------------------- accuracy

def test_decision_accuracy():
    assert metrics.decision_accuracy(EXPECTED, PREDICTED) == 3 / 5


def test_rule_citation_accuracy_needs_decision_and_rule():
    assert metrics.rule_citation_accuracy(EXPECTED, PREDICTED) == 2 / 5   # C2 has the right decision only


def test_perfect_and_empty():
    assert metrics.decision_accuracy(EXPECTED, EXPECTED) == 1.0
    assert metrics.rule_citation_accuracy(EXPECTED, EXPECTED) == 1.0
    assert metrics.decision_accuracy({}, {}) is None
    assert metrics.rule_citation_accuracy({}, PREDICTED) is None


def test_missing_prediction_counts_as_wrong():
    preds = {k: v for k, v in PREDICTED.items() if k != "C1"}
    assert metrics.decision_accuracy(EXPECTED, preds) == 2 / 5
    assert metrics.rule_citation_accuracy(EXPECTED, preds) == 1 / 5


def test_extra_predictions_are_ignored():
    preds = {**PREDICTED, "C9": rec("C9", "APPROVE", "R0")}
    assert metrics.decision_accuracy(EXPECTED, preds) == 3 / 5


# --------------------------------------------------------------------------- confusion matrix

def test_confusion_matrix():
    m = metrics.confusion_matrix(EXPECTED, PREDICTED)
    assert m == {
        "APPROVE":    {"APPROVE": 1, "REJECT": 0, "NEEDS_INFO": 0, "OTHER": 0},
        "REJECT":     {"APPROVE": 1, "REJECT": 1, "NEEDS_INFO": 0, "OTHER": 0},
        "NEEDS_INFO": {"APPROVE": 0, "REJECT": 1, "NEEDS_INFO": 1, "OTHER": 0},
    }
    assert sum(sum(row.values()) for row in m.values()) == len(EXPECTED)


def test_confusion_matrix_puts_missing_or_unknown_predictions_in_other():
    preds = {"C1": rec("C1", "MAYBE", "R0")}                 # C2..C5 missing
    m = metrics.confusion_matrix(EXPECTED, preds)
    assert m["APPROVE"]["OTHER"] == 1 and m["REJECT"]["OTHER"] == 2 and m["NEEDS_INFO"]["OTHER"] == 2


# --------------------------------------------------------------------------- per class / groups / errors

def test_per_class_precision_recall():
    pc = metrics.per_class(EXPECTED, PREDICTED)
    assert pc["APPROVE"] == {"precision": 1 / 2, "recall": 1.0, "support": 1}      # predicted APPROVE: C1 ok, C3 wrong
    assert pc["REJECT"] == {"precision": 1 / 2, "recall": 1 / 2, "support": 2}     # predicted REJECT: C2 ok, C5 wrong
    assert pc["NEEDS_INFO"] == {"precision": 1.0, "recall": 1 / 2, "support": 2}


def test_per_class_zero_denominator_is_none():
    exp = {"C1": rec("C1", "APPROVE", "R0")}
    pc = metrics.per_class(exp, {"C1": rec("C1", "APPROVE", "R0")})
    assert pc["REJECT"] == {"precision": None, "recall": None, "support": 0}


def test_grouped_accuracy():
    groups = {"C1": "meal", "C2": "meal", "C3": "cab", "C4": "hotel"}             # C5 has no group
    g = metrics.grouped_accuracy(EXPECTED, PREDICTED, groups)
    assert g["meal"] == {"n": 2, "correct": 2, "accuracy": 1.0}
    assert g["cab"] == {"n": 1, "correct": 0, "accuracy": 0.0}
    assert g["unknown"] == {"n": 1, "correct": 0, "accuracy": 0.0}


def test_error_table_lists_wrong_decision_or_wrong_rule():
    errs = metrics.errors(EXPECTED, PREDICTED)
    assert [e["claim_id"] for e in errs] == ["C2", "C3", "C5"]
    assert errs[0] == {"claim_id": "C2", "expected": "REJECT", "predicted": "REJECT",
                       "expected_rule": "R6", "predicted_rule": "R5", "reason": "r"}


# --------------------------------------------------------------------------- CLI guards

@pytest.fixture
def tmp_out(tmp_path, monkeypatch):
    monkeypatch.setattr(evaluate, "REPORTS_DIR", tmp_path / "reports")
    monkeypatch.setattr(evaluate, "PREDICTIONS_FILE", tmp_path / "predictions" / "test_predictions.csv")
    return tmp_path


def test_test_split_refuses_without_confirm_and_never_reads_labels(monkeypatch, capsys, tmp_out):
    monkeypatch.setattr(evaluate, "load", lambda split: pytest.fail("test labels must not be read"))
    assert evaluate.main(["--split", "test"]) == evaluate.EXIT_NEEDS_CONFIRM
    err = capsys.readouterr().err
    assert "SEALED" in err and "--confirm-final" in err


def test_missing_dev_data_gives_a_clear_message(monkeypatch, tmp_path, capsys, tmp_out):
    monkeypatch.setattr(evaluate, "LABELS_DIR", tmp_path / "labels")
    assert evaluate.main(["--split", "dev"]) == evaluate.EXIT_NO_DATA
    err = capsys.readouterr().err
    assert "dev_labels.csv not found" in err and "--split samples" in err


def test_labelled_claim_without_a_file_is_reported(monkeypatch, tmp_path, capsys, tmp_out):
    labels = tmp_path / "labels"
    labels.mkdir()
    (labels / "dev_labels.csv").write_text("claim_id,decision,rule_id\nCLM-0001,APPROVE,R0\n")
    monkeypatch.setattr(evaluate, "LABELS_DIR", labels)
    monkeypatch.setattr(evaluate, "CLAIMS_DIR", tmp_path / "claims")
    assert evaluate.main(["--split", "dev"]) == evaluate.EXIT_NO_DATA
    assert "CLM-0001" in capsys.readouterr().err


@pytest.mark.parametrize("system, expect_file", [("main", True), ("baseline", False), ("always_approve", False)])
def test_only_main_writes_test_predictions(monkeypatch, tmp_out, mock_claims, expected_decisions, system, expect_file):
    labels = {cid: rec(cid, r["decision"], r["rule_id"]) for cid, r in expected_decisions.items()}
    monkeypatch.setattr(evaluate, "load", lambda split: (mock_claims, labels))
    assert evaluate.main(["--split", "test", "--system", system, "--confirm-final"]) == evaluate.EXIT_OK
    path = evaluate.PREDICTIONS_FILE
    assert path.exists() is expect_file
    if expect_file:
        rows = list(csv.DictReader(path.open()))
        assert list(rows[0]) == ["claim_id", "decision", "rule_id"]
        assert {r["claim_id"]: (r["decision"], r["rule_id"]) for r in rows} == \
               {cid: (r["decision"], r["rule_id"]) for cid, r in expected_decisions.items()}


def test_samples_main_cached_is_perfect_and_writes_report(tmp_out, capsys):
    assert evaluate.main(["--split", "samples"]) == evaluate.EXIT_OK
    report = (tmp_out / "reports" / "eval_samples_main.md").read_text()
    assert "| Decision accuracy | 100.0% (6/6) |" in report
    assert "| existing block | 7 |" in report
    assert not evaluate.PREDICTIONS_FILE.exists()          # only --split test writes predictions
