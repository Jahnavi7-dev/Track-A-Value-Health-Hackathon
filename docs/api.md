# API reference

<!-- Owner: Member 3. Interactive OpenAPI docs are served at /docs. -->

Base URL: `http://localhost:8000`

| Method | Path | Description |
|---|---|---|
| GET | `/health` | Service and database status |
| GET | `/version` | Commit SHA and model version |
| POST | `/claims` | Submit a claim with bills ([`claim_submission.schema.json`](../contracts/claim_submission.schema.json)); the server assigns `claim_id` and `bill_ids`, extracts and stores |
| POST | `/claims/{claim_id}/decide` | Decide a claim; stores decision and audit record (actor `api`) |
| GET | `/claims/{claim_id}` | Claim ([`claim.schema.json`](../contracts/claim.schema.json)) with latest decision |
| GET | `/employees/{employee_id}/claims` | Claims by employee and date range |

## Examples
<!-- Request and response for each endpoint. POST /claims body: contracts/samples/submission_example.json. -->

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
#  "claim_id": "CLM-0001", "decision": "APPROVE", "rule_id": "R0", "model_version": "rules-v1+regex", ...}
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
