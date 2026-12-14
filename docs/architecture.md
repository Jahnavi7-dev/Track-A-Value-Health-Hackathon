# Architecture

<!-- Owner: Member 3. Describe only what exists in the repository. -->

## Overview
<!-- One paragraph: what the system does end to end. -->

## Components
| Component | Location | Responsibility |
|---|---|---|
| Extraction | `src/extract/` | |
| Database access | `src/db/` | |
| Rule engine | `src/rules/`, `src/engine/` | |
| Evaluation | `src/eval/` | |
| API | `src/api/` | |

## Data flow
```mermaid
flowchart LR
  B[Bill .txt/.pdf] --> X[Extraction: LLM, regex fallback]
  X --> DB[(PostgreSQL)]
  DB --> R[Rule engine R1–R13 + SQL cross-claim checks]
  R --> D[Decision + audit record]
  D --> DB
  API[FastAPI] --> X
  API --> R
```

## Design decisions
- **LLM for extraction only; deterministic rules for decisions:** <!-- rationale -->
- **Cross-claim rules in SQL:** <!-- rationale -->
- **Decision and audit written in one transaction:** <!-- rationale -->
- **Extraction cache and fallback:** <!-- rationale -->
