# Project Memory & Build Log

## Evolution Timeline

```mermaid
flowchart LR
  M1["v1.0 Build (Ollama RAG, MCP Jobs, WhatsApp UI, Analytics)"]
  M2["40-Flow Eval (20 Real + 20 Adversarial Fixes)"]
  M3["Deep Audit Pass (Dark Mode, PII Cleanup, UX Polish)"]
  M4["v2.0 Prod-Ready (Providers, Neon/Alembic, Auth, Caching, SSE)"]

  M1 --> M2 --> M3 --> M4
```

## 1. Environment & Constraints
- **Workspace:** `/Users/vks/Desktop/FDE TRAIL`
- **Source Documents (both read fully):**
  - `Alumnx AI FDE Talent Hunt Participant Guide.pdf` (12 pages, source of truth; no resume consent checkbox required)
  - `Alumnx-AI-Labs-Overview.pdf` (17 pages, knowledge base source)
- **Local Dev Defaults:**
  - `AI_PROVIDER=ollama` (`qwen3.5:4b`, `think: false`), `EMBEDDING_PROVIDER=ollama` (`nomic-embed-text:latest`), local SQLite.
  - Zero silent cross-provider fallbacks; HTTP `503` if configured provider is unavailable.
- **Production Options (Vercel + Neon):**
  - OpenAI (`gpt-6-luna` via Responses API, `reasoning={"effort": "none"}`) or Google Gemini (`google-genai`, model-aware implicit vs explicit caching).
  - Independent `EMBEDDING_PROVIDER` (`openai`, `gemini`, `ollama`).
- **Alumnx Jobs MCP:**
  - Personal URL stays server-side in `.env` (`ALUMNX_MCP_URL`, gitignored, redacted from errors/logs).
  - Read-only allowlist (`search_jobs_by_resume`, `match_jobs`, `search_jobs_by_keyword`, `get_recent_jobs`, `get_alumni_jobs`); `post_job` hard-blocked.

## 2. v2.0 Production-Readiness Upgrades
- **Provider & Pricing Layer (`backend/app/services/providers/`, `pricing.py`):**
  - Abstract `LLMProvider` and `EmbeddingProvider` with streaming, structured JSON, and real cache/reasoning usage parsing.
  - Dated pricing registry tracking uncached input, cached input read, cache write surcharge, output, and embeddings separately.
- **Database & Migrations (`db_models.py`, `database.py`, `backend/alembic/`):**
  - SQLAlchemy 2.0 ORM supporting Neon PostgreSQL (`pgvector`, `NullPool` on serverless) and local SQLite.
  - Verified Alembic `0001_initial_schema` `upgrade` -> `downgrade` -> `upgrade` cycle.
  - Explicit KB ingestion script `backend/scripts/ingest_kb.py`.
  - Fixed SQLAlchemy `autoflush=False` token aggregation bug by flushing inside `record_token_usage()`.
- **Auth & Security (`services/auth.py`):**
  - Argon2id password hashing, opaque hashed DB sessions in `HttpOnly` cookies, CSRF Origin check, DB-backed rate limiter, optional env-seeded admin.
  - Frictionless **Continue as Guest** for evaluators; user ownership checks on all endpoints.
  - Admin-only live `/api/analytics` (`403` for non-admin); clearly labeled synthetic `/api/analytics/demo`.
- **Grounded RAG & Optimization (`services/rag.py`, `services/analytics.py`, `scripts/benchmark_tokens.py`):**
  - Fixed refusal bypass bug where uploaded resume context skipped low-relevance refusal on unrelated questions.
  - Added Jaccard deduplication, 1,300-token context budget, XML prompt-injection fencing, fabricated citation rejection, and compact rolling `conversation_summaries`.
  - Deterministic-first routing + zero-token greetings/keyword summaries cut LLM calls by **48.5%** (33 -> 17), tokens by **63.7%**, and `gpt-6-luna` cost per 10k turns from **`$3.33`** to **`$1.44`** (0% cache) / **`$0.89`** (80% cache).
  - Concise static RAG prefix measures **279 tokens** (honestly below OpenAI's 1,024-token caching minimum without artificial padding).
- **MCP & Resume Hardening (`services/mcp_jobs.py`, `services/resume_parser.py`):**
  - Streamable HTTP (`application/json` + `text/event-stream`), `structuredContent`, live `inputSchema` validation, retries, secret redaction, deterministic ranking with LLM explanations.
  - Magic-byte file signature checks (`.pdf`, `.docx`, `.doc`) and in-memory serverless-safe extraction.
- **Vercel & Frontend (`api/index.py`, `vercel.json`, `frontend/src/`):**
  - Added `AuthScreen.tsx`, SSE streaming chat client, `VITE_API_BASE_URL`, Demo Data banner, Provider/Model/Cache table in `AnalyticsDashboard.tsx`, cache hit rate in `TokenModal.tsx`.
  - Preserved all WhatsApp UX conventions (no outgoing user PFP, upright glyphs, inline grey equalizer + red stop button, locked outer viewport scroll, no blocking resume consent checkbox, zero em dashes).

## 3. Verification Log
- **Backend pytest (`18` tests):** All green across live Ollama/MCP and mocked OpenAI/Gemini (`test_rag_and_kb.py` + `test_production_readiness.py` re-verified `11/11 passed in 26.38s` after `session.flush()` fix).
- **Frontend:** `npm run build` passed in `602ms`; `npx vitest run` passed `2/2` (`AuthScreen`, `TokenModal`).
- **Migrations:** Alembic `upgrade head` -> `downgrade base` -> `upgrade head` passed; local `data/alumnx.v1.bak.db` backed up and fresh v2 DB migrated (`52` KB chunks indexed).
- **Live Server:** FastAPI v2 (`:8000`) and Vite (`:5173`) healthy (`status: "ok"`, `ready: true`, `mcp_configured: true`, `require_mcp_consent: false`).
