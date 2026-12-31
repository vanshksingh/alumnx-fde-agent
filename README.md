# Alumnx AI Labs FDE Talent Hunt Agent

A full-stack, WhatsApp-style AI assistant built for the **Alumnx AI Labs FDE Talent Hunt**, covering all three mandatory challenge scopes:

- **Live Deployment:** [https://alumnx-fde-agent-ten.vercel.app](https://alumnx-fde-agent-ten.vercel.app)
- **GitHub Repository:** [https://github.com/vanshksingh/alumnx-fde-agent](https://github.com/vanshksingh/alumnx-fde-agent)
- **Evaluator Login:** `Guest` / `Guest` (or click **Continue as Guest** to open an isolated workspace pre-seeded with 5 realistic conversations, a sample resume, ranked jobs, and live scoped analytics)

1. **Knowledge-Based Conversational Agent:** PDF RAG with page-level citations, grounded refusal, multi-turn conversation memory with rolling summaries, SSE streaming, and query/stage/conversation token + cost tracking.
2. **Resume Analysis & Job Recommendations:** PDF/Word (`.pdf`, `.docx`, `.doc`) upload directly in chat with magic-byte validation, in-memory text extraction (`pypdf` / `python-docx`), separate intern vs full-time experience extraction, multi-tool read-only **Alumnx Jobs MCP** discovery (`post_job` hard-blocked), deterministic hybrid ranking, strengths & skill-gap explanations, and genuine `https://alumnx.com/jobs/...` links.
3. **Analytics Dashboard, Feedback & Sentiment:** Question categorization, separate `Human Provided` vs `AI Evaluated` sentiment, cache/provider/model token & cost breakdowns, live scoped analytics for `guest`/`user` accounts, and global analytics for `admin`.

## How It Works

```mermaid
flowchart LR
  U["User or Guest Evaluator"] --> SPA["WhatsApp-Style React UI"]
  SPA -->|"Auth Cookie + SSE"| API["FastAPI Backend"]
  API --> KB["Grounded Hybrid RAG (Overview PDF)"]
  API --> JOB["Resume Parser + Read-Only Alumnx MCP"]
  API --> ANA["Analytics, Sentiment & Token Tracker"]
  KB --> LLM["Ollama (Local) | OpenAI gpt-6-luna (Prod) | Gemini"]
  JOB --> LLM
  API --> DB["SQLite (Local) | Neon Postgres pgvector (Prod)"]
```

## Architecture & Providers

- **Local Development Defaults:** `AI_PROVIDER=ollama` (`qwen3.5:4b`), `EMBEDDING_PROVIDER=ollama` (`nomic-embed-text:latest`), local SQLite.
- **Production Ready (Vercel + Neon):**
  - `AI_PROVIDER=openai` (`OPENAI_MODEL=gpt-6-luna`, `OPENAI_REASONING_EFFORT=none` via Responses API) or `AI_PROVIDER=gemini` (`gemini-3.8-flash` / `gemini-4-hydrogen` via Google GenAI SDK).
  - Independent `EMBEDDING_PROVIDER` (`openai` `text-embedding-3-small`, `gemini` `gemini-embedding-2`, or `ollama`).
  - Zero silent cross-provider fallbacks: if the configured provider is unavailable or missing a key, the API returns a clear `503`.
  - **Database:** SQLAlchemy 2.0 + Alembic migrations supporting **Neon PostgreSQL (`pgvector`)** via `DATABASE_URL` (pooled) and `DATABASE_URL_UNPOOLED` (migrations), with SQLite used locally when `DATABASE_URL` is unset.
- **Authentication & Isolation:**
  - Argon2id password hashing and opaque server-stored sessions (`HttpOnly`, `SameSite=Lax`, `Secure` in prod).
  - One-click **Continue as Guest** creates an isolated session with expiry and rate limits so judges can test immediately.
  - Public registration strictly assigns `role="user"` (never `admin`). Guests and standard users view live analytics scoped to their own workspace; `admin` accounts view global analytics across all users.
- **Security (PDF Rules):**
  - `ALUMNX_MCP_URL` stays strictly server-side in `.env` / Vercel env vars and is redacted from errors/logs.
  - MCP `post_job` is hard-blocked via both `BLOCKED_TOOLS` and an explicit read-only `ALLOWED_TOOLS` allowlist.
  - Resumes are signature-validated, never logged raw, and deleted from disk when a conversation is deleted.

See [ARCHITECTURE.md](./ARCHITECTURE.md) for sequence diagrams, RAG refusal gates, prompt caching layout, and database ER diagrams.

## Local Development Setup

### 1. Environment Variables
Copy `.env.example` to `.env` (keep `.env` private and untracked) and set `ALUMNX_MCP_URL`:

```bash
cp .env.example .env
```

### 2. Ollama Models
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
Open `http://127.0.0.1:5173`. Click **Continue as Guest** to start immediately or create an account to persist conversations across sessions.

## Database Migrations & KB Ingestion (Neon / SQLite)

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
- Note: Our concise static RAG system prompt is 279 tokens (honestly below OpenAI's 1,024-token prefix caching minimum; we do not pad prompts artificially). Automatic prefix caching activates when longer history/context pushes the prefix above 1,024 tokens.

## Vercel + Neon Deployment Status

- **Vercel Project:** `lightning-5328/alumnx-fde-agent` (`https://alumnx-fde-agent-ten.vercel.app`)
- **Neon PostgreSQL:** `alumnx-fde-db` (`sin1`, `pgvector` enabled, Alembic migration `0001_initial_schema` applied)
- **Configured Prod Env Vars:** `APP_ENV=production`, `AI_PROVIDER=openai`, `OPENAI_MODEL=gpt-6-luna`, `OPENAI_REASONING_EFFORT=none`, `EMBEDDING_PROVIDER=openai`, `EMBEDDING_MODEL=text-embedding-3-small`, `SECURE_COOKIES=true`, `AUTO_INDEX_KB_ON_STARTUP=false`, `REQUIRE_MCP_CONSENT=false`, `ALUMNX_MCP_URL`, plus Neon `DATABASE_URL` / `DATABASE_URL_UNPOOLED`.
- **Remaining before live LLM chat:**
  1. Add `OPENAI_API_KEY` (or switch `AI_PROVIDER`/`EMBEDDING_PROVIDER` to `gemini` and add `GEMINI_API_KEY`) in Vercel Environment Variables and redeploy.
  2. Run KB ingestion against Neon with the production embedding provider: `DATABASE_URL=... EMBEDDING_PROVIDER=openai OPENAI_API_KEY=... backend/.venv/bin/python -m backend.scripts.ingest_kb --force`.
  3. Optionally set `ADMIN_EMAIL` / `ADMIN_PASSWORD` in Vercel if you want a seeded global admin account.

## Verification

```bash
# Backend unit + integration tests
backend/.venv/bin/pytest -v

# Frontend production build + unit tests
cd frontend && npm run build && npx vitest run
```
