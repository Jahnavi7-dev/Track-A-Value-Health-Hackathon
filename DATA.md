
# DATA.md

## 1. Source and Licence

All datasets used in this project are synthetic and generated using Python scripts.

No real people, companies, employee records, or expense bills are used.

The dataset follows the licence of this repository.

## 2. How It Was Generated

### Expense Claims Dataset

Generated using `scripts/generate_claims.py`.

- Random seed: 42
- Total claims: 100
- Total bill files: 108
- Bill format: TXT
- Scenarios: R0 to R13
- Each scenario represents a particular reimbursement policy condition.

### Historical Claims Dataset

Generated using `scripts/generate_history.py`.

- Random seed: 42
- Original historical records: 49,500
- Additional duplicate records: 500
- Total records: 50,000
- Synthetic employees: 500
- Synthetic vendors: 200
- Categories: Meals, Hotel, Transport, Airfare, Train
- Date range: 2023-01-01 to 2025-12-31

## 3. Dataset Size

| Dataset | Count |
|---|---:|
| Total expense claims | 100 |
| Development claims | 70 |
| Sealed test claims | 30 |
| Bill files | 108 |
| Historical original records | 50,000 |
| Historical duplicate records | 500 |
| Total historical CSV rows | 50,500 |

## 4. Historical Dataset Fields

| Field | Type | Meaning | Nullable |
|---|---|---|---|
| employee_id | String | Synthetic employee identifier | No |
| date | Date (ISO format) | Expense transaction date | No |
| vendor | String | Synthetic vendor name | No |
| bill_number | String | Unique generated bill identifier before duplicates are copied | No |
| amount | Decimal | Expense amount in INR | No |
| category | String | Expense category | No |

## 5. Historical Category Distribution

| Category | Records |
|---|---:|
| Airfare | 10,023 |
| Hotel | 10,146 |
| Meals | 10,085 |
| Train | 10,142 |
| Transport | 10,104 |
| **Total** | **50,500** |

## 6. Scenario and Label Distribution

The claim dataset contains scenarios R0–R13.

Labels are stored in `data/labels/all_labels.csv`, with separate development and test label files.

The development set contains 70 claims and the sealed test set contains 30 claims.

The test set includes at least one example from each scenario.

## 7. Messy Cases Included

The synthetic claim dataset includes:

- Missing claim information.
- Missing or unclear bill amounts.
- Conflicting total amounts.
- Duplicate bills.
- Expenses exceeding policy limits.
- Invalid travel dates.
- Late claim submissions.
- Missing hotel GST information.
- Policy entitlement violations.

## 8. Assumed Relationships

The historical dataset uses the following synthetic assumptions:

- 500 synthetic employees.
- 200 synthetic vendors.
- Five expense categories.
- Meal expenses range from INR 100 to INR 800.
- Hotel expenses range from INR 1,000 to INR 6,000.
- Transport expenses range from INR 100 to INR 2,000.
- Airfare expenses range from INR 2,000 to INR 15,000.
- Train expenses range from INR 300 to INR 5,000.
- 500 duplicate records are deliberately added to the historical dataset.

## 9. Known Gaps and Biases

- All vendors and employee identifiers are fictional.
- Historical records are generated randomly and do not represent real spending behaviour.
- Bill layouts are synthetic and may be cleaner than real-world scanned bills.
- Handwriting and OCR noise are not comprehensively represented.
- The historical dataset does not model every possible real-world reimbursement situation.
- Scenario-based labels represent the intended policy condition and may not capture every possible interpretation.

## 10. Sealed Test Set Split Methodology

The split is generated using `scripts/split.py`.

- Random seed: 42.
- Development set: 70 claims.
- Sealed test set: 30 claims.
- Grouped random splitting keeps linked duplicate claims together.
- An R11 example is explicitly included in the test set.
- Claim IDs are checked to prevent overlap.
- All 14 scenarios are represented in the test set.

The test labels must not be used for model training, tuning, or development decisions.

The split manifest is stored in `data/split_manifest.json`.

The final split commit hash will be recorded after committing the split files.

## 11. Reproducibility

Run the following commands from the repository root:

```bash
python scripts/generate_claims.py
python scripts/generate_history.py
python scripts/split.py
```

The scripts use fixed random seeds to support reproducible dataset generation and splitting.

## 12. Relabelling for Policy v1.1

Policy v1.1 (`policy/POLICY.md`, Section H) added R14 (weekend manager note), R15 (claims in INR only) and R16 (hotel nights within the trip). The existing 100 claims were relabelled for these rules **before any evaluation**, with `scripts/relabel_v11.py`.

**Method:** labels are recomputed from the claim data and the policy only, never from the engine's output.

- Only claims labelled APPROVE / R0 can change. Every other label comes from a v1.0 rule that ranks above R14 (R14 is the last rule in the Section G precedence), so it stays.
- R14 fires when a bill is dated Saturday or Sunday and the claim has no `manager_note`. The date is read from the bill's own `Bill Date:` line, and no existing claim has a manager note (the field didn't exist in v1.0).
- R15 and R16 can't fire on existing claims: all 108 bills are in rupees, and all 24 hotel bills are 1 night, which R16 always allows (trip nights + 1 ≥ 1).

**Result:** 5 labels changed from APPROVE / R0 to NEEDS_INFO / R14.

| Claim | Split |
|---|---|
| CLM-0004 | dev |
| CLM-0017 | dev |
| CLM-0021 | dev |
| CLM-0026 | dev |
| CLM-0031 | test |

- The changes are made in `data/labels/all_labels.csv` and in the claim's split file. The `scenario` and `group_id` columns are unchanged, so these five keep their original scenario name; the label is what changed.
- Split sizes are unchanged (70 dev, 30 test). APPROVE goes down by 4 in dev and 1 in test, and NEEDS_INFO goes up by the same.
- The script prints only the changed claim IDs and their split, so no other sealed test label was looked at.
- It is idempotent: running it again changes nothing. `python scripts/relabel_v11.py --check` reports what it would change without writing.
