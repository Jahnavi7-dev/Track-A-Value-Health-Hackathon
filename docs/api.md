# API reference

Base URL: `http://localhost:8000`. Interactive OpenAPI docs are served at `/docs`.

| Method | Path | Description |
|---|---|---|
| GET | `/health` | Service and database status |
| GET | `/version` | Commit SHA and model version |
| POST | `/claims` | Submit a claim with bills ([`claim_submission.schema.json`](../contracts/claim_submission.schema.json)); the server assigns `claim_id` and `bill_ids`, extracts and stores |
| POST | `/claims/{claim_id}/decide` | Decide a claim; stores decision and audit record (actor `api`) |
| GET | `/claims/{claim_id}` | Claim ([`claim.schema.json`](../contracts/claim.schema.json)) with latest decision |
| GET | `/employees/{employee_id}/claims` | Claims by employee and date range |

## Examples
Real responses from `make run` with `LLM_PROVIDER=none` and in-memory storage (no `DATABASE_URL`). The
request body is [`contracts/samples/submission_example.json`](../contracts/samples/submission_example.json).
Timestamps and IDs will differ on your machine.

**Service status**
```bash
curl -s localhost:8000/health
```
```json
{"status": "ok", "db": "not_configured", "storage": "memory"}
```
After `make setup` the claims are stored in PostgreSQL, and this reads `{"status": "ok", "db": "ok", "storage": "postgres"}`.

```bash
curl -s localhost:8000/version
```
```json
{"commit_sha": "64c7f83", "model_version": "rules-v2+regex"}
```

**Submit a claim** (201): the server assigns the IDs, extracts the bills and stores the claim.
```bash
curl -s -X POST localhost:8000/claims -H 'Content-Type: application/json' \
     -d @contracts/samples/submission_example.json
```
```json
{"claim_id": "CLM-0001", "bill_ids": ["BILL-00001"]}
```

**Decide it**: the decision and its audit row are stored together.
```bash
curl -s -X POST localhost:8000/claims/CLM-0001/decide
```
```json
{
  "claim_id": "CLM-0001",
  "decision": "APPROVE",
  "rule_id": "R0",
  "reason": "All 16 rules passed for 1 bill, total Rs 567 (R0).",
  "bill_id": null,
  "all_rule_hits": [],
  "model_version": "rules-v2+regex",
  "decided_at": "2026-12-15T11:00:49+00:00"
}
```

A rejection names the bill and gives the numbers. Here the contract sample CLM-9002 is submitted as two
plain-text bills (a ₹640 dinner and a ₹310 breakfast on the same day):
```json
{
  "claim_id": "CLM-0001",
  "decision": "REJECT",
  "rule_id": "R6",
  "reason": "Meal total on 2026-11-05 is Rs 950, above the Rs 800/day cap (R6).",
  "bill_id": "BILL-00001",
  "all_rule_hits": ["R6"],
  "model_version": "rules-v2+regex",
  "decided_at": "2026-12-15T11:00:58+00:00"
}
```

**Read the claim and its latest decision**
```bash
curl -s localhost:8000/claims/CLM-0001
```
```json
{
  "claim": {
    "claim_id": "CLM-0001",
    "employee_id": "EMP-0101",
    "grade": "G1",
    "trip_purpose": "Client visit, Bengaluru",
    "travel_start": "2026-11-02",
    "travel_end": "2026-11-04",
    "submitted_on": "2026-11-10",
    "prior_approval_id": null,
    "manager_note": null,
    "bills": [
      {
        "bill_id": "BILL-00001",
        "source_file": "lunch_receipt.txt",
        "raw_text": "Saravana Bhavan\nBill No: SB-4471\nDate: 03/11/2026 13:20\nMeals x2  540.00\nGST 5%  27.00\nTOTAL  567.00\nGSTIN 29ABCDE1234F1Z5",
        "extracted": {
          "vendor": "Saravana Bhavan", "bill_number": "SB-4471", "bill_date": "2026-11-03",
          "bill_time": "13:20", "amount": 567.0, "amount_ambiguous": false, "category": "meal",
          "gst_number": "29ABCDE1234F1Z5", "nights": null, "train_class": null,
          "cab_route_tag": null, "has_alcohol": false, "currency": null
        },
        "is_duplicate": false,
        "duplicate_of": null
      }
    ]
  },
  "decision": {"claim_id": "CLM-0001", "decision": "APPROVE", "rule_id": "R0", "...": "as above"}
}
```

**An employee's claims in a date range**
```bash
curl -s 'localhost:8000/employees/EMP-0101/claims?start=2026-11-01&end=2026-11-30'
```
```json
[{"source": "claim", "claim_id": "CLM-0001", "submitted_on": "2026-11-10", "bill_dates": ["2026-11-03"], "amount": 567.0}]
```

**Errors**: a body that breaks the contract (422) and an unknown claim (404).
```json
{"error": "validation_error", "detail": [{"loc": "grade", "message": "'G9' is not one of ['G1', 'G2', 'G3', None]"}]}
```
```json
{"error": "not_found", "detail": "Claim CLM-0999 not found"}
```

## Errors
| Status | When |
|---|---|
| 404 | Unknown claim |
| 422 | Invalid request body or parameters (wrong types, bad formats, unknown fields, a bill with neither or both of `raw_text`/`pdf_base64`). Missing claim-form fields are **not** an error: the claim is stored and R1 returns NEEDS_INFO |
| 503 | `GET /health` only: claims are stored in the database (`storage: postgres`) and it is unavailable. With in-memory storage a database that is down is reported as `db: down` with status 200 |
| 500 | Unexpected error. The body never contains a traceback; `detail` quotes the request ID, and the traceback is in the server log under that ID |

Every error body is JSON `{"error": "<code>", "detail": ...}`.

A duplicate bill is never an HTTP error: it is stored with `is_duplicate = true` and the decision is REJECT under R5.

## Showcase UI
`make run`, then open <http://localhost:8000/> (it redirects to `/ui/`). A single page served by
the API itself (`src/api/ui/`: HTML, CSS and JavaScript, no build step, no external requests) that
uses only the endpoints above:

- a status bar from `/health` and `/version`;
- a claim form with bills pasted as text or uploaded as `.txt` / `.pdf`, and the six contract samples
  one click away; **Submit and decide** calls `POST /claims`, `POST /claims/{claim_id}/decide` and
  `GET /claims/{claim_id}`;
- the decision: verdict, cited rule and its name, reason, every rule that fired, the fields read
  from each bill (with duplicate flags), and the request ID;
- **Run 6 samples** (or open `/ui/?demo`): submits every contract sample in submission order, decides
  each one and compares with `expected_decisions.csv`.

`/ui/` and `/ui/samples/` (the contract samples, read-only) are static files, not part of the API
contract, so they are not in OpenAPI. Server data is always inserted as text, never as HTML.

## Request IDs and logs
Every response carries an `X-Request-ID` header (`src/api/middleware.py`). Send your own
`X-Request-ID` (1–64 characters from `A-Z a-z 0-9 . _ -`) and it is echoed back; anything
else is replaced by a new random ID.

The server logs one JSON object per line on stderr (`src/api/logging_setup.py`, level from
`LOG_LEVEL`). Every line written while a request runs, including lines from the extractor and
the engine, has that request's `request_id`, so one request can be traced end to end:

```bash
curl -s -X POST localhost:8000/claims/CLM-0001/decide -H 'X-Request-ID: check-1'
# server log:
# {"level": "INFO", "logger": "src.api.services", "event": "decision", "request_id": "check-1",
#  "claim_id": "CLM-0001", "decision": "APPROVE", "rule_id": "R0", "model_version": "rules-v2+regex", ...}
# {"level": "INFO", "logger": "src.api.access", "event": "request", "request_id": "check-1",
#  "method": "POST", "path": "/claims/CLM-0001/decide", "status": 200, "latency_ms": 1.5}
```

| Event | When | Fields |
|---|---|---|
| `request` | every request, when it ends (WARNING for 5xx) | `method`, `path`, `status`, `latency_ms` |
| `claim_stored` | `POST /claims` stored a claim | `claim_id`, `bills`, `duplicates` |
| `decision` | `POST /claims/{claim_id}/decide` stored a decision | `claim_id`, `decision`, `rule_id`, `model_version`, `all_rule_hits` |
| `request_error` | a 404 or 422 | `status`, `error` |
| `unhandled_error` | a 500 | `method`, `path`, `exc_type`, `traceback` |
| `db_ping_failed` | `/health` could not reach the database | `error` (exception type only; the URL is never logged) |
