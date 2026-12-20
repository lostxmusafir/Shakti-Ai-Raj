# Zydrakon AI

Created by **Raj Patil**. Zydrakon AI is an internal, policy-aware AI data analyst that translates natural-language questions (English, Hinglish, and Hindi) into declarative `AnalysisPlan` ASTs and runs them deterministically inside isolated DuckDB sessions.

## Key Capabilities

- **Deterministic Calculations** — LLMs plan queries; DuckDB/Polars compute every sum, count, filter, and trend.
- **Independent Verification & Source Rows** — Answers carry check status, SQL provenance, and a filterable source-rows grid.
- **Follow-up Understanding v2** — Rewrites follow-ups using the previous compact plan with a deterministic verifier and inline `"Not what I meant"` verbatim re-ask.
- **Multi-Format Uploads & Hardening** — CSV, Excel (`.xlsx`, `.xls`), and Parquet with magic-byte validation, zip-bomb checks, filename sanitization, DuckDB row limits, and timeouts.
- **Policy Evaluation & RBAC** — Unit/role tenancy (`employee`, `unit_admin`, `super_admin`, `tech_admin`), `httpOnly` `SameSite=Lax` cookie auth, and CSRF protection.
- **Pinned Dashboard & Exports** — Export CSV, two-sheet Excel XML (`Data` + `Query`), Markdown, and Print/PDF; pin query plans (never raw rows) to `/dashboard`.

## Architecture

```mermaid
flowchart LR
  UI["Next.js 16 Frontend"] -->|REST / SSE + httpOnly Cookie| API["FastAPI Backend"]
  API --> Orch["Orchestrator Façade"]
  Orch --> Plan["planning_flow.py + Validator"]
  Orch --> Handlers["handlers/ (chat, inspection, policy, analysis)"]
  Plan --> Duck["Isolated DuckDB Engine"]
  Duck --> Verify["Result Verifier"]
  Verify --> Ans["answering.py (grounded, concise)"]
  API --> Mongo["MongoDB / Local Mock DB"]
```

## Quick Start

### Windows (PowerShell)

```powershell
# Backend
backend\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000 --reload

# Frontend
cd frontend
npm run dev
```

Or run `start.ps1` / `start.bat` (and `stop.ps1` / `stop.bat`).

### Linux / macOS

```bash
cd backend && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

cd frontend && npm ci && npm run dev
```

### Docker Compose

```bash
cp .env.production.example .env
# Fill in secrets and provider keys
docker compose up --build
```

## Key Environment Variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `ENVIRONMENT` | `development` | Set `production` to enforce strict startup checks |
| `USE_MOCK_DB` | `true` | Must be `false` in production |
| `MONGODB_URI` | `mongodb://localhost:27017` | MongoDB Atlas / self-hosted URI |
| `JWT_SECRET_KEY` | dev key | >= 32 chars random secret in production |
| `CORS_ORIGINS` | localhost origins | Explicit allowed frontend origins |
| `RATE_LIMIT_ENABLED` | `false` | Must be `true` in production |
| `AI_PROVIDER` | `zhipu` | `mistral`, `zhipu`, `gemini`, `ollama`, or `mock` |
| `ENABLE_LEGACY_SHORTCUTS` | `true` | Gates isolated legacy shortcuts in `legacy_shortcuts.py` |
| `ANALYSIS_MAX_CONCURRENCY` | `4` | Max concurrent background analysis runs |
| `ANALYSIS_TIMEOUT_SECONDS` | `180` | Per-run execution timeout |

## Verification Commands

```powershell
# Backend (run from repository root)
backend/.venv/Scripts/python.exe -m pytest backend/tests -q -p no:cacheprovider --ignore=backend/tests/test_accuracy_30.py --ignore=backend/tests/test_golden_evaluation.py

# Frontend
cd frontend; npx tsc --noEmit; npx eslint src; npm test; npx next build
```

> `test_accuracy_30.py` and `test_golden_evaluation.py` depend on experimental datasets under `data/benchmark/public/*` which remain on `test-raj` per `AGENTS.md`.

## Observability

- `GET /api/v1/health` — status, brand (`identity.py`) and whether the database is connected. Signed-in callers also get the database engine, active provider and `last_provider`.
- `GET /metrics` — Prometheus text counters for HTTP requests and analysis run/verification status.
- Every response includes an `X-Request-ID` header.

## Branch Policy (`AGENTS.md`)

- `main` is the protected production baseline (additive, verified `[CODE]` changes only).
- `test-raj` is experimental only and must never be merged wholesale into `main`.
- Commit tags: `[CODE]` (eligible for `main`), `[EXP-DATA]`, `[CHECKPOINT]`.
