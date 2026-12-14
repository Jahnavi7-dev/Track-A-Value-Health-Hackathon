# Evaluation and error analysis

<!-- Owner: Member 2. The sealed test set is evaluated once, after all merges, and never used for tuning. -->

## Metric
Decision accuracy (APPROVE / REJECT / NEEDS_INFO) on the sealed test set, reported next to a baseline. Rule-citation accuracy (correct decision and correct rule) is reported alongside.

## Baseline
Regex extraction (`extract_bill_regex`) + single-bill rules only. The SQL rules are not applied (no R5 duplicate check, no R6 daily meal cap). "Always APPROVE" is reported as an extra sanity line only.

`evaluate.py` never writes to the database.

## Predictions file
`predictions/test_predictions.csv`: CSV with header `claim_id,decision,rule_id`, one row per claim in the sealed test set. `decision` is APPROVE, REJECT or NEEDS_INFO; `rule_id` is the cited rule (`R0` for every APPROVE). Same columns as `data/labels/*_labels.csv`.

## Results
| Split | System | Decision accuracy | Rule-citation accuracy |
|---|---|---|---|
| Dev | Always APPROVE (sanity) | | |
| Dev | Baseline | | |
| Dev | Expense Claim Checker | | |
| Test | Always APPROVE (sanity) | | |
| Test | Baseline | | |
| Test | Expense Claim Checker | | |

## Confusion matrix (test)
| Actual \ Predicted | APPROVE | REJECT | NEEDS_INFO |
|---|---|---|---|
| APPROVE | | | |
| REJECT | | | |
| NEEDS_INFO | | | |

## Accuracy by category and rule
<!-- meal / cab / hotel / train; per rule. -->

## Error analysis
| Claim | Expected | Predicted | Cause |
|---|---|---|---|
| | | | |

## Iterations on the dev set
<!-- Each change and its effect. -->

## Where the system fails
<!-- Patterns and reasons. -->
