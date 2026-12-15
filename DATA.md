
# DATA.md

## 1. Source and Licence

All datasets used in this project are synthetic and generated using Python scripts. We used our own generated data and our own sealed dev/test split (Version T in the team plan; `DATA_VERSION=T`), not organiser-provided data.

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
| Total expense claims | 114 (100 v1.0 + 14 v1.1) |
| Development claims | 80 (70 + 10) |
| Sealed test claims | 34 (30 + 4) |
| Bill files | 122 (108 + 14) |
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

The claim dataset contains scenarios R0–R13 (v1.0, 100 claims) and six v1.1 scenarios for R14–R16 (14 claims, section 13).

Labels are stored in `data/labels/all_labels.csv`, with separate development and test label files.

The development set contains 80 claims and the sealed test set contains 34 claims (v1.0: 70 / 30; v1.1 added 10 / 4).

The test set includes at least one example from each v1.0 scenario, and at least one claim for each of R14, R15 and R16.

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

The split is generated using `scripts/split.py`. The figures below are the original v1.0 split (100 claims);
the 14 v1.1 claims were added later and split separately (section 13).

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
python scripts/relabel_v11.py          # policy v1.1 labels for the existing claims (section 12)
python scripts/generate_claims_v11.py  # the 14 v1.1 claims, appended (section 13)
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

## 13. Policy v1.1 Claims (R14–R16)

`scripts/generate_claims_v11.py` (seed 1101) added **14 claims, CLM-0101 to CLM-0114** (bills BILL-00109 to BILL-00122), after the relabelling in section 12 and before any evaluation. No existing claim, bill or label was changed: the script only appends, and refuses to overwrite a file.

Each claim is built from a scenario, and the scenario is the label. Before anything is written, the script checks every label against the policy from the generation values (not the engine): the claim's own v1.1 rule fires, and no v1.0 rule (R1, R3, R4, R6, R9, R10) does.

| Scenario | Label | Claims | dev | test |
|---|---|---:|---:|---:|
| `R14_weekend_no_note`: a Saturday/Sunday meal, night airport cab or sleeper train; no manager note | NEEDS_INFO / R14 | 3 | 2 | 1 |
| `R14_weekend_with_note`: the same, with a `manager_note` | APPROVE / R0 | 3 | 3 | 0 |
| `R15_usd`: a meal billed in USD (`USD 45.00` or `$32.75`) | NEEDS_INFO / R15 | 2 | 1 | 1 |
| `R15_eur`: a meal billed in EUR (`EUR 45.00` or `€18.50`) | NEEDS_INFO / R15 | 2 | 2 | 0 |
| `R16_nights_over_limit`: a 2-night trip, hotel 4 nights (allowed 3) | REJECT / R16 | 2 | 1 | 1 |
| `R16_nights_at_limit`: a 2-night trip with 3 hotel nights, and a same-day trip with 1 night | APPROVE / R0 | 2 | 1 | 1 |
| **Total** | | **14** | **10** | **4** |

By decision: dev has APPROVE/R0 4, NEEDS_INFO/R14 2, NEEDS_INFO/R15 3, REJECT/R16 1. Test has one each of APPROVE/R0, NEEDS_INFO/R14, NEEDS_INFO/R15 and REJECT/R16.

**Keeping the claims clean:**
- **Employees:** EMP-0701 to EMP-0714, used by no other claim and not in the 50K history (EMP-0001 to EMP-0500), so no daily meal total crosses claims (R6).
- **Bill numbers:** `V11-NNNNN`, which can't duplicate a history row (`HIST-…`) or an existing bill (R5).
- **Dates:** claims outside the R14 scenarios use weekday bill dates (hotel bills: the check-out date), so R14 can't change their label.
- **Hotels:** every hotel bill shows a GSTIN (R12) and a rate of at most Rs 4,000 per night (R10).
- **Format:** the bill text uses the same layout as the v1.0 bills. `extracted` is left null, including the new `currency` field, and the claim form includes `manager_note`.

**Split:** seeded. One claim from each of the R14, R15 and R16 groups went to test, plus one more at random: 10 dev, 4 test. The new rows were appended to `all_labels.csv`, `dev_labels.csv` and `test_labels.csv`. `data/split_manifest.json` lists the new IDs in `dev_claim_ids` / `test_claim_ids` and in a `v11_claims` record, and its counts are updated (114 / 80 / 34).

**Known gap:** the cab bills (here and in v1.0) say "Route: Airport to Hotel", which the regex extractor reads as a hotel bill. The labels are right; the extraction is what's wrong.

