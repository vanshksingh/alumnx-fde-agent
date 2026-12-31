# Architecture Overview

## 1. System Architecture

```mermaid
flowchart LR
  UI["React + Vite SPA (WhatsApp UI, Auth, Analytics)"]
  API["FastAPI Backend (Vercel api/index.py or Uvicorn)"]
  AUTH["Auth & Security (Argon2id, HttpOnly Sessions, Rate Limits)"]
  ROUTER["Deterministic-First Router & Compound Query Split"]
  RAG["Grounded Hybrid RAG (Dedup, Token Budget, Citations)"]
  RESUME["Resume Parser (Magic-Byte Check, In-Memory Extract)"]
  MCP["Read-Only MCP Client (JSON/SSE, post_job Blocked)"]
  PROV["Provider Abstraction (Ollama, OpenAI gpt-6-luna, Gemini)"]
  ALUMNX["Alumnx Jobs MCP (ALUMNX_MCP_URL Secret)"]
  DB["SQLAlchemy 2.0 + Alembic (Neon Postgres pgvector or SQLite)"]

  UI -->|"HttpOnly Cookie + SSE/JSON"| API
  API --> AUTH
  API --> ROUTER
  ROUTER --> RAG
  ROUTER --> MCP
  ROUTER --> RESUME
  RAG --> PROV
  RESUME --> PROV
  MCP -->|"Read-only tools only"| ALUMNX
  API --> DB
```

## 2. End-to-End Chat & SSE Request Flow

```mermaid
sequenceDiagram
  actor U as User / Guest Evaluator
  participant FE as React SPA
  participant API as FastAPI (/api/chat/stream)
  participant AUTH as Auth & Rate Limit
  participant R as Deterministic-First Router
  participant RAG as Grounded RAG / MCP
  participant LLM as Active Provider (Ollama / OpenAI / Gemini)
  participant DB as Neon Postgres / SQLite

  U->>FE: Send message or upload resume
  FE->>API: POST with HttpOnly session cookie
  API->>AUTH: Verify session, CSRF origin, rate limit
  AUTH->>DB: Lookup hashed session & ownership
  API->>R: Classify intent and split compound queries
  alt Greeting (0 tokens)
    R-->>FE: Deterministic welcome reply via SSE
  else KB Question
    R->>RAG: Hybrid vector + lexical retrieval + evidence gate
    RAG->>LLM: Stream cache-aware prompt (static prefix first)
    LLM-->>FE: Stream token deltas via SSE
    RAG->>DB: Validate citations and persist usage logs
  else Job Search / Resume Match
    R->>MCP: Call allowlisted read-only MCP tool
    MCP-->>R: Validate URLs and score deterministically
    R->>LLM: Generate concise fit and skill-gap explanations
    LLM-->>FE: Render job cards and explanations
  end
  API->>DB: Save message, sentiment, tokens, cached tokens, cost
  API-->>FE: SSE done event with full metadata and stage breakdown
```

## 3. RAG Grounding & Refusal Gate

```mermaid
flowchart TD
  Q["Incoming User Message"] --> G{"Greeting?"}
  G -->|Yes| GREET["Return deterministic greeting (0 tokens)"]
  G -->|No| INJ{"Prompt injection without Alumnx term?"}
  INJ -->|Yes| REFUSE["Safe refusal (grounded = false, 0 LLM tokens)"]
  INJ -->|No| EMB["Query embedding (LRU cache + active embed provider)"]
  EMB --> RET["Hybrid search (0.72 cosine + 0.28 lexical)"]
  RET --> DEDUP["Jaccard deduplication + 1,300-token context budget"]
  DEDUP --> GATE{"Independent KB evidence gate passed?"}
  GATE -->|Yes| PROMPT["Build fenced XML prompt + validate citations"]
  GATE -->|No| FU{"Explicit resume/job follow-up?"}
  FU -->|Yes| RESCTX["Attach resume & job context only"]
  FU -->|No| REFUSE2["Off-topic refusal (resume NEVER bypasses KB gate)"]
  RESCTX --> GEN["Active chat provider generation"]
  PROMPT --> GEN
  GEN --> VAL["Strip fabricated page citations and log real token usage"]
```

## 4. Cache-Aware Prompt Structure

Dynamic context is always placed after the static reusable prefix so OpenAI (`gpt-6-luna`) and Gemini 4 automatic prefix caching can reuse identical leading tokens across turns.

```mermaid
flowchart TD
  P1["1. Static System Instructions (279 tokens, identical across requests)"]
  P2["2. Compact Rolling Conversation Summary (updated only when new turns accrue)"]
  P3["3. Bounded Recent History (last 4 turns, clipped)"]
  P4["4. Retrieved KB Chunks (ordered deterministically by page and chunk index)"]
  P5["5. Resume / Job Context (attached ONLY for resume or job follow-ups)"]
  P6["6. Current User Question (fenced in XML tags)"]

  P1 --> P2 --> P3 --> P4 --> P5 --> P6
```

## 5. Relational Database Schema (Neon PostgreSQL / SQLite)

```mermaid
erDiagram
  USERS ||--o{ SESSIONS : has
  USERS ||--o{ CONVERSATIONS : owns
  USERS ||--o{ RESUMES : uploads
  CONVERSATIONS ||--|| CONVERSATION_SUMMARIES : summarizes
  CONVERSATIONS ||--o{ MESSAGES : contains
  CONVERSATIONS ||--o{ TOKEN_USAGE_LOGS : tracks
  CONVERSATIONS ||--o{ RESUMES : attaches
  CONVERSATIONS ||--o{ JOB_RECOMMENDATIONS : stores

  USERS {
    string id PK
    string email UK
    string role
    boolean is_guest
    datetime expires_at
  }
  SESSIONS {
    string id PK
    string user_id FK
    string token_hash UK
    datetime expires_at
    datetime revoked_at
  }
  CONVERSATIONS {
    string id PK
    string user_id FK
    string title
    string category
    string human_feedback
    string ai_sentiment
  }
  CONVERSATION_SUMMARIES {
    string conversation_id PK
    text summary_text
    int summarized_message_count
  }
  MESSAGES {
    string id PK
    string conversation_id FK
    string role
    text content
    string message_type
    int input_tokens
    int cached_input_tokens
    int cache_write_tokens
    int output_tokens
    float estimated_cost_usd
  }
  TOKEN_USAGE_LOGS {
    int id PK
    string conversation_id FK
    string stage
    string provider
    string model
    int input_tokens
    int cached_input_tokens
    int cache_write_tokens
    int output_tokens
    float actual_cost_usd
    int mcp_calls
  }
  RESUMES {
    string id PK
    string conversation_id FK
    string user_id FK
    string filename
    string file_sha256
    text structured_json
  }
  JOB_RECOMMENDATIONS {
    string id PK
    string conversation_id FK
    string resume_id
    text jobs_json
  }
  KB_CHUNKS {
    int id PK
    string source_file
    int page_number
    int chunk_index
    string embed_model
    bytes embedding
  }
  RATE_LIMIT_BUCKETS {
    string key PK
    int window_start
    int count
  }
```

## 6. Key Architectural Decisions

1. **Independent Provider Abstraction (`backend/app/services/providers/`):**
   - `LLMProvider` and `EmbeddingProvider` decouple chat, structured output, streaming, and embeddings from business logic.
   - Local dev runs strictly on Ollama (`qwen3.5:4b` + `nomic-embed-text:latest`, `$0.00` actual spend).
   - Production supports OpenAI (`gpt-6-luna`, Responses API, `reasoning={"effort":"none"}`) or Google Gemini (`google-genai`, model-aware implicit vs explicit caching).
   - Zero silent cross-provider fallbacks.

2. **Token Optimization & Pricing Registry (`backend/app/services/pricing.py`):**
   - Deterministic routing eliminates redundant LLM calls for greetings (0 tokens), keyword job summaries, obvious categories/intents, and clear positive/negative/refusal sentiment turns.
   - Dated pricing registry computes uncached input, cached input read, cache write surcharge, output, and embedding costs separately without ever treating cached tokens as eliminated.

3. **Multi-User Auth & Admin Analytics (`backend/app/services/auth.py`):**
   - Evaluators get instant access via **Continue as Guest** with isolated conversations and TTL expiry.
   - Registered users get persistent private history via Argon2id + HttpOnly cookies.
   - Real `/api/analytics` is admin-only (`403` otherwise); `/api/analytics/demo` provides clearly labeled synthetic demo metrics.

4. **Hardened MCP Integration (`backend/app/services/mcp_jobs.py`):**
   - Explicit read-only `ALLOWED_TOOLS` allowlist plus `BLOCKED_TOOLS = {"post_job"}`.
   - Supports Streamable HTTP (`application/json` and `text/event-stream`), live `inputSchema` validation, retries with backoff, secret redaction, strict `https://alumnx.com/jobs/` URL validation, and deterministic scoring with LLM-generated explanations.
