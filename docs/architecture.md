# Architecture

<!-- Owner: Member 3. Describe only what exists in the repository. -->

## Overview
<!-- One paragraph: what the system does end to end. -->

## Components
| Component | Location | Responsibility |
|---|---|---|
| Extraction | `src/extract/`, `scripts/extract_all.py` | |
| Database access | `src/db/` | |
| Rule engine | `src/rules/`, `src/engine/`, `scripts/decide_all.py` | |
| Evaluation | `src/eval/` | |
| API | `src/api/` | |
| Configuration | `src/config.py` | |

## Data flow
```mermaid
flowchart LR
  S[POST /claims: claim_submission] --> P[PDF to text: API only]
  P --> X[Extraction: LLM, regex fallback]
  G[Committed data/claims] --> XA[extract_all.py] --> X
  X --> I[insert_claim: duplicate flag]
  I --> DB[(PostgreSQL)]
  DB --> R[decide: rules R1–R13 + SQL meal cap, read-only]
  R --> C[Caller: API or decide_all.py]
  C --> SD[save_decision: decision + audit, one transaction]
  SD --> DB
  DB --> E[evaluate.py: read-only]
```

## Design decisions
- **LLM for extraction only; deterministic rules for decisions:** <!-- rationale -->
- **Cross-claim rules in SQL:** <!-- rationale -->
- **Duplicates flagged at insert, not rejected by the database:** <!-- partial unique index + is_duplicate; R5 reads the flag -->
- **`decide()` is read-only; the caller saves:** <!-- evaluation can never pollute the database -->
- **Decision and audit written in one transaction:** <!-- rationale -->
- **Extraction cache and fallback:** <!-- rationale -->
