<div align="center">

# Alumnx AI Labs · FDE Talent Hunt Agent

**Grounded PDF RAG, in-chat resume-to-job matching over Alumnx MCP, and live token/cost analytics — in a WhatsApp-style web app.**

[![Live Demo](https://img.shields.io/badge/Live_Demo-alumnx--fde--agent--ten.vercel.app-00A884?style=flat-square&logo=vercel&logoColor=white)](https://alumnx-fde-agent-ten.vercel.app)
[![FastAPI](https://img.shields.io/badge/FastAPI-Python_3.10-005571?style=flat-square&logo=fastapi&logoColor=white)](backend/app/main.py)
[![React](https://img.shields.io/badge/React_18-TypeScript_·_Tailwind_v4-20232A?style=flat-square&logo=react&logoColor=61DAFB)](frontend)
[![Neon Postgres](https://img.shields.io/badge/Neon_PostgreSQL-pgvector-00E599?style=flat-square&logo=postgresql&logoColor=black)](backend/alembic)
[![OpenAI](https://img.shields.io/badge/OpenAI-gpt--6--luna-412991?style=flat-square&logo=openai&logoColor=white)](backend/app/services/providers)
[![MCP](https://img.shields.io/badge/Alumnx_MCP-Read--Only_·_post__job_Blocked-10B981?style=flat-square)](#alumnx-jobs-mcp-compliance)
[![Tests](https://img.shields.io/badge/Tests-14_Backend_·_2_Frontend_Passing-10B981?style=flat-square)](#verification)

<img src="./frontend/public/og-image.png" alt="Alumnx AI Labs FDE Talent Hunt Assistant" width="100%" />

[Live App](https://alumnx-fde-agent-ten.vercel.app) · [Screenshots](#product-tour) · [Evaluator Access](#evaluator-access) · [Architecture](#system-architecture) · [Token Economics](#token-economics--prompt-caching) · [Security & Limits](#security-rate-limits--budget-guardrails) · [Local Setup](#local-development)

</div>

---

Ask anything about **Alumnx AI Labs** programs, fees, curriculum, or founder **Vijender Pochampally** — or drop a `.pdf`, `.docx`, `.doc`, or `.txt` resume straight into chat to get skill-ranked job recommendations directly from **Alumnx Jobs MCP**, complete with live token, prompt-cache, and sentiment analytics.

> **Every guardrail — grounded KB refusal, intern-vs-full-time experience separation, read-only MCP enforcement, and daily spend caps — is enforced in backend code, never left to the prompt.** **[Try it live →](https://alumnx-fde-agent-ten.vercel.app)**

### How It Works

- **Grounded Hybrid RAG (`backend/app/services/rag.py`):** Hybrid vector + lexical retrieval over `Alumnx-AI-Labs-Overview.pdf` (`52` indexed chunks) with strict relevance gates, XML prompt-injection fencing, page-level citation validation, and deterministic out-of-KB refusal.
- **Resume & Read-Only MCP Matcher (`resume_parser.py` + `mcp_jobs.py`):** Magic-byte validation and in-memory parsing (`pypdf` / `python-docx`), deterministic `reconcile_experience` (separating internship months from full-time years), SHA-256 profile caching, and hybrid fit ranking against live Alumnx Jobs (`post_job` hard-blocked).
- **Analytics & Cost Ledger (`analytics.py` + `pricing.py`):** Tracks 6 question categories, per-stage token consumption, cached vs uncached input tokens, model/provider USD costs, MCP call counts, and `Human Provided` vs `AI Evaluated` sentiment with interactive cross-filtering.
- **WhatsApp-Style React UI (`frontend/`):** Instant 0ms HTML boot splash, SSE streaming, voice dictation (Web Speech API + VAD visualizer), idle + hover chat prefetching, Day/Night mode, mobile-safe responsive layouts, and Open Graph link previews for iMessage/WhatsApp/Slack.

---

## Evaluator Access

| Resource | Details |
| --- | --- |
| **Live Application** | [https://alumnx-fde-agent-ten.vercel.app](https://alumnx-fde-agent-ten.vercel.app) |
| **Test Login** | Username: `Guest` / Password: `Guest` (or click **Continue as Guest**) |
| **GitHub Repository** | [https://github.com/vanshksingh/alumnx-fde-agent](https://github.com/vanshksingh/alumnx-fde-agent) |
| **Architecture Deep Dive** | [ARCHITECTURE.md](./ARCHITECTURE.md) and visual diagrams in [`docs/`](./docs) |

> [!TIP]
> Logging in with `Guest` / `Guest` (or **Continue as Guest**) opens an isolated, private workspace pre-seeded with **6 real multi-turn GPT-6 Luna conversations**, a synthetic fresher resume (`0 yrs FT · 6 mo intern`), ranked live **Alumnx Jobs MCP** matches, and a **6-day live Analytics dashboard** (`20,018` real tokens, `$0.0027` actual USD cost, `14.5%` cache hit rate).

---

## Product Tour

| Login & Frictionless Guest Entry | Multi-Turn Chat, Resume & Live MCP Jobs |
| :---: | :---: |
| <img src="./docs/screenshots/01-login.png" alt="Login and Guest Entry" width="100%" /> | <img src="./docs/screenshots/03-resume-jobs.png" alt="Multi-Turn Chat and Job Recommendations" width="100%" /> |
| *Zero-signup guest entry or account sign-in with Day/Night toggle.* | *Grounded answers with citations, resume analysis, and live Alumnx Jobs apply links.* |

| Analytics Dashboard (Light Mode) | Analytics Dashboard (Dark Mode) |
| :---: | :---: |
| <img src="./docs/screenshots/04-analytics.png" alt="Analytics Dashboard Light Mode" width="100%" /> | <img src="./docs/screenshots/05-analytics-dark.png" alt="Analytics Dashboard Dark Mode" width="100%" /> |
| *Cross-filterable question types, sentiment donut, feedback source split, and token trends.* | *Full dark theme with cache-hit economics, stage breakdown, and privacy-safe deletion logs.* |

---

## Challenge Rubric Mapping (100 Points)

| Rubric Area | Points | What's Built |
| --- | :---: | --- |
| **Working Product** | **30** | End-to-end Vercel (`sin1`) + Neon (`sin1`) deployment covering all 3 scopes with sub-500ms API latency, Day/Night WhatsApp UI, instant boot splash, idle/hover chat prefetching, and `Guest` / `Guest` evaluation. |
| **Answer & Job-Match Quality** | **25** | Independent RAG refusal gate (resume context never bypasses unrelated KB refusal), verified page citations, intern-vs-FT experience reconciliation, and deterministic + LLM job ranking. |
| **Technical Decisions** | **20** | Pluggable `LLMProvider` / `EmbeddingProvider` adapters (`openai`, `ollama`, `gemini`) with zero silent cross-provider fallbacks, cache-aware prompt prefixes, warm connection pooling, Alembic migrations, and automated tests. |
| **Architecture & Explanation** | **15** | Full Mermaid diagrams in [ARCHITECTURE.md](./ARCHITECTURE.md) (system flow, sequence, RAG gate, prompt prefix layout, ER schema) plus submission flowcharts in [`docs/`](./docs). |
| **Cost & Security** | **10** | Dated pricing registry billing uncached, cached-read, cache-write, and output tokens accurately. Server-only secrets, Argon2id + `HttpOnly` sessions, CSRF checks, multi-window IP/user rate limits, daily spend circuit breaker, and `post_job` hard block. |

---

## System Architecture

```mermaid
flowchart LR
  U["User or Guest Evaluator"] --> SPA["WhatsApp-Style React UI"]
  SPA -->|"HttpOnly Cookie + SSE"| API["FastAPI Backend (Vercel sin1)"]
  API --> GUARD["Rate Limits + Spend Breaker + CSRF"]
  GUARD --> KB["Grounded Hybrid RAG (Overview PDF)"]
  GUARD --> JOB["Resume Parser + Read-Only Alumnx MCP"]
  GUARD --> ANA["Analytics, Sentiment & Cost Tracker"]
  KB --> LLM["OpenAI gpt-6-luna (Prod) | Ollama (Local) | Gemini"]
  JOB --> LLM
  API --> DB["Neon Postgres pgvector (Prod) | SQLite (Local)"]
```

| Environment | Chat Model | Embeddings | Database |
| --- | --- | --- | --- |
| **Production (Live)** | `AI_PROVIDER=openai` (`gpt-6-luna`, Responses API) | `text-embedding-3-small` (`1536`-dim, `52` chunks) | Neon Postgres (`sin1`, `pgvector`) |
| **Local Dev** | `AI_PROVIDER=ollama` (`qwen3.5:4b`) | `nomic-embed-text:latest` | Local SQLite (`data/alumnx.db`) |
| **Target Gemini Stack** | `AI_PROVIDER=gemini` (`gemini-3.1-flash-lite`) | `gemini-embedding-001` (`3072`-dim) | Neon Postgres (`pgvector`)* |

*\*Switching between `1536`-dim OpenAI and `3072`-dim Gemini embeddings requires a one-time KB re-index (`python -m backend.scripts.ingest_kb --force` or `POST /api/kb/reindex` as admin).*

See [ARCHITECTURE.md](./ARCHITECTURE.md) for detailed sequence diagrams, RAG refusal gates, prompt prefix caching, and the 10-table ER schema.

---

## Token Economics & Prompt Caching

Reproduce the 11-scenario benchmark (`tiktoken` `cl100k_base`, `gpt-6-luna` standard tier):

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

| Metric | Baseline | Optimized | Change |
| --- | :---: | :---: | :---: |
| **LLM calls** (11 scenarios) | `33` | `17` | **-48.5%** |
| **Total tokens** | `27,392` | `9,941` | **-63.7%** |
| **Cost (0% cache)** | `$0.003662` | `$0.001583` | **-56.8%** |
| **Cost (80% cache hit, 5% write)** | — | `$0.000984` | **-73.1%** (`$0.89` / 10k turns) |

- **Live API cache verification:** Real `gpt-6-luna` runs confirmed automatic prefix cache hits (`1,363 / 1,387` and `1,320 / 1,334` cached input tokens, cutting turn cost ~4× whenever prompt prefixes exceed OpenAI's 1,024-token threshold).
- **Optimizations:** Deterministic greeting/intent/sentiment routing, Jaccard chunk deduplication, 1,300-token RAG budget, rolling conversation summaries, and cache-stable prompt prefixes.

---

## Security, Rate Limits & Budget Guardrails

All rate limits are DB-backed (`RateLimitBucket`, safe across serverless instances) and tunable via environment variables in [`backend/app/config.py`](./backend/app/config.py):

| Guardrail / Env Var | Default | Purpose |
| --- | :---: | --- |
| `RATE_LIMIT_CHAT_PER_MIN` | `20 / min` | Per-user chat & resume turns (signed-in) |
| `RATE_LIMIT_GUEST_PER_MIN` | `10 / min` | Per-user chat & resume turns (guest) |
| `RATE_LIMIT_AUTH_PER_MIN` | `12 / min` | Per-IP login, register & guest-init cap |
| `RATE_LIMIT_GUEST_INIT_PER_HOUR` | `15 / hr` | Per-IP cap on fresh guest workspace creation |
| `RATE_LIMIT_CHAT_IP_PER_MIN` | `25 / min` | Per-IP LLM turn cap across rotated cookies |
| `RATE_LIMIT_CHAT_IP_PER_DAY` | `120 / day` | Per-IP daily LLM turn cap |
| `DAILY_GLOBAL_COST_LIMIT_USD` | `$2.00 / day` | Global daily spend circuit breaker (admins exempt) |
| `MAX_USER_MESSAGE_CHARS` | `2,500 chars` | Prompt-stuffing payload limit |
| `MAX_UPLOAD_BYTES` | `10 MB` | Resume upload size limit + magic-byte validation |
| `GUEST_SESSION_TTL_HOURS` | `24 h` | Isolated guest workspace expiration |

- **Auth & Sessions:** Argon2id password hashing, `HttpOnly` cookies, strict `user_id` scoping, and CSRF origin checks (`403` on cross-origin mutations).
- **Privacy-Safe Deletion:** Deleting a chat hard-deletes messages, resumes, job recommendations, and summaries while retaining aggregate token/cost/category/sentiment logs.

---

## Alumnx Jobs MCP Compliance

- [x] Connects directly from the FastAPI backend via server-side `ALUMNX_MCP_URL` (never exposed to browser, logs, or Git).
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
│   │   ├── main.py               # FastAPI routes, auth cookies, SSE streaming, guardrails
│   │   ├── config.py             # Environment-driven multi-provider & limit settings
│   │   ├── database.py           # SQLAlchemy 2.0 engine, warm pooling, token logger
│   │   ├── db_models.py          # 10 relational ORM models
│   │   └── services/
│   │       ├── providers/        # OpenAI (Responses API), Ollama, Gemini adapters
│   │       ├── rag.py            # Hybrid retrieval, refusal gate, citation validator
│   │       ├── resume_parser.py  # Magic-byte validation, pypdf/docx, intern vs FT split
│   │       ├── mcp_jobs.py       # Read-only Streamable HTTP MCP client & hybrid ranker
│   │       ├── analytics.py      # Scoped SQL analytics, sentiment & deterministic router
│   │       ├── pricing.py        # Dated model pricing registry & billable USD calculator
│   │       ├── auth.py           # Argon2id, HttpOnly sessions, CSRF & rate limiter
│   │       └── seed_guest.py     # Batched 6-day live GPT-6 Luna guest workspace seeder
│   ├── scripts/                  # ingest_kb.py, benchmark_tokens.py, build_guest_seed.py
│   └── tests/                    # Security, RAG, resume, MCP & provider tests
├── frontend/
│   ├── index.html                # Instant 0ms boot splash + Open Graph / Twitter tags
│   ├── public/og-image.png       # 1200×630 social link preview banner
│   └── src/                      # React 18 + TypeScript + Tailwind v4 WhatsApp UI
├── docs/                         # Architecture visuals & live UI screenshots
├── ARCHITECTURE.md               # Detailed Mermaid architecture & data-flow reference
└── vercel.json                   # Static SPA + sin1 Python function routing
```

---

## Local Development

```bash
# 1. Configure environment (copy and set ALUMNX_MCP_URL)
cp .env.example .env

# 2. Pull local Ollama models
ollama pull qwen3.5:4b
ollama pull nomic-embed-text:latest

# 3. Start backend (http://127.0.0.1:8000)
python3 -m venv backend/.venv
backend/.venv/bin/pip install -r backend/requirements.txt
backend/.venv/bin/uvicorn backend.app.main:app --host 127.0.0.1 --port 8000

# 4. Start frontend (http://127.0.0.1:5173)
cd frontend && npm install && npm run dev
```

Open `http://127.0.0.1:5173` and sign in with `Guest` / `Guest` or click **Continue as Guest**.

### Migrations & KB Re-Indexing

```bash
# Apply Alembic migrations (DATABASE_URL_UNPOOLED for Neon, SQLite locally)
cd backend && .venv/bin/alembic upgrade head

# Explicit KB chunking & embedding ingestion
backend/.venv/bin/python -m backend.scripts.ingest_kb --force
```

---

## Verification

```bash
# Backend security & production-readiness suites
backend/.venv/bin/pytest backend/tests/test_analytics_and_security.py backend/tests/test_production_readiness.py -v

# Frontend TypeScript check, production build & Vitest suite
cd frontend && npm run build && npx vitest run
```

---

## Author

Built by **Vansh Kumar Singh** ([@vanshksingh](https://github.com/vanshksingh)) for the **Alumnx AI Labs FDE Talent Hunt**.

- **GitHub:** [github.com/vanshksingh/alumnx-fde-agent](https://github.com/vanshksingh/alumnx-fde-agent)
- **Live Demo:** [alumnx-fde-agent-ten.vercel.app](https://alumnx-fde-agent-ten.vercel.app)

---

## License

Built for the **Alumnx AI Labs FDE Talent Hunt (2026)**.

