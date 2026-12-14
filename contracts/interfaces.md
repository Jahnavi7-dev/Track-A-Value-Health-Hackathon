# Interfaces: what everyone codes against

**Rule:** if you need to change anything in this file, tell the other two *before* you change it and update this file in the same commit. Everything else you can change freely inside your own folders.

---

## 1. Folder layout of the submission repo (inside the organisers' starter template)

If the starter template already has its own folders, **keep theirs** and map ours onto them. Do not fight the template.

```
docker-compose.yml          M1   postgres (+ app service added by M3)
db/
  schema.sql                M1   tables, keys, CHECK constraints, unique index
  indexes.sql               M1   indexes added after "before" plans were captured
  migrations/               M1   001_..., 002_kickoff_change.sql
  plans/                    M1   EXPLAIN ANALYZE before/after text files
scripts/
  generate_claims.py        M1   ~100 claims + bills + labels (seeded)
  generate_history.py       M1   50,000 history rows (seeded)
  split.py                  M1   dev/test split (seeded) -> seals test set
  load.py                   M1   loads claims, bills, history into Postgres
  setup.sh (or Makefile)    M3   ONE command: up db -> schema -> generate -> load -> run
data/
  bills/                    M1   generated .txt / .pdf bills (gitignored if large; script recreates)
  claims/                   M1   claim form JSON per claim
  labels/dev_labels.csv     M1   claim_id,decision,rule_id
  labels/test_labels.csv    M1   SEALED: committed before any tuning, never opened by M2 until final eval
  cache/                    M2   cached LLM extraction outputs (gitignored)
src/
  db/                       M1   connection.py, queries.py (the functions in section 3)
  extract/                  M2   extract.py (LLM), regex_extract.py (baseline)
  rules/                    M2   one function per rule: r01_claim_form.py ... r13_unclear_total.py
  engine/                   M2   decide.py (runs rules in precedence order)
  eval/                     M2   evaluate.py -> accuracy, confusion matrix, error table
  api/                      M3   main.py (FastAPI), schemas.py, config.py, logging setup
  config.py                 M3   reads env vars
tests/
  test_rules.py             M2   unit tests per rule (core test for Track A)
  test_queries.py           M1   (optional) cross-claim SQL tests
  test_api_smoke.py         M3   smoke test of the API
predictions/test_predictions.csv  M2   claim_id,decision,rule_id  (template format from organisers wins)
docs/                       M3 assembles; M1 writes data_model.md; M2 writes evaluation.md
README.md                   M3 assembles; each member writes their own section
DATA.md                     M1
AI_USAGE.md                 all
.env.example                M3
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
| `bills` | one row per bill in a claim | `bill_id` PK, `claim_id` FK → claims, `vendor`, `bill_number`, `bill_date`, `bill_time`, `amount` CHECK (amount >= 0), `category` CHECK IN (...), `gst_number`, `nights`, `train_class`, `cab_route_tag`, `has_alcohol`, `amount_ambiguous`, `raw_extracted` JSONB (stretch: GIN index) |
| `decisions` | one row per decision | `decision_id` PK, `claim_id` FK, `decision` CHECK IN ('APPROVE','REJECT','NEEDS_INFO'), `rule_id`, `reason`, `bill_id`, `model_version`, `decided_at` |
| `audit_log` | trace of every decision | `audit_id` PK, `decision_id` FK, `claim_id`, `rule_hits` (text[] or JSONB), `input_hash`, `actor` ('engine'/'api'), `created_at` |
| `claims_history` | 50,000 synthetic past claims | `history_id` PK, `employee_id`, `claim_date`, `vendor`, `bill_number`, `amount`, `category` |

**Duplicate bills (CORE):** unique index on `(vendor, bill_number, bill_date, amount)`. A duplicate must be checked against **both** `bills` and `claims_history`. Conflict is handled explicitly → `REJECT` under **R5** (never a crash, never a silent skip).

---

## 3. Python functions (signatures are fixed)

### Member 1 → `src/db/queries.py`
All use **parameterised queries only** (`%s` placeholders, never f-strings in SQL).

```python
def get_connection() -> "psycopg.Connection": ...
    # reads DATABASE_URL from env

def insert_claim(conn, claim: dict) -> None: ...
    # claim dict matches contracts/claim.schema.json; inserts claims + bills rows

def find_duplicate_bill(conn, vendor: str, bill_number: str, bill_date: str, amount: float,
                        exclude_bill_id: str | None = None) -> dict | None: ...
    # returns the matching earlier bill/history row, or None. Uses the unique/composite index.

def meal_total_for_day(conn, employee_id: str, day: str) -> float: ...
    # SUM(amount) of all meal bills for that employee on that day, across ALL their claims.
    # Must be computed in SQL (GROUP BY or SUM() OVER (PARTITION BY employee_id, bill_date)).

def claims_by_employee(conn, employee_id: str, start: str, end: str) -> list[dict]: ...
    # main read query for the API; date-range on history + current claims

def save_decision(conn, decision: dict, rule_hits: list[str], input_hash: str, actor: str) -> int: ...
    # writes decisions row + audit_log row in ONE transaction; returns decision_id
```

### Member 2 → `src/extract/`, `src/engine/`
```python
def extract_bill(raw_text: str) -> dict: ...
    # returns the 'extracted' block of claim.schema.json. Never raises on bad bills: missing -> None.

def decide(claim: dict, conn=None) -> dict: ...
    # claim: claim.schema.json with 'extracted' filled. Returns decision.schema.json.
    # conn=None means "no DB" mode (use only for mock testing before merge).

def baseline_decide(claim: dict) -> dict: ...
    # simple baseline for the comparison (regex extraction + only single-bill rules, or majority class)

MODEL_VERSION: str  # e.g. "rules-v1+llm-<model-name>"
```

### Member 3 → HTTP API (`src/api/main.py`)
| Method | Path | Body / params | Returns |
|---|---|---|---|
| GET | `/health` | none | `{"status":"ok","db":"ok"}` (checks DB connection) |
| GET | `/version` | none | `{"commit_sha": "...", "model_version": "..."}` |
| POST | `/claims` | claim form JSON + bill texts | `{"claim_id": ...}` (validates, extracts, stores) |
| POST | `/claims/{claim_id}/decide` | none | decision.schema.json (stored with audit) |
| GET | `/claims/{claim_id}` | none | claim + latest decision |
| GET | `/employees/{employee_id}/claims?start=&end=` | dates | list (uses the indexed query) |

OpenAPI docs come free from FastAPI at `/docs`.

---

## 4. Rule precedence (Member 2 implements, everyone uses the same order)

When several rules fire, `rule_id` = the **first** in this order; the rest go in `all_rule_hits`.

1. **NEEDS_INFO rules about missing data first:** R1 (claim form fields), R2 (bill fields), R13 (unclear total)
2. **Duplicate:** R5
3. **Hard REJECT rules:** R3 (dates outside trip), R4 (late submission), R7 (alcohol), R8 (cab timing/route), R11 (train class)
4. **Caps:** R6 (meal daily cap), R9 (cab single-ride cap)
5. **Approval / document requirements:** R10 (hotel > ₹4,000 needs prior approval), R12 (GST on hotel bills)
6. Nothing fired → **APPROVE** citing the category rule that allowed it (R6 meal, R8 cab, R10 hotel, R11 train).

Why missing-data first: you can't fairly reject on a number you couldn't read.

---

## 5. Environment variables (Member 3 owns `.env.example`)

```
DATABASE_URL=postgresql://claims:claims@localhost:5432/claims
LLM_PROVIDER=gemini          # or groq / ollama / none (none = regex only)
LLM_API_KEY=                 # never committed
LLM_MODEL=
SEED=42
LOG_LEVEL=INFO
```
