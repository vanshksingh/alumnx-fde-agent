# Project Memory & Build Log

## 1. Environment & Audit
- **Workspace:** `/Users/vks/Desktop/FDE TRAIL`
- **Source Documents Read:**
  - `Alumnx AI FDE Talent Hunt Participant Guide.pdf` (12 pages)
  - `Alumnx-AI-Labs-Overview.pdf` (17 pages)
- **Local LLM & Embeddings (Ollama `http://127.0.0.1:11434`):**
  - Chat model: `qwen3.5:4b` (invoked with `"think": false` for fast structured & conversational output)
  - Embedding model: `nomic-embed-text:latest` (`768`-dimension vectors)
  - Zero cloud LLM APIs or fallbacks; returns HTTP `503` if local Ollama is unreachable.
- **Alumnx Jobs MCP Integration:**
  - Personal endpoint extracted from `MCP.txt` into `.env` (`ALUMNX_MCP_URL`, gitignored and never exposed to frontend or logs).
  - Live JSON-RPC 2.0 discovery confirmed `alumnx-jobs` v1.0.0 tools: `search_jobs_by_resume`, `match_jobs`, `search_jobs_by_keyword`, `get_recent_jobs`, `get_alumni_jobs`, and `post_job`.
  - `post_job` is strictly blocked via both `BLOCKED_TOOLS` and `ALLOWED_TOOLS` allowlist in `backend/app/services/mcp_jobs.py` (`PermissionError`).

## 2. Backend Implementation (`backend/app/`)
- **Config & Database (`config.py`, `db.py`):**
  - Dynamic `get_settings()` reading `.env` and supporting `MODEL_PRICING_PER_1M` reference rates alongside `$0.00` local Ollama spend.
  - SQLite WAL schema with `kb_chunks`, `conversations`, `messages`, `token_usage_logs`, `resumes`, and `job_recommendations`.
- **Hybrid RAG (`services/rag.py`):**
  - PyMuPDF (`pymupdf`) extracts `Alumnx-AI-Labs-Overview.pdf` into 50 word-boundary chunks with page numbers and section headers.
  - Hybrid scoring (`0.72 * cosine + 0.28 * lexical`), deterministic chunk ordering `(page_number, chunk_index)` for KV-cache prefix stability, bounded LRU query-embedding cache (`_QUERY_EMBED_CACHE`, max 128), and deterministic off-topic refusal gate (`max_score < 0.28` without domain terms).
- **Resume Parsing & MCP Job Ranking (`services/resume_parser.py`, `services/mcp_jobs.py`):**
  - Local extraction for `.pdf` (`pymupdf`), `.docx` (`python-docx`), and `.doc` (`/usr/bin/textutil`).
  - Regex fallback for years of experience + Ollama JSON structuring.
  - Multi-tool MCP aggregation (`search_jobs_by_resume` + `match_jobs` + role/preference `search_jobs_by_keyword`), strict `https://alumnx.com/jobs/` URL validation, deterministic heuristic fit scoring + preference boost, and `qwen3.5:4b` strengths/gaps analysis.
  - Tagged resume upload notes (`note` form field, e.g. `"looking for CSE jobs"`) and follow-up re-matching.
- **Analytics, Sentiment & Titles (`services/analytics.py`, `main.py`):**
  - Deterministic pre-checks + Ollama classification for question categories and MCP job intents (including `get_alumni_jobs`).
  - Explicit separation of **Human Provided** ratings (`happy`, `neutral`, `not_happy`) vs **AI Evaluated** sentiment inferred by Ollama.
  - Zero-token deferred descriptive conversation titles (`_derive_descriptive_title`) that skip greetings (`"Hi"`) and lock on the first substantive turn.
  - Plain-text sidebar previews (`_plain_preview`) stripping markdown symbols.

## 3. Frontend Implementation (`frontend/src/`)
- **WhatsApp-Style UI (`App.tsx`, `MessageBubble.tsx`, `MarkdownText.tsx`, `AssistantAvatar.tsx`, `TokenModal.tsx`):**
  - Locked `h-dvh` viewport so only the chat list and sidebar scroll; aligned `h-16` headers.
  - Custom Alumnx `A` SVG PFP on assistant bubbles/headers and user PFP on outgoing bubbles/resume pills.
  - WhatsApp-style subtle doodle glyph wallpaper, Light & Dark modes (`#0b141a` / `#202c33` / `#005c4b`) with Day/Night switcher (`alumnx-theme`), and smooth CSS message/typing animations.
  - Staged resume attachment chip in the input bar supporting optional caption notes before sending.
  - Single-permission Web Speech API input hook (`hooks/useSpeechInput.ts`) with immediate `abort()` mic release, `1.2s` silence auto-stop, red stop state, and zero-rerender 5-bar grey equalizer.
- **Analytics Dashboard (`components/AnalyticsDashboard.tsx`):**
  - Unified `#075E54` / `#202c33` emerald-slate palette, `All Time` / `Last 7 Days` / `Last 30 Days` selector, JSON export, KPIs, Question Types, Sentiment Donut (`All` / `Human` / `AI`), Feedback Source comparison, Token Usage & Cost Trend, human-friendly Stage-wise Token Consumption labels, and dark-mode Recent Conversations table.

## 4. Verification Log
- `backend/.venv/bin/pytest -v`: **9 / 9 passed** (`test_rag_and_kb.py`, `test_resume_and_mcp.py`, `test_analytics_and_security.py`), including live Ollama, live MCP, compound query decomposition, `post_job` `PermissionError`, `503` on unreachable Ollama, disk PII cleanup on conversation delete, and zero secret leakage.
- 40-flow live evaluation (20 real user + 20 adversarial flows): 20/20 adversarial passed; surfaced and fixed `httpx` URL logging leak, Page 5 fee/cohort/Saturday recall (`top_k=7` + synonym enrichment), and multi-word keyword job search fallback (`React developer` -> `react`).
- Deep fix pass: added dark-mode parity across `MessageBubble.tsx` (job cards, citations, fit badges, friendly stage labels, `tool_trace` pill) and `TokenModal.tsx`, model-aware `estimate_cost_usd` calls across all services, orphan resume cleanup on failure/delete, greeting-skipping `sample_question` in analytics, natural refusal phrasing in deterministic RAG gate, and resume-aware job search summaries.
- `cd frontend && npm run build`: `tsc -b && vite build` passed with zero TypeScript or bundle errors.
