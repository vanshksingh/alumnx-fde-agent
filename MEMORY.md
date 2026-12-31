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

## 5. Production Deployment, Live GPT-6 Luna & Performance Log
- **GitHub & Vercel Deployment (`eb86877`):**
  - Created public repo `https://github.com/vanshksingh/alumnx-fde-agent` and connected Vercel project `lightning-5328/alumnx-fde-agent` (`https://alumnx-fde-agent-ten.vercel.app`).
  - Provisioned Neon PostgreSQL (`alumnx-fde-db`, `sin1`, `free_v3`, `auth=false`), applied Alembic migration `0001_initial_schema` (11 tables + `pgvector` extension).
  - Set `"framework": null` in `vercel.json` and project settings so `frontend/dist` serves statically while `/api/*` routes to `api/index.py`.
  - Replaced `pymupdf` (v2.3 pulled in `onnxruntime`, causing a `708.78 MB` bundle > `500 MB` limit) and `numpy` with pure-Python `pypdf` and stdlib `array`/`math` in `requirements.txt`, `rag.py`, and `resume_parser.py`.
  - Added `.vercelignore` and kept `.gitignore` protecting `.env` while keeping `!.env.example` tracked.
- **Live OpenAI GPT-6 Luna Wiring & KB Ingestion (`94cf918`):**
  - Verified live `gpt-6-luna` (`reasoning.effort="none"`, `reasoning_tokens: 0`) and `text-embedding-3-small` (`dim=1536`) via OpenAI Responses API; added `OPENAI_API_KEY` to Vercel production env vars (never printed or committed).
  - Indexed all `52` KB chunks into Neon PostgreSQL using `openai:text-embedding-3-small` (`1536`-dim).
  - Fixed live OpenAI Responses API bug in `backend/app/services/providers/openai_provider.py`: ensured `"json"` appears in `input` items when `text.format: {"type": "json_object"}` is enabled.
  - Added optional `created_at` to `record_token_usage()` in `backend/app/database.py`.
  - Created `backend/scripts/build_guest_seed.py` and generated `backend/app/services/guest_seed_data.json` using live `gpt-6-luna`, Neon KB RAG, and read-only Alumnx Jobs MCP (`6` multi-turn conversations, `14` exchanges, `20,018` real tokens, `2,683` real cached input tokens, `$0.002701` actual USD cost, `5` MCP calls, `3` ranked live jobs: Think41, DataBeat, Heizen) spread across `6` distinct dates (`2026-12-25` to `2026-12-31`).
  - Verified live `/api/chat` on Vercel returns grounded GPT-6 Luna answers with `3` citations and exact `actual_cost_usd`.
- **Participant Guide Audit, Live Screenshots & README (`dfcec1b`):**
  - Audited live app visually via headless Chrome screenshots (`docs/screenshots/01-login.png`, `03-resume-jobs.png`, `04-analytics.png`, `05-analytics-dark.png`); zero console/page errors.
  - Batched `seed_guest.py` inserts (`4` flushes total instead of ~`70`), fixed stale `"Ollama"` labels in `App.tsx` and `AnalyticsDashboard.tsx`, and removed `min-w-[640px]` clipping on the Stage-wise Token Consumption table.
  - Rewrote `README.md` with live URL, GitHub URL, `Guest` / `Guest` login, 100-point rubric table, Alumnx Jobs MCP checklist (`post_job` blocked), and embedded UI screenshots.
- **Latency Optimization (`ca71211`):**
  - Co-located Vercel functions in **`sin1`** (`"regions": ["sin1"]` in `vercel.json`) to match Neon PostgreSQL (`sin1`).
  - Replaced `NullPool` with a warm serverless pool (`pool_size=2, max_overflow=2, pool_recycle=300`) in `backend/app/database.py`.
  - Added instant in-memory conversation cache (`detailCacheRef`) in `frontend/src/App.tsx`.
  - Measured live speedup: `/api/health` `2.48s -> 0.95s` (`2.6x`), `Guest / Guest` login `10.51s -> 0.50s` (`21x`), `/api/conversations` `4.40s -> 0.47s` (`9.4x`), `/api/conversations/{id}` `3.51s -> 0.24s` (`14.6x`, `0ms` cached in UI), `/api/analytics` `3.75s -> 0.20s` (`19x`).
- **Remaining User-Owned Submission Steps:**
  - Submit architecture visual (`docs/alumnx-poster.png` or `docs/alumnx-agent-flowchart.png`, optionally updating `"Planned"` copy) by **2 Jan 2027**.
  - Record 2 to 3 minute explanation video and submit live URL, `Guest`/`Guest`, GitHub URL, and video by **3 Jan 2027, 23:59:59 IST**.
  - Rotate the OpenAI API key pasted in chat after the challenge and update `OPENAI_API_KEY` in Vercel.
