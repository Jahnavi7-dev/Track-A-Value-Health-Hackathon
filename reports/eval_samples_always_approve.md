# Evaluation: split=samples, system=always_approve

- Claims: 6 · model_version: `always-approve` · extraction: n/a · run: 2026-12-14T19:58:37+00:00 · 0.0 s

## Summary

| Metric | Value |
|---|---|
| Decision accuracy | 16.7% (1/6) |
| Rule-citation accuracy (decision and rule) | 16.7% (1/6) |

## Per class

| Decision | Precision | Recall | Support |
|---|---|---|---|
| APPROVE | 16.7% | 100.0% | 1 |
| REJECT | – | 0.0% | 3 |
| NEEDS_INFO | – | 0.0% | 2 |

## Confusion matrix (rows: expected, columns: predicted)

| Expected \ Predicted | APPROVE | REJECT | NEEDS_INFO |
|---|---|---|---|
| APPROVE | 1 | 0 | 0 |
| REJECT | 3 | 0 | 0 |
| NEEDS_INFO | 2 | 0 | 0 |

## Accuracy by category

| Category | Accuracy | n |
|---|---|---|
| cab | 0.0% (0/1) | 1 |
| hotel | 0.0% (0/1) | 1 |
| meal | 25.0% (1/4) | 4 |

## Extraction source (bills)

| Source | Bills |
|---|---|
| not used | 7 |

## Errors (5)

| claim_id | expected | predicted | expected rule | predicted rule | reason |
|---|---|---|---|---|---|
| CLM-9002 | REJECT | APPROVE | R6 | R0 | Always APPROVE (sanity line). |
| CLM-9003 | REJECT | APPROVE | R8 | R0 | Always APPROVE (sanity line). |
| CLM-9004 | NEEDS_INFO | APPROVE | R10 | R0 | Always APPROVE (sanity line). |
| CLM-9005 | NEEDS_INFO | APPROVE | R1 | R0 | Always APPROVE (sanity line). |
| CLM-9006 | REJECT | APPROVE | R5 | R0 | Always APPROVE (sanity line). |
