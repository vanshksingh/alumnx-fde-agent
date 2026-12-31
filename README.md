# Alumnx AI Labs FDE Talent Hunt Agent

A full-stack, WhatsApp-style AI assistant built for the **Alumnx AI Labs FDE Talent Hunt**, live on Vercel with **Neon PostgreSQL (`pgvector`)** and **OpenAI GPT-6 Luna (`reasoning.effort="none"`)** in production (plus **Ollama** for zero-cost local development).

- **Live App:** [https://alumnx-fde-agent-ten.vercel.app](https://alumnx-fde-agent-ten.vercel.app)
- **GitHub Repository:** [https://github.com/vanshksingh/alumnx-fde-agent](https://github.com/vanshksingh/alumnx-fde-agent)
- **Evaluator Test Login:** `Guest` / `Guest` (or click **Continue as Guest**)
  - Opens a private, isolated guest workspace pre-seeded with **6 real multi-turn GPT-6 Luna conversations**, a synthetic fresher resume (`0 yrs FT · 6 mo intern`), ranked live **Alumnx Jobs MCP** matches, and a **6-day live Analytics dashboard** (`20,018` real tokens, `$0.0027` actual cost, `14.5%` cache hit rate).
- **Demo Video (2 to 3 min):** _Add link before final submission._

## UI Screenshots

### Login & Evaluator Guest Entry
![Login Screen](./docs/screenshots/01-login.png)

### Multi-Turn Chat, Resume Analysis & Alumnx Job Recommendations
![Chat and Resume Job Recommendations](./docs/screenshots/03-resume-jobs.png)

### Analytics Dashboard (Light Mode)
![Analytics Dashboard Light](./docs/screenshots/04-analytics.png)

### Analytics Dashboard (Dark Mode)
![Analytics Dashboard Dark](./docs/screenshots/05-analytics-dark.png)

## Challenge Scope & Rubric Coverage

| Rubric Area | Points | How This Project Covers It |
| --- | --- | --- |
| **Working Product** | 30 | Live end-to-end Vercel + Neon deployment covering Scope 1 (KB chat, memory, tokens), Scope 2 (PDF/Word resume upload, MCP jobs), and Scope 3 (analytics, feedback, sentiment). Frictionless `Guest` / `Guest` and **Continue as Guest** access. |
| **Answer & Job-Match Quality** | 25 | Hybrid RAG over `Alumnx-AI-Labs-Overview.pdf` with strict relevance gates, page-level citation validation, and out-of-KB refusal. Resume parser separates **intern vs full-time experience** (`reconcile_experience`). Multi-tool read-only MCP discovery + deterministic fit scoring + LLM gap explanations. |
| **Technical Decisions** | 20 | Clean multi-provider adapter (`ollama` / `openai` / `gemini`) with independent embedding provider and zero silent cross-provider fallbacks. Cache-aware prompt prefix layout, batched DB seeding, Alembic migrations on Neon `pgvector`, automated backend + frontend tests. |
| **Architecture, Video & Explanation** | 15 | Full Mermaid diagrams in [ARCHITECTURE.md](./ARCHITECTURE.md) (flowchart, sequence, RAG gate, prompt prefix, ER diagram) plus visual diagrams in [`docs/`](./docs). |
| **Cost & Security** | 10 | Query, stage, and conversation token + USD cost tracking using real provider metadata (`cached_tokens`, `cache_write_tokens`, `reasoning_tokens`). `ALUMNX_MCP_URL` and API keys stay strictly server-side. MCP `post_job` is hard-blocked (`BLOCKED_TOOLS` + read-only `ALLOWED_TOOLS`). Resumes are magic-byte validated, parsed in-memory, and never logged raw. |

## How It Works

```mermaid
flowchart LR
  U["User or Guest Evaluator"] --> SPA["WhatsApp-Style React UI"]
  SPA -->|"Auth Cookie + SSE"| API["FastAPI Backend (Vercel)"]
  API --> KB["Grounded Hybrid RAG (Overview PDF)"]
  API --> JOB["Resume Parser + Read-Only Alumnx MCP"]
  API --> ANA["Analytics, Sentiment & Token Tracker"]
  KB --> LLM["OpenAI gpt-6-luna (Prod) | Ollama (Local) | Gemini"]
  JOB --> LLM
  API --> DB["Neon Postgres pgvector (Prod) | SQLite (Local)"]
```

## Architecture & Providers

- **Production (Live):**
  - `AI_PROVIDER=openai` (`OPENAI_MODEL=gpt-6-luna`, `OPENAI_REASONING_EFFORT=none` via OpenAI Responses API)
  - `EMBEDDING_PROVIDER=openai` (`EMBEDDING_MODEL=text-embedding-3-small`, `1536`-dim, `52` KB chunks indexed in Neon)
  - **Database:** Neon PostgreSQL (`alumnx-fde-db`, `sin1`, `pgvector` enabled, Alembic migration `0001_initial_schema`)
  - **External Integration:** Alumnx Jobs MCP (read-only Streamable HTTP)
- **Local Development Defaults:**
  - `AI_PROVIDER=ollama` (`qwen3.5:4b`), `EMBEDDING_PROVIDER=ollama` (`nomic-embed-text:latest`), local SQLite (`data/alumnx.db`).
- **Gemini Option:**
  - `AI_PROVIDER=gemini` (`gemini-3.8-flash` / `gemini-4-hydrogen`), `EMBEDDING_PROVIDER=gemini` (`gemini-embedding-2`) supported through the same adapter interface.
- **Authentication & Isolation:**
  - Argon2id password hashing and opaque server-stored sessions (`HttpOnly`, `SameSite=Lax`, `Secure` in prod).
  - Public registration strictly assigns `role="user"` (never `admin`). Guests and standard users view live analytics scoped to their own workspace; `admin` accounts view global analytics across all users.

See [ARCHITECTURE.md](./ARCHITECTURE.md) for sequence diagrams, RAG refusal gates, prompt caching layout, and database ER diagrams.

## Alumnx Jobs MCP Checklist

- Connected from this agent backend directly using `ALUMNX_MCP_URL` (server-side env var only, never exposed to frontend or committed to Git).
- Uses read-only tools (`search_jobs_by_keyword`, `search_jobs_by_resume`, `match_jobs`, `get_recent_jobs`, `get_alumni_jobs`) with live schema discovery.
- `post_job` is hard-blocked in code via both `BLOCKED_TOOLS` and an explicit `ALLOWED_TOOLS` allowlist.
- Displays genuine portal links (`https://alumnx.com/jobs/...`) with deterministic fit scores, strengths, and missing qualifications.

## Local Development Setup

### 1. Environment Variables
Copy `.env.example` to `.env` (keep `.env` private and untracked) and set `ALUMNX_MCP_URL`:

```bash
cp .env.example .env
```

### 2. Ollama Models (Local Mode)
```bash
ollama pull qwen3.5:4b
ollama pull nomic-embed-text:latest
```

### 3. Backend
```bash
python3 -m venv backend/.venv
backend/.venv/bin/pip install -r backend/requirements.txt
backend/.venv/bin/uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

### 4. Frontend
```bash
cd frontend
npm install
npm run dev
```
Open `http://127.0.0.1:5173`. Log in with `Guest` / `Guest` or click **Continue as Guest**.

## Database Migrations & KB Ingestion

```bash
# Run Alembic migrations (uses DATABASE_URL_UNPOOLED when set, else local SQLite)
cd backend && .venv/bin/alembic upgrade head

# Explicit, repeatable Knowledge Base ingestion
backend/.venv/bin/python -m backend.scripts.ingest_kb --force
```

## Token & Cost Benchmark

Run the reproducible benchmark comparing baseline vs optimized prompts, deterministic routing, deduplicated RAG budgets, and GPT-6 Luna cache hit economics:

```bash
backend/.venv/bin/python -m backend.scripts.benchmark_tokens
```

```mermaid
xychart-beta
  title "Estimated USD Cost per 10,000 Turns (gpt-6-luna)"
  x-axis ["Baseline (0% cache)", "Optimized (0% cache)", "Optimized (80% hit)"]
  y-axis "USD" 0 --> 3.6
  bar [3.33, 1.44, 0.89]
```

Summary (11 representative scenarios, `gpt-6-luna` standard tier, `tiktoken` cl100k_base):
- **LLM calls:** 33 -> 17 (**-48.5%**)
- **Total tokens:** 27,392 -> 9,941 (**-63.7%**)
- **Cost (0% cache):** `$0.003662` -> `$0.001583` (**-56.8%**)
- **Cost (80% cache hit, 5% write):** `$0.000984` (**-73.1%**)
- **Per 10,000 turns:** `$3.33` baseline -> `$1.44` optimized (0% cache) -> `$0.89` optimized (80% cache)
- **Live confirmation:** Real `gpt-6-luna` API runs during guest seed generation confirmed automatic prefix cache hits (`1,363/1,387` and `1,320/1,334` cached input tokens, cutting turn cost ~4x when longer prefixes hit the 1,024-token threshold).

## Verification

```bash
# Backend unit + production readiness tests
backend/.venv/bin/pytest backend/tests/test_production_readiness.py -v

# Frontend production build + unit tests
cd frontend && npm run build && npx vitest run
```
