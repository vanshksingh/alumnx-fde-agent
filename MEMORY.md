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

## 3. Post-v2.0 Polish & Fixes
- **Intern vs Full-Time Experience Separation (`services/resume_parser.py`, `services/mcp_jobs.py`, `MessageBubble.tsx`):**
  - Added `full_time_experience_years`, `internship_months`, `has_only_internship_experience`, and `experience_roles` with deterministic `reconcile_experience()` so intern/trainee/club roles never inflate full-time years or job match scores.
  - Hardened regex fallback to ignore intern/degree/university contexts.
  - Displays e.g. `0 yrs FT · 6 mo intern · fresher` in resume profile pills and job-match notes.
- **Inline Outgoing Timestamps & UTC Fix (`frontend/src/components/MessageBubble.tsx`):**
  - Moved outgoing message timestamps + double-check ticks inline on the same bottom baseline as the message text.
  - Normalized naive UTC ISO strings from SQLite (appending `Z`) in `formatTime()` so local times display accurately.
- **Favicon & Visual Architecture Assets (`frontend/public/favicon.svg`, `docs/`):**
  - Added the Alumnx `A` SVG emblem as `favicon.svg` + `#075E54` `theme-color`.
  - Added `docs/alumnx-poster.png` (clean 5-second overview for 2 Jan form), `docs/alumnx-agent-flowchart.png`, and `docs/alumnx-full-readable.png/.html`.
- **Guest / Guest Test Login & Live Scoped Analytics (`services/seed_guest.py`, `services/analytics.py`, `main.py`, `AuthScreen.tsx`, `App.tsx`):**
  - Enabled evaluator login with **`Guest` / `Guest`** (plus 1-click **Continue as Guest**).
  - Seeds every new isolated guest session with 5 realistic fictional conversations (fees, synthetic resume `Aarav_Nair_Demo_Resume.pdf` with 3 ranked roles, Talent Hunt deadline, off-topic refusal, job guarantee policy), mixed `Human Provided` vs `AI Evaluated` sentiment, and token logs.
  - Updated `/api/analytics` to return **live SQL-aggregated analytics** scoped strictly to the current user's workspace for `guest`/`user` roles (global across all users for `admin`).

## 4. Verification Log
- **Backend pytest (`19` tests):** `test_production_readiness.py` (`10/10 passed in 0.68s`, including intern-vs-FT reconciliation, `Guest`/`Guest` login, 5 seeded chats, live scoped analytics, and `404` cross-user isolation). Previous full-suite run verified live Ollama & MCP flows green.
- **Frontend:** `npm run build` passed in `580ms` (`dist/favicon.svg` emitted); `npx vitest run` passed `2/2` (`AuthScreen`, `TokenModal`).
- **Migrations:** Alembic `upgrade head` -> `downgrade base` -> `upgrade head` passed; local `data/alumnx.v1.bak.db` backed up and fresh v2 DB migrated (`52` KB chunks indexed).
- **Live Server:** FastAPI v2 (`:8000`) and Vite (`:5173`) healthy (`status: "ok"`, `ready: true`, `mcp_configured: true`, `require_mcp_consent: false`).
- **Git Commits:** `e75d1a5` (v2.0 upgrade) -> `0810439` (intern vs FT, inline UTC timestamps, `docs/` visuals) -> `250abbe` (favicon, `Guest`/`Guest` seeded workspace, live scoped analytics).
