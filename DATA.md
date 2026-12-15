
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
