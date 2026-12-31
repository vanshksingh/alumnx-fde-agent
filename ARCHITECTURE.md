# Architecture & Technical Decisions: Alumnx AI Labs FDE Agent

## 1. Customer Problem & FDE Framing
Alumnx AI Labs needs an end-to-end conversational assistant for prospective learners and job seekers that:
1. Delivers a familiar **WhatsApp-style web chat experience** with persistent multi-turn sessions.
2. Answers questions accurately using **only** `Alumnx-AI-Labs-Overview.pdf` (with page citations and honest out-of-scope refusals).
3. Parses uploaded **PDF / Word resumes** locally, integrates with the **Alumnx Jobs MCP server** (`search_jobs_by_resume`, `match_jobs`, `search_jobs_by_keyword`, `get_recent_jobs`, `get_alumni_jobs`, strictly blocking `post_job`), and provides **custom skill-gap ranking** rather than raw MCP pass-through.
4. Tracks **stage-wise token usage & estimated costs**, collects **Human Provided** ratings (`Happy` / `Neutral` / `Not happy`), infers **AI Evaluated** sentiment when human feedback is absent, and surfaces everything in an **Analytics Dashboard**.

---

## 2. System Architecture

```mermaid
flowchart LR
    U["WhatsApp Web UI (React + Vite + Tailwind)"] -->|"REST /api/*"| API["FastAPI Backend"]

    subgraph LocalAI["Local Ollama Runtime (127.0.0.1:11434)"]
        LLM["qwen3.5:4b (Chat, Extract, Rank, Categorize, Sentiment)"]
        EMB["nomic-embed-text:latest (768-d Embeddings)"]
    end

    subgraph LocalData["Local Storage"]
        PDF["Alumnx-AI-Labs-Overview.pdf"]
        RES["Uploaded Resumes (data/uploads)"]
        DB["SQLite WAL (kb_chunks, conversations, messages, token_usage_logs, resumes, job_recommendations)"]
    end

    API -->|"Hybrid RAG (Cosine + Lexical)"| DB
    PDF -->|"PyMuPDF Page/Section Chunking"| EMB
    EMB --> DB
    API -->|"Extract .pdf / .docx / .doc"| RES
    API -->|"All Inference (No Cloud Fallback)"| LLM
    API -->|"JSON-RPC 2.0 (Read-Only Tools)"| MCP["Alumnx Jobs MCP Server (ALUMNX_MCP_URL)"]
```

---

## 3. Key Technical Decisions & Trade-offs

### Local-First Ollama Inference (`qwen3.5:4b` + `nomic-embed-text:latest`)
- **Decision**: Route 100% of chat generation, structured extraction, job ranking, question categorization, and sentiment evaluation to local `qwen3.5:4b` (with `think: false` for low-latency deterministic responses) and embeddings to `nomic-embed-text:latest` (`768` dims).
- **Why**: Guarantees zero external LLM data leakage for resumes/chats, `$0.00` local inference cost, and deterministic offline/local reproducibility. If Ollama is unreachable, the API explicitly returns HTTP `503` without silent cloud fallbacks.

### Page-Aware Hybrid RAG (`PyMuPDF` + SQLite + `NumPy`)
- **Decision**: Chunk `Alumnx-AI-Labs-Overview.pdf` per page while preserving detected numbered section headers (`3. Our programs and curriculum`, `6. FDE Talent Hunt`, etc.) and word-boundary overlaps (`~800` chars / `120` char overlap). Store normalized float32 vectors in SQLite and rank via `0.72 * cosine_similarity + 0.28 * lexical_overlap`.
- **Why**: Pure dense retrieval can miss exact fee figures (`₹20,060`, `₹25,000`) or entity names (`AgriGPT`, `Tradl`); hybrid scoring + page metadata delivers exact citations and reliable out-of-KB refusal. Avoiding a separate vector DB server keeps deployment single-process and zero-config.

### Multi-Tool MCP Aggregation & Custom Candidate-Job Ranking
- **Decision**: Query `search_jobs_by_resume`, `match_jobs`, and role-derived `search_jobs_by_keyword` calls server-side, deduplicate by genuine `apply_url`, compute a transparent heuristic score (skill overlap + experience-bounds compatibility + portal match + multi-tool consensus), and run `qwen3.5:4b` to produce **fit scores**, **match strengths**, and **missing qualifications**.
- **Why**: Simply echoing `search_jobs_by_resume` earns only basic marks; hybrid scoring + gap explanation helps candidates understand *why* a role fits and what to upskill. `post_job` is hard-blocked at the MCP client boundary (`PermissionError`).

### Deterministic Query Decomposition & Multi-Tool Orchestration
- **Decision**: Route simple single-intent queries directly through a bounded workflow, while decomposing compound prompts (e.g. a Knowledge Base fee question + a job search) into up to 3 typed sub-tasks (`_split_compound_subtasks`) that execute sequentially and merge citations, job cards, and `tool_trace` into one response.
- **Why**: Avoids slow/unpredictable open-ended ReAct loops on a local 4B model (`qwen3.5:4b`) while still handling multi-tool turns cleanly and keeping `post_job` unreachable.

### Security & Privacy Hygiene
- **Decision**: Silence `httpx`/`httpcore` INFO logs so external MCP URLs are never written to stdout/stderr, enforce a read-only MCP allowlist + `post_job` blocklist, validate `https://alumnx.com/jobs/` URLs deterministically, sanitize upload filenames with UUID storage paths, and delete uploaded resume files from disk whenever a conversation is deleted or parsing fails.

### Prompt-Cache Stability & Retrieval Caching
- **Decision**: Keep all `system` prompts 100% static (zero dynamic timestamps or per-request IDs), order retrieved KB chunks deterministically by `(page_number, chunk_index)`, and cache normalized query embeddings in an in-memory LRU (`_QUERY_EMBED_CACHE`, max 128).
- **Why**: Maximizes KV-cache prefix reuse inside local Ollama (`llama.cpp` / `mlx`) across turns and eliminates redundant embedding calls for repeated queries.

### Stage-Wise Token & Cost Accounting + Feedback Separation
- **Decision**: Every `/api/embed` and `/api/chat` call records `prompt_eval_count`, `eval_count`, `duration_ms`, and stage (`rag_embed`, `rag_answer`, `resume_extract`, `job_rank`, `categorize`, `sentiment_eval`) in `token_usage_logs`.
- **Why**: Enables exact per-message, per-stage, and per-conversation visibility while displaying both `$0.00` actual local spend and API-equivalent estimated USD costs. Human feedback (`Human Provided`) and Ollama context sentiment (`AI Evaluated`) are stored in separate columns and reported distinctly in the dashboard.
