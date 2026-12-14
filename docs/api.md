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
| 503 | Database unavailable |

A duplicate bill is never an HTTP error: it is stored with `is_duplicate = true` and the decision is REJECT under R5.
