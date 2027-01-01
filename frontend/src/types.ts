export type FeedbackValue = 'happy' | 'neutral' | 'not_happy';
export type UserRole = 'user' | 'admin' | 'guest';

export interface AuthUser {
  id: string;
  email: string;
  display_name: string;
  role: UserRole;
  is_guest: boolean;
  expires_at: string | null;
}

export interface Citation {
  page_number: number;
  section_title: string;
  score: number;
  excerpt: string;
}

export interface StageTokenBreakdown {
  stage: string;
  provider?: string;
  model: string;
  input_tokens: number;
  uncached_input_tokens?: number;
  cached_input_tokens?: number;
  cache_write_tokens?: number;
  output_tokens: number;
  reasoning_tokens?: number;
  total_tokens: number;
  estimated_cost_usd: number;
  actual_cost_usd?: number;
  duration_ms?: number;
  ttft_ms?: number | null;
  calls?: number;
}

export interface ConversationTokenSummary {
  input_tokens: number;
  uncached_input_tokens?: number;
  cached_input_tokens?: number;
  cache_write_tokens?: number;
  cache_hit_pct?: number;
  output_tokens: number;
  total_tokens: number;
  estimated_cost_usd: number;
  actual_cost_usd?: number;
  local_actual_cost_usd: number;
  stages: StageTokenBreakdown[];
}

export interface ResumeProfile {
  candidate_name: string;
  experience_years: number;
  full_time_experience_years?: number;
  internship_months?: number;
  has_only_internship_experience?: boolean;
  experience_level: string;
  skills: string[];
  target_roles: string[];
  education: string[];
  location: string;
  summary: string;
}

export interface JobRecommendation {
  job_id?: string;
  title: string;
  company: string;
  mode: string;
  location: string;
  experience_required: string;
  skills_required: string[];
  portal_match_pct: number | null;
  fit_score: number | null;
  strengths: string[];
  missing_qualifications: string[];
  why_it_fits?: string;
  apply_url: string;
  source_tools?: string[];
}

export interface ChatMessage {
  id: string;
  conversation_id: string;
  role: 'user' | 'assistant';
  content: string;
  message_type: 'text' | 'resume_upload' | 'job_recommendations' | 'kb_answer' | string;
  citations: Citation[];
  metadata: {
    filename?: string;
    file_size_bytes?: number;
    file_ext?: string;
    note?: string;
    profile?: ResumeProfile;
    jobs?: JobRecommendation[];
    category?: string;
    grounded?: boolean;
    mcp_tool?: string;
    tool_trace?: string[];
    mcp_error?: string | null;
    routed_by?: string;
  };
  question_category: string | null;
  human_feedback: FeedbackValue | null;
  ai_sentiment: FeedbackValue | null;
  ai_sentiment_reason: string;
  input_tokens: number;
  cached_input_tokens?: number;
  cache_write_tokens?: number;
  output_tokens: number;
  reasoning_tokens?: number;
  total_tokens: number;
  estimated_cost_usd: number;
  actual_cost_usd?: number;
  stages: StageTokenBreakdown[];
  created_at: string;
}

export interface ConversationSummary {
  id: string;
  title: string;
  last_message_preview: string;
  active_resume_id: string | null;
  category: string;
  human_feedback: FeedbackValue | null;
  ai_sentiment: FeedbackValue;
  feedback_source: 'Human Provided' | 'AI Evaluated';
  token_summary: ConversationTokenSummary;
  created_at: string;
  updated_at: string;
}

export interface ConversationDetail {
  conversation: {
    id: string;
    title: string;
    category: string;
    human_feedback: FeedbackValue | null;
    ai_sentiment: FeedbackValue;
    ai_sentiment_reason: string;
    feedback_source: 'Human Provided' | 'AI Evaluated';
    active_resume: {
      id: string;
      filename: string;
      file_size_bytes: number;
      file_ext: string;
      profile: ResumeProfile;
      created_at: string;
    } | null;
    token_summary: ConversationTokenSummary;
    created_at: string;
    updated_at: string;
  };
  messages: ChatMessage[];
}

export interface HealthStatus {
  status: 'ok' | 'degraded';
  llm_provider: string;
  ai_provider?: string;
  embedding_provider?: string;
  chat_model?: string;
  embed_model?: string;
  database_backend?: string;
  ollama: {
    status: string;
    base_url?: string;
    chat_model?: string;
    chat_model_available?: boolean;
    embed_model?: string;
    embed_model_available?: boolean;
    error?: string;
    provider?: string;
  };
  kb_chunks: number;
  conversations: number;
  mcp_configured: boolean;
}

export interface SentimentBucket {
  happy: number;
  neutral: number;
  not_happy: number;
  total: number;
}

export interface ProviderBreakdownRow {
  provider: string;
  model: string;
  calls: number;
  input_tokens: number;
  cached_input_tokens: number;
  cache_write_tokens: number;
  output_tokens: number;
  total_tokens: number;
  estimated_cost_usd: number;
  actual_cost_usd: number;
  cache_hit_pct: number;
}

export interface AnalyticsData {
  is_demo?: boolean;
  data_label?: string;
  kpis: {
    total_conversations: number;
    total_queries: number;
    total_responses: number;
    total_tokens: number;
    total_input_tokens: number;
    total_uncached_input_tokens?: number;
    total_cached_input_tokens?: number;
    total_cache_write_tokens?: number;
    cache_hit_pct?: number;
    total_output_tokens: number;
    estimated_cost_usd: number;
    actual_cost_usd?: number;
    local_actual_cost_usd: number;
    resumes_analyzed: number;
    mcp_calls?: number;
    avg_latency_ms?: number;
    deleted_chat_tokens?: number;
    deleted_chat_cost_usd?: number;
    deleted_chat_calls?: number;
  };
  question_types: { category: string; count: number; percentage: number }[];
  sentiment_distribution: {
    combined: SentimentBucket;
    human_provided: SentimentBucket;
    ai_evaluated: SentimentBucket;
  };
  feedback_source: {
    human_provided: number;
    ai_evaluated: number;
    human_pct: number;
    ai_pct: number;
  };
  token_trend: {
    date: string;
    input_tokens: number;
    cached_input_tokens?: number;
    output_tokens: number;
    total_tokens: number;
    estimated_cost_usd: number;
  }[];
  stage_breakdown: {
    stage: string;
    calls: number;
    input_tokens: number;
    cached_input_tokens?: number;
    cache_write_tokens?: number;
    output_tokens: number;
    total_tokens: number;
    estimated_cost_usd: number;
    actual_cost_usd?: number;
    avg_latency_ms?: number;
  }[];
  provider_breakdown?: ProviderBreakdownRow[];
  recent_conversations: {
    conversation_id: string;
    title: string;
    sample_question: string;
    category: string;
    sentiment: FeedbackValue;
    feedback_source: 'Human Provided' | 'AI Evaluated' | 'Deleted';
    human_feedback: FeedbackValue | null;
    ai_sentiment: FeedbackValue;
    input_tokens: number;
    output_tokens: number;
    total_tokens: number;
    estimated_cost_usd: number;
    updated_at: string;
    is_deleted?: boolean;
  }[];
}
