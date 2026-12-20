# Universal AI Analyst

An enterprise-grade, policy-aware internal AI Data Analyst with a deterministic calculation engine and MongoDB Atlas tenancy isolation.

---

## 🌟 Key Features

1. **Non-LLM Mental Arithmetic (Deterministic Computation)**:
   - Does **not** trust LLMs to calculate sums, counts, averages, or medians from text.
   - Converts user intent into structured, declarative `AnalysisPlan` ASTs.
   - Compiles AST plans into parameterized SQL queries executed inside isolated **DuckDB** memory sessions.

2. **Server-Side Data Profiling**:
   - Ingests CSV and Excel (`.xlsx`, `.xls`) files.
   - Extracts schema profiles (column types, null counts, unique counts, distributions) without saturating LLM context windows with raw rows.

3. **Multi-File Join & Analysis**:
   - Supports cross-file analysis with automated schema relationship detection and candidate join key matching.

4. **Company Rule Book & Policy Evaluation**:
   - Stores versioned company policies (`policy_code`, `version`, `effective_from`, `rules`).
   - Evaluates datasets deterministically against machine-readable policy rules.
   - Returns row-level evidence with exact source row indices, policy sections, and violation details.

5. **Tenancy & RBAC Isolation**:
   - Role-Based Access Control (`employee`, `unit_admin`, `super_admin`, `tech_admin`).
   - Server-enforced data isolation by `unit_id` and `user_id`.

6. **Auditability & Provenance**:
   - Logs every critical security and analytical event to MongoDB Atlas `audit_events`.
   - Records provenance metadata: source files, sheet names, row indices, execution latency, and SHA-256 query/result hashes.

7. **Live Working Sheet**:
   - While an answer is being worked out, the chat lists each real step (reading the question, opening the data, planning, running the query, checking, writing) with its detail and time taken.
   - Steps arrive over authenticated Server-Sent Events. Refreshing the page rejoins a run in progress, and Stop really stops it.

8. **Checked Answers**:
   - A result is marked "Checked" only when the query ran cleanly and covers every column the question names.
   - Each answer carries its chart, rows, SQL, checks and source file, and can be downloaded as CSV.

9. **Workspace**:
   - Search (Ctrl K), rename and delete chats, drag-and-drop upload, column details, policy checks on any file, follow-up suggestions, feedback, chat export, light and dark themes, and a mobile layout.

---

## 📁 Repository Structure

```
SHAKTI-AI/
├── backend/             # FastAPI, Python 3.12+, Motor/PyMongo, DuckDB, Polars
│   ├── app/
│   │   ├── api/v1/      # REST API endpoints & SSE streaming
│   │   ├── auth/        # RBAC, JWT, Password hashing
│   │   ├── core/        # Config, logging, exceptions
│   │   ├── db/          # Mongo client & repositories
│   │   ├── models/      # MongoDB document domain models
│   │   ├── schemas/     # Pydantic v2 schemas
│   │   ├── ai/          # Orchestrator, providers, planner, explainer
│   │   ├── analysis/    # Profiler, query compiler, DuckDB engine
│   │   ├── policies/    # Policy ingestion, versioning, evaluation
│   │   ├── storage/     # Storage engine
│   │   └── audit/       # Security & analytical audit logging
│   └── tests/           # Comprehensive Pytest test suite
│
├── frontend/            # Next.js 16, TypeScript, Tailwind CSS
│   ├── src/
│   │   ├── app/         # App router (login, chat, files, policies, account)
│   │   ├── components/  # Chat, working sheet, charts, tables, navigation
│   │   └── lib/         # API client, live stream, charts, formatting
│
├── data/
│   ├── samples/             # Sample datasets (incidents.csv, email_logs.csv, departments.csv)
│   └── uploads/             # Storage for uploaded datasets
├── packages/
│   └── contracts/           # Shared API contracts & JSON schemas
├── .env.example
└── README.md
```

---

## 🚀 Quickstart Guide

### 1. Backend Setup
```bash
cd backend

# Create virtualenv and install dependencies
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt

# Start backend server
.venv\Scripts\python.exe -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```
API Documentation & Interactive Swagger UI: `http://localhost:8000/docs`

### 2. Frontend Setup
```bash
cd frontend

# Install dependencies
npm install

# Start development server
npm run dev
```
Access the application at `http://localhost:3000`

### 3. First Accounts
Set these in `backend/.env` before the first start:
- `SEED_ADMIN_EMAIL` and `SEED_ADMIN_PASSWORD` create the first `super_admin`.
- `SEED_TECH_ADMIN_EMAIL` and `SEED_TECH_ADMIN_PASSWORD` (12 characters or more) create the first `tech_admin`, the only role that can change roles and units. Do this under **Account and settings > People**.

Everyone who registers starts as an `employee` in `default_unit`.

---

## 🧪 Running Tests

### Backend Test Suite
```bash
backend/.venv/Scripts/python.exe -m pytest backend/tests -v
```
Run it from the repository root. `test_accuracy_30.py` and `test_golden_evaluation.py` also need `pandas`, which is not in `requirements.txt`.

The unit, integration, and end-to-end tests verify:
- Authentication, JWT, and password hashing
- Storage security and path sanitization
- CSV/Excel schema profiling
- Declarative AST planning and semantic validation
- Query compiler & parameterized DuckDB execution
- Multi-file joins
- Policy evaluation & row violation evidence
- Full end-to-end analyst pipeline
- Live progress, stopping, and who may open whose runs and files
- Answers that cover every column the question names

### Frontend Checks
```bash
cd frontend
npm test
npm run typecheck
npm run lint
npm run build
```
