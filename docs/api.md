# API reference

<!-- Owner: Member 3. Interactive OpenAPI docs are served at /docs. -->

Base URL: `http://localhost:8000`

| Method | Path | Description |
|---|---|---|
| GET | `/health` | Service and database status |
| GET | `/version` | Commit SHA and model version |
| POST | `/claims` | Submit a claim with bills |
| POST | `/claims/{claim_id}/decide` | Decide a claim; stores decision and audit record |
| GET | `/claims/{claim_id}` | Claim with latest decision |
| GET | `/employees/{employee_id}/claims` | Claims by employee and date range |

## Examples
<!-- Request and response for each endpoint. -->

## Errors
| Status | When |
|---|---|
| 404 | Unknown claim |
| 422 | Invalid request body or parameters |
| 503 | Database unavailable |
