# Interfaces: what everyone codes against

**Rule:** if you need to change anything in this file, tell the other two *before* you change it and update this file in the same commit. Everything else you can change freely inside your own folders.

Data formats:

| File | What it describes |
|---|---|
| [`claim.schema.json`](claim.schema.json) | internal claim format (claim form + bills + `extracted`); input of `decide()` |
| [`claim_submission.schema.json`](claim_submission.schema.json) | request body of `POST /claims` |
| [`decision.schema.json`](decision.schema.json) | output of `decide()`, response of `POST /claims/{claim_id}/decide` |
| [`samples/`](samples/) | 6 mock claims + `expected_decisions.csv`, and `submission_example.json` |

---

## 1. Folder layout

```
Makefile                    M3   the ONLY setup/run entry point (no scripts/setup.sh)
docker-compose.yml          M1   postgres (+ app service added by M3)
pytest.ini                  M3
db/
  schema.sql                M1   tables, keys, CHECK constraints, partial unique duplicate index
  indexes.sql               M1   indexes added after "before" plans were captured
  migrations/               M1   001_..., 002_kickoff_change.sql
  plans/                    M1   EXPLAIN ANALYZE before/after text files
scripts/
  generate_claims.py        M1   ~100 claims + bills + labels (seeded). Run by M1 only; output COMMITTED
  split.py                  M1   dev/test split (seeded) -> seals test set. Run by M1 only; output COMMITTED
  generate_history.py       M1   50,000 history rows (seeded); run by `make setup`; output gitignored
  load.py                   M1   loads extracted claims (via insert_claim) + history into Postgres
  extract_all.py            M2   data/claims/ -> extract_bill() -> data/extracted/ (one JSON per claim)
  decide_all.py             M2   decide() every claim in (submitted_on, claim_id) order, save_decision(actor='batch')
data/                            claims, bills and labels are COMMITTED; append-only (see §6)
  bills/                    M1   generated .txt / .pdf bills
  claims/                   M1   claim.schema.json per claim, 'extracted' all null, raw_text filled (also for PDFs)
  labels/all_labels.csv     M1   claim_id,decision,rule_id,scenario,group_id
  labels/dev_labels.csv     M1   claim_id,decision,rule_id
  labels/test_labels.csv    M1   SEALED: committed before any tuning, never opened by M2 until final eval
  split_manifest.json       M1   seed + claim IDs per split (no timestamp)
  history*.csv              M1   gitignored; recreated by generate_history.py
  extracted/                M2   gitignored; claims with 'extracted' filled, recreated by extract_all.py
  cache/                    M2   gitignored; cached LLM extraction outputs
src/
  __init__.py (all pkgs)    M3   the others request changes
  config.py                 M3   the ONE config file: reads env vars (§5)
  db/                       M1   connection.py, queries.py (the functions in §3)
  extract/                  M2   extract.py (LLM), regex_extract.py (baseline), pdf_text.py (API path only)
  rules/                    M2   one function per rule: r01_claim_form.py ... r13_unclear_total.py;
                                 thresholds.py (policy constants: 800, 1500, 4000, 30 days ...)
  engine/                   M2   decide.py (runs rules in precedence order), fake_db.py (mocks only)
  eval/                     M2   evaluate.py -> accuracy, confusion matrix, error table (never writes to the DB)
  api/                      M3   main.py (FastAPI), schemas.py, logging setup
tests/
  conftest.py               M3   shared fixtures; the others request changes
  test_rules.py             M2   unit tests per rule (core test for Track A)
  test_queries.py           M1   (optional) cross-claim SQL tests
  test_api_smoke.py         M3   smoke test of the API
predictions/test_predictions.csv  M2   claim_id,decision,rule_id (our format, see §7)
docs/                       M3 assembles; M1 writes data_model.md; M2 writes evaluation.md
README.md                   M3 assembles; each member sends their section to M3
DATA.md                     M1
AI_USAGE.md                 all
.env.example, .gitignore    M3
requirements.txt            M3   pinned (==) ; M1 and M2 send M3 their packages
.github/workflows/ci.yml    M3   (stretch)
Dockerfile                  M3   (stretch)
```

---

## 2. Database tables (owner: Member 1)

Lean: only what the system needs. Exact column types are Member 1's call; **names below are fixed** so M2/M3 can code against them.

| Table | Purpose | Key columns |
|---|---|---|
| `claims` | one row per claim form | `claim_id` PK, `employee_id`, `grade` CHECK IN ('G1','G2','G3'), `trip_purpose`, `travel_start`, `travel_end` CHECK (travel_end >= travel_start), `submitted_on`, `prior_approval_id` |
| `bills` | one row per bill in a claim | `bill_id` PK, `claim_id` FK → claims, `source_file`, `raw_text`, `vendor`, `bill_number`, `bill_date`, `bill_time`, `amount` CHECK (amount >= 0), `category` CHECK IN (...), `gst_number`, `nights`, `train_class`, `cab_route_tag`, `has_alcohol`, `amount_ambiguous`, `is_duplicate` boolean NOT NULL DEFAULT false, `duplicate_of` text NULL, `raw_extracted` JSONB (stretch: GIN index). CHECK (NOT is_duplicate OR duplicate_of IS NOT NULL) |
| `decisions` | one row per decision | `decision_id` PK, `claim_id` FK, `decision` CHECK IN ('APPROVE','REJECT','NEEDS_INFO'), `rule_id`, `reason`, `bill_id`, `model_version`, `decided_at` |
| `audit_log` | trace of every decision | `audit_id` PK, `decision_id` FK, `claim_id`, `rule_hits` (text[] or JSONB), `input_hash`, `actor` CHECK IN ('api','batch'), `created_at` |
| `claims_history` | 50,000 synthetic past claims | `history_id` PK, `employee_id`, `claim_date`, `vendor`, `bill_number`, `amount`, `category` |

`bills` stores `raw_text` and `source_file`, so `get_claim()` can rebuild a full `claim.schema.json` object from the database.

### Duplicate bills (CORE)

```sql
CREATE UNIQUE INDEX ux_bills_dup ON bills (vendor, bill_number, bill_date, amount)
  WHERE is_duplicate = false AND vendor IS NOT NULL AND bill_number IS NOT NULL;
```

`insert_claim` stores each bill in this order (inside a savepoint per bill):
1. If `find_duplicate_bill` finds a match in `claims_history` → insert with `is_duplicate = true`, `duplicate_of = 'HIST-<history_id>'`.
2. Otherwise try a normal insert. On `UniqueViolation` → roll back to the savepoint, look up the original with `find_duplicate_bill`, and insert again with `is_duplicate = true`, `duplicate_of = <original bill_id>`.

This also catches a second copy of a bill inside the same claim. The first copy stored is the original. `load.py` inserts claims in `(submitted_on, claim_id)` order, so the earlier claim keeps the original. **R5 fires on any bill with `is_duplicate = true`.** Nothing crashes and nothing is skipped.

### Daily meal cap (CORE)

For a claim C and an employee-day, the total is the sum of:
- C's own meal bills on that day,
- meal bills on that day from the same employee's **earlier** claims, meaning `(submitted_on, claim_id) < (C.submitted_on, C.claim_id)`,
- that employee's `claims_history` meals on that day.

Bills with `is_duplicate = true` are excluded. Earlier claims count **whatever their decision was** (a known limitation, see `docs/limitations.md`). It is computed in SQL. Because the total only depends on the stored data and this ordering, the result is the same whatever order claims are decided in.

---

## 3. Python functions (signatures are fixed)

### Member 1 → `src/db/queries.py`
All use **parameterised queries only** (`%s` or `%(name)s` placeholders, never f-strings in SQL).

```python
def get_connection() -> "psycopg.Connection": ...
    # reads DATABASE_URL from env (via src/config.py)

def new_ids(conn, n_bills: int) -> tuple[str, list[str]]: ...
    # next free claim_id and n bill_ids from Postgres sequences (API path).
    # load.py moves the sequences past the highest committed ID. CLM-9001..9999 are reserved for mocks.

def insert_claim(conn, claim: dict) -> dict: ...
    # claim matches claim.schema.json with 'extracted' filled; inserts claims + bills rows
    # (incl. raw_text, source_file). Duplicate handling as in §2. Returns the stored claim
    # with is_duplicate / duplicate_of set on every bill. Never raises on a duplicate.

def find_duplicate_bill(conn, vendor: str, bill_number: str, bill_date: str, amount: float,
                        exclude_bill_id: str | None = None) -> dict | None: ...
    # matching original in bills (is_duplicate = false) or claims_history, or None.
    # Returns {"source": "bills"|"history", "id": "BILL-XXXXX"|"HIST-<history_id>", ...}.

def meal_total_for_day(conn, employee_id: str, day: str, claim_id: str) -> float: ...
    # day total as defined in §2 (this claim + earlier claims + history, no duplicates). In SQL.

def get_claim(conn, claim_id: str) -> dict | None: ...
    # full claim.schema.json object rebuilt from claims + bills, or None

def latest_decision(conn, claim_id: str) -> dict | None: ...
    # newest decisions row as decision.schema.json, or None

def list_claim_ids(conn) -> list[str]: ...
    # all claim IDs ordered by (submitted_on, claim_id)

def claims_by_employee(conn, employee_id: str, start: str, end: str) -> list[dict]: ...
    # main read query for the API; date-range on history + current claims

def save_decision(conn, decision: dict, rule_hits: list[str], input_hash: str, actor: str) -> int: ...
    # actor in ('api', 'batch'). Writes decisions row + audit_log row in ONE transaction; returns decision_id
```

### Member 2 → `src/extract/`, `src/engine/`
```python
def extract_bill(raw_text: str) -> dict: ...
    # returns the 'extracted' block of claim.schema.json. Never raises on bad bills: missing -> None.
    # Takes text only. PDFs from the generator already carry raw_text.

def pdf_to_text(pdf_bytes: bytes) -> str: ...
    # src/extract/pdf_text.py. Used ONLY by the API for uploaded PDFs.

def decide(claim: dict, conn=None) -> dict: ...
    # claim: claim.schema.json with 'extracted' filled (from get_claim). Returns decision.schema.json.
    # READ-ONLY: never writes to the database; the caller calls save_decision().
    # conn=None means "no DB" mode with fake_db (mock testing only).

def baseline_decide(claim: dict) -> dict: ...
    # regex extraction from raw_text + single-bill rules only (no SQL rules: no R5, no R6). No DB.

MODEL_VERSION: str  # e.g. "rules-v1+gemini-1.5-flash"; "rules-v1+regex" when LLM_PROVIDER=none
```

Who writes decisions:

| Caller | Stores? | actor |
|---|---|---|
| API `POST /claims/{claim_id}/decide` (M3) | yes, `save_decision` | `api` |
| `scripts/decide_all.py` (M2) | yes, `save_decision` | `batch` |
| `src/eval/evaluate.py` (M2) | **never** | n/a |

`input_hash` = sha256 of the claim JSON with sorted keys, computed by the caller.

### Member 3 → HTTP API (`src/api/main.py`)
| Method | Path | Body / params | Returns |
|---|---|---|---|
| GET | `/health` | none | `{"status":"ok","db":"ok"}` (checks DB connection; 503 if down) |
| GET | `/version` | none | `{"commit_sha": "...", "model_version": "..."}` |
| POST | `/claims` | `claim_submission.schema.json` | `{"claim_id": "...", "bill_ids": [...]}`. Flow: validate → `new_ids` → `pdf_to_text` for PDFs → `extract_bill` → `insert_claim` |
| POST | `/claims/{claim_id}/decide` | none | decision.schema.json. Flow: `get_claim` → `decide` → `save_decision(actor='api')` |
| GET | `/claims/{claim_id}` | none | `{"claim": claim.schema.json, "decision": decision or null}` |
| GET | `/employees/{employee_id}/claims?start=&end=` | dates | list (uses the indexed query) |

OpenAPI docs come free from FastAPI at `/docs`.

---

## 4. Rule precedence (Member 2 implements, everyone uses the same order)

When several rules fire, `rule_id` = the **first** in this order; the rest go in `all_rule_hits`. Same order as `policy/POLICY.md` Section G.

1. **Unreadable or missing data (NEEDS_INFO):** R1 (claim form fields), R2 (bill fields; bill_time for cabs), R13 (unclear total)
2. **Duplicate (REJECT):** R5 (any bill with `is_duplicate = true`)
3. **Rule violations (REJECT):** R3 (dates outside trip), R4 (late submission), R7 (alcohol), R8 (cab timing/route), R9 (cab single-ride cap), R11 (train class), R6 (meal daily cap)
4. **Missing documents (NEEDS_INFO):** R10 (hotel > ₹4,000/night needs prior approval), R12 (GST on hotel bills)
5. **Nothing fired → APPROVE citing R0** ("all rules passed").

Why: a claim we can't read can't be judged; a rule violation is final, so it outranks a missing document that could still be supplied.

Rule details fixed for code and tests:
- **R3:** bill_date in [travel_start − 1 day, travel_end + 1 day], both ends inclusive.
- **R4:** submitted_on − latest bill_date ≤ 30 days is on time; 31+ is late.
- **R6:** total > 800 fires; exactly 800 does not.
- **R7:** `has_alcohol = null` is treated as false.
- **R8:** allowed if `cab_route_tag` is `airport`/`railway_station`, or bill_time is 21:01–23:59 or 00:00–05:59. 21:00 and 06:00–20:59 fire. A missing bill_time on a cab bill fires R2 instead.
- **R11:** rank SL < 3A < 2A < 1A; CC = 3A, EC = 2A. G1 max 3A; G2/G3 max 2A. Any `prior_approval_id` allows any class.

---

## 5. Environment variables (Member 3 owns `.env.example`, read only via `src/config.py`)

```
DATABASE_URL=postgresql://claims:claims@localhost:5432/claims
POSTGRES_USER=claims
POSTGRES_PASSWORD=claims
POSTGRES_DB=claims
LLM_PROVIDER=none            # default: regex only. Or gemini / groq / ollama
LLM_API_KEY=                 # never committed
LLM_MODEL=
SEED=42
LOG_LEVEL=INFO
```

---

## 6. Committed data rules

- `data/claims/`, `data/bills/`, `data/labels/` and `data/split_manifest.json` are committed. `make setup` **loads** them; it never regenerates them. Only the 50K history is regenerated (seeded, gitignored).
- Generator changes may only **add** new claim IDs. Existing claims, bills and labels never change.
- `split.py` never moves a claim that is already in `split_manifest.json`. New claims (e.g. kickoff rules) are added to a split in a separate commit.
- Linked claims share a `group_id` in `all_labels.csv`: a duplicate and its original, or two claims that split one day's meals. `split.py` keeps each group in one split.
- Split: stratified by **scenario** first (each scenario with ≥ 3 claims gets at least 1 test claim), then by decision; ≥ 30 test claims.

---

## 7. Labels and predictions

- `data/labels/dev_labels.csv`, `data/labels/test_labels.csv`, `predictions/test_predictions.csv`: header `claim_id,decision,rule_id`, one row per claim. `rule_id` is `R0` for every APPROVE.
- This predictions format is ours (no organiser template); it is documented in the README and `docs/evaluation.md`.
