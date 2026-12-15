# Evaluation: split=samples, system=main

- Claims: 6 · model_version: `rules-v1+gemini-3.5-flash-lite` · extraction: cached · run: 2026-12-15T06:17:02+00:00 · 0.0 s

## Summary

| Metric | Value |
|---|---|
| Decision accuracy | 100.0% (6/6) |
| Rule-citation accuracy (decision and rule) | 100.0% (6/6) |

## Per class

| Decision | Precision | Recall | Support |
|---|---|---|---|
| APPROVE | 100.0% | 100.0% | 1 |
| REJECT | 100.0% | 100.0% | 3 |
| NEEDS_INFO | 100.0% | 100.0% | 2 |

## Confusion matrix (rows: expected, columns: predicted)

| Expected \ Predicted | APPROVE | REJECT | NEEDS_INFO |
|---|---|---|---|
| APPROVE | 1 | 0 | 0 |
| REJECT | 0 | 3 | 0 |
| NEEDS_INFO | 0 | 0 | 2 |

## Accuracy by category

| Category | Accuracy | n |
|---|---|---|
| cab | 100.0% (1/1) | 1 |
| hotel | 100.0% (1/1) | 1 |
| meal | 100.0% (4/4) | 4 |

## Extraction source (bills)

| Source | Bills |
|---|---|
| existing block | 7 |

## Errors (0)

None: every decision and cited rule is correct.
