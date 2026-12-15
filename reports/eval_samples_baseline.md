# Evaluation: split=samples, system=baseline

- Claims: 6 · model_version: `baseline-regex-v1` · extraction: n/a · run: 2026-12-14T19:58:37+00:00 · 0.0 s

## Summary

| Metric | Value |
|---|---|
| Decision accuracy | 66.7% (4/6) |
| Rule-citation accuracy (decision and rule) | 66.7% (4/6) |

## Per class

| Decision | Precision | Recall | Support |
|---|---|---|---|
| APPROVE | 33.3% | 100.0% | 1 |
| REJECT | 100.0% | 33.3% | 3 |
| NEEDS_INFO | 100.0% | 100.0% | 2 |

## Confusion matrix (rows: expected, columns: predicted)

| Expected \ Predicted | APPROVE | REJECT | NEEDS_INFO |
|---|---|---|---|
| APPROVE | 1 | 0 | 0 |
| REJECT | 2 | 1 | 0 |
| NEEDS_INFO | 0 | 0 | 2 |

## Accuracy by category

| Category | Accuracy | n |
|---|---|---|
| cab | 100.0% (1/1) | 1 |
| hotel | 100.0% (1/1) | 1 |
| meal | 50.0% (2/4) | 4 |

## Extraction source (bills)

| Source | Bills |
|---|---|
| regex (inside baseline) | 7 |

## Errors (2)

| claim_id | expected | predicted | expected rule | predicted rule | reason |
|---|---|---|---|---|---|
| CLM-9002 | REJECT | APPROVE | R6 | R0 | All 11 rules passed for 2 bills, total Rs 950 (R0). |
| CLM-9006 | REJECT | APPROVE | R5 | R0 | All 11 rules passed for 1 bill, total Rs 567 (R0). |
