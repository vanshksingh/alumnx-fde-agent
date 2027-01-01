# Alumnx AI Labs FDE Talent Hunt Agent

![FastAPI](https://img.shields.io/badge/FastAPI-005571?style=flat-square&logo=fastapi)
![React](https://img.shields.io/badge/React_18-20232A?style=flat-square&logo=react&logoColor=61DAFB)
![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?style=flat-square&logo=typescript&logoColor=white)
![Neon Postgres](https://img.shields.io/badge/Neon_PostgreSQL-pgvector-00E599?style=flat-square&logo=postgresql&logoColor=white)
![OpenAI](https://img.shields.io/badge/OpenAI-GPT--6_Luna-412991?style=flat-square&logo=openai&logoColor=white)
![Ollama](https://img.shields.io/badge/Local_Dev-Ollama-000000?style=flat-square)
![Vercel](https://img.shields.io/badge/Deployed_on-Vercel-000000?style=flat-square&logo=vercel)

A production-ready, WhatsApp-style conversational AI assistant built for the **Alumnx AI Labs FDE Talent Hunt**. It pairs grounded PDF RAG, in-chat PDF/Word resume analysis with live **Alumnx Jobs MCP** matching, and real-time token, cache, and sentiment analytics.

## Quick Access for Evaluators

| Resource | Details |
| --- | --- |
| **Live Application** | [https://alumnx-fde-agent-ten.vercel.app](https://alumnx-fde-agent-ten.vercel.app) |
| **Test Login** | Username: `Guest` / Password: `Guest` (or click **Continue as Guest**) |
| **GitHub Repository** | [https://github.com/vanshksingh/alumnx-fde-agent](https://github.com/vanshksingh/alumnx-fde-agent) |
| **Architecture Docs** | [ARCHITECTURE.md](./ARCHITECTURE.md) and visual diagrams in [`docs/`](./docs) |

> [!TIP]
> Logging in with `Guest` / `Guest` (or **Continue as Guest**) opens an isolated, private guest workspace pre-seeded with **6 real multi-turn GPT-6 Luna conversations**, a synthetic fresher resume (`0 yrs FT · 6 mo intern`), ranked live **Alumnx Jobs MCP** matches, and a **6-day live Analytics dashboard** (`20,018` real tokens, `$0.0027` actual USD cost, `14.5%` cache hit rate).

---

## Core Capabilities

1. **Grounded Knowledge-Base Agent (Scope 1)**
   - Hybrid vector + lexical retrieval over `Alumnx-AI-Labs-Overview.pdf` (`52` indexed chunks) with strict relevance gates, XML prompt-injection fencing, page-level citation validation, and deterministic out-of-KB refusal.
   - Multi-turn session memory with rolling summaries, SSE streaming, voice input (Web Speech API + VAD visualizer), and query/stage/conversation token and USD cost tracking.

2. **Resume Analysis & Live Alumnx Jobs Matching (Scope 2)**
   - Drag-and-drop `.pdf`, `.docx`, `.doc`, and `.txt` resume upload directly in chat with magic-byte / NUL-byte validation and serverless-safe in-memory parsing (`pypdf` / `python-docx`).
   - Deterministic + LLM profile structuring (`reconcile_experience`) that strictly separates **internship/academic months** from **full-time experience years** so fresher resumes are never misclassified as senior, plus SHA-256 profile caching on repeat uploads.
   - Direct backend integration with the **Alumnx Jobs MCP** server (`post_job` hard-blocked), combining multi-tool read-only discovery, deterministic fit scoring (matching required skills against both structured profile skills and raw `resume_text` so scores stay identical across fresh runs), LLM fit/gap explanations, and genuine `https://alumnx.com/jobs/...` apply links.

3. **Analytics Dashboard, Human Feedback & AI Sentiment (Scope 3)**
   - Tracks 6 question categories, per-stage token consumption, cached vs uncached input tokens, model/provider costs, MCP call counts, and multi-day token spend trends with interactive cross-filtering.
   - Collects explicit per-message user ratings (`Happy`, `Neutral`, `Not happy`) and clearly separates **`Human Provided`** ratings from **`AI Evaluated`** sentiment.
   - Privacy-safe chat deletion: hard-deletes messages, resumes, job recommendations, and summaries while preserving category, sentiment, feedback source, and token/cost audit logs for accurate analytics.

---

## Challenge Rubric Mapping (100 Points)

| Rubric Area | Points | Implementation Highlights |
| --- | --- | --- |
| **Working Product** | **30** | End-to-end Vercel (`sin1`) + Neon (`sin1`) deployment covering all 3 scopes with sub-500ms API latency, Day/Night WhatsApp UI, and zero-signup `Guest` / `Guest` evaluation. |
| **Answer & Job-Match Quality** | **25** | Independent RAG refusal gate (resume context never bypasses unrelated KB refusal), verified page citations, intern-vs-FT experience reconciliation, and hybrid deterministic + LLM job ranking. |
| **Technical Decisions** | **20** | Pluggable `LLMProvider` / `EmbeddingProvider` adapters (`openai`, `ollama`, `gemini`) with zero silent cross-provider fallbacks, cache-aware prompt prefixes, warm connection pooling, Alembic migrations, and automated tests. |
| **Architecture & Explanation** | **15** | Complete Mermaid diagrams in [ARCHITECTURE.md](./ARCHITECTURE.md) (system flow, sequence, RAG gate, prompt prefix layout, ER schema) plus submission flowcharts in [`docs/`](./docs). |
| **Cost & Security** | **10** | Dated pricing registry (`gpt-6-luna`, `ollama`, `gemini`) billing uncached, cached-read, cache-write, and output tokens accurately. Server-only `ALUMNX_MCP_URL` & API keys, Argon2id + `HttpOnly` sessions, CSRF checks, rate limiting, and `post_job` hard block. |

---

## System Architecture

```mermaid
flowchart LR
  U["User or Guest Evaluator"] --> SPA["WhatsApp-Style React UI"]
  SPA -->|"HttpOnly Cookie + SSE"| API["FastAPI Backend (Vercel sin1)"]
  API --> KB["Grounded Hybrid RAG (Overview PDF)"]
  API --> JOB["Resume Parser + Read-Only Alumnx MCP"]
  API --> ANA["Analytics, Sentiment & Cost Tracker"]
  KB --> LLM["OpenAI gpt-6-luna (Prod) | Ollama (Local) | Gemini"]
  JOB --> LLM
  API --> DB["Neon Postgres pgvector (Prod) | SQLite (Local)"]
```

- **Production Stack (Live):**
  - **Chat Model:** `AI_PROVIDER=openai` (`OPENAI_MODEL=gpt-6-luna`, `OPENAI_REASONING_EFFORT=none` via OpenAI Responses API)
  - **Embeddings:** `EMBEDDING_PROVIDER=openai` (`EMBEDDING_MODEL=text-embedding-3-small`, `1536`-dim, `52` KB chunks in Neon)
  - **Database:** Neon PostgreSQL (`alumnx-fde-db` co-located in `sin1` with `pgvector` and warm SQLAlchemy connection pooling)
  - **Jobs Integration:** Alumnx Jobs MCP over Streamable HTTP (JSON + SSE support, URL redaction, schema validation)
- **Local Development Stack:**
  - `AI_PROVIDER=ollama` (`qwen3.5:4b`), `EMBEDDING_PROVIDER=ollama` (`nomic-embed-text:latest`), local SQLite (`data/alumnx.db`).
- **Target Alumnx Gemini Stack (Zero Code Changes):**
  - `AI_PROVIDER=gemini` (`GEMINI_MODEL=gemini-3.1-flash-lite`) and `EMBEDDING_PROVIDER=gemini` (`GEMINI_EMBED_MODEL=gemini-embedding-001`) via the official `google-genai` SDK.
  - Because `text-embedding-3-small` (`1536`-dim) and `gemini-embedding-001` (`3072`-dim) use different vector spaces, switching embeddings requires running the one-time KB re-index command (`backend/.venv/bin/python -m backend.scripts.ingest_kb --force` or `POST /api/kb/reindex` as admin) to embed the `52` chunks into `pgvector` (~2s).

See [ARCHITECTURE.md](./ARCHITECTURE.md) for detailed sequence diagrams, RAG refusal gates, prompt prefix caching, and the 10-table ER diagram.

---

## Product Tour (Live UI Screenshots)

<table>
  <tr>
    <td width="50%" valign="top">
      <p align="center"><strong>Login & Frictionless Guest Entry</strong></p>
      <img src="./docs/screenshots/01-login.png" alt="Login and Guest Entry" width="100%" />
    </td>
    <td width="50%" valign="top">
      <p align="center"><strong>Multi-Turn Chat, Resume & Live MCP Jobs</strong></p>
      <img src="./docs/screenshots/03-resume-jobs.png" alt="Multi-Turn Chat and Job Recommendations" width="100%" />
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <p align="center"><strong>Analytics Dashboard (Light Mode)</strong></p>
      <img src="./docs/screenshots/04-analytics.png" alt="Analytics Dashboard Light Mode" width="100%" />
    </td>
    <td width="50%" valign="top">
      <p align="center"><strong>Analytics Dashboard (Dark Mode)</strong></p>
      <img src="./docs/screenshots/05-analytics-dark.png" alt="Analytics Dashboard Dark Mode" width="100%" />
    </td>
  </tr>
</table>

---

## Token Economics & Prompt Caching Benchmark

Reproduce the 11-scenario token and cost benchmark (`tiktoken` `cl100k_base`, `gpt-6-luna` standard tier):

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

- **LLM calls:** `33 -> 17` (**-48.5%** via deterministic greeting, intent, and clear-sentiment routing)
- **Total tokens:** `27,392 -> 9,941` (**-63.7%** via Jaccard chunk deduplication, 1,300-token RAG budget, and rolling summaries)
- **Cost (0% cache):** `$0.003662 -> $0.001583` (**-56.8%**)
- **Cost (80% cache hit, 5% write):** `$0.000984` (**-73.1%**, or **`$0.89` per 10,000 turns**)
- **Live API cache verification:** Real `gpt-6-luna` runs confirmed automatic prefix cache hits (`1,363 / 1,387` and `1,320 / 1,334` cached input tokens, cutting turn cost ~4x whenever prompt prefixes exceed OpenAI's 1,024-token threshold).

---

## Alumnx Jobs MCP Compliance Checklist

- [x] Connects directly from the FastAPI backend using `ALUMNX_MCP_URL` (server-side env var only; never exposed to the browser, logs, or Git).
- [x] Discovers tool schemas dynamically (`search_jobs_by_keyword`, `search_jobs_by_resume`, `match_jobs`, `get_recent_jobs`, `get_alumni_jobs`).
- [x] Hard-blocks `post_job` via both `BLOCKED_TOOLS` and an explicit read-only `ALLOWED_TOOLS` allowlist.
- [x] Renders genuine Alumnx portal apply URLs (`https://alumnx.com/jobs/...`) with fit scores, matched skills, and missing qualifications.

---

## Project Layout

```text
.
├── api/index.py                  # Vercel Python serverless entrypoint (FastAPI)
├── backend/
│   ├── alembic/                  # Reproducible schema & pgvector migrations
│   ├── app/
│   │   ├── main.py               # FastAPI routes, auth cookies, SSE streaming
│   │   ├── config.py             # Environment-driven multi-provider settings
│   │   ├── database.py           # SQLAlchemy 2.0 engine, warm pooling, token logger
│   │   ├── db_models.py          # 10 relational ORM models
│   │   └── services/
│   │       ├── providers/        # OpenAI (Responses API), Ollama, Gemini adapters
│   │       ├── rag.py            # Hybrid retrieval, refusal gate, citation validator
│   │       ├── resume_parser.py  # Magic-byte validation, pypdf/docx, intern vs FT split
│   │       ├── mcp_jobs.py       # Read-only Streamable HTTP MCP client & hybrid ranker
│   │       ├── analytics.py      # Scoped SQL analytics, sentiment & deterministic router
│   │       ├── pricing.py        # Dated model pricing registry & billable USD calculator
│   │       ├── auth.py           # Argon2id, HttpOnly sessions, CSRF & rate limiting
│   │       └── seed_guest.py     # Batched 6-day live GPT-6 Luna guest workspace seeder
│   ├── scripts/                  # ingest_kb.py, benchmark_tokens.py, build_guest_seed.py
│   └── tests/                    # Mocked & integration test suites
├── frontend/                     # React 18 + TypeScript + Tailwind + Vite WhatsApp UI
├── docs/                         # Architecture visuals & live UI screenshots
├── ARCHITECTURE.md               # Detailed Mermaid architecture & data-flow reference
└── vercel.json                   # Static SPA + sin1 Python function routing
```

---

## Local Development Setup

### 1. Configure Environment
Copy `.env.example` to `.env` (untracked) and set your personal `ALUMNX_MCP_URL`:

```bash
cp .env.example .env
```

### 2. Pull Local Ollama Models
```bash
ollama pull qwen3.5:4b
ollama pull nomic-embed-text:latest
```

### 3. Start Backend (`http://127.0.0.1:8000`)
```bash
python3 -m venv backend/.venv
backend/.venv/bin/pip install -r backend/requirements.txt
backend/.venv/bin/uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
```

### 4. Start Frontend (`http://127.0.0.1:5173`)
```bash
cd frontend
npm install
npm run dev
```
Open `http://127.0.0.1:5173` and sign in with `Guest` / `Guest` or click **Continue as Guest**.

### Database Migrations & KB Re-Indexing
```bash
# Run Alembic migrations (uses DATABASE_URL_UNPOOLED for Neon, or local SQLite when unset)
cd backend && .venv/bin/alembic upgrade head

# Explicit, repeatable Knowledge Base chunking & embedding ingestion
backend/.venv/bin/python -m backend.scripts.ingest_kb --force
```

---

## Verification

```bash
# Backend production-readiness & unit test suite (providers, auth isolation, RAG gates, MCP block, experience split)
backend/.venv/bin/pytest backend/tests/test_production_readiness.py -v

# Frontend TypeScript check, production Vite build, and Vitest component tests
cd frontend && npm run build && npx vitest run
```
