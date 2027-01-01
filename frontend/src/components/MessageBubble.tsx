import React, { useState } from 'react';
import {
  AlertCircle,
  BookOpen,
  Briefcase,
  Check,
  CheckCheck,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Copy,
  Cpu,
  ExternalLink,
  FileText,
  Frown,
  MapPin,
  Meh,
  Smile,
  Sparkles,
} from 'lucide-react';
import type { ChatMessage, FeedbackValue } from '../types';
import { formatLocalTime } from '../utils/date';
import { AssistantAvatar } from './AssistantAvatar';
import { MarkdownText } from './MarkdownText';

interface Props {
  message: ChatMessage;
  onFeedback: (messageId: string, feedback: FeedbackValue) => void;
  onQuickPrompt: (prompt: string) => void;
  aiProvider?: string;
}

const STAGE_LABELS: Record<string, string> = {
  rag_embed: 'Knowledge Base Search',
  rag_answer: 'Answer Generation',
  resume_extract: 'Resume Parsing',
  job_rank: 'Job Matching & Ranking',
  categorize: 'Question Categorization',
  sentiment_eval: 'Sentiment Evaluation',
  memory_summary: 'Conversation Memory Summary',
  mcp_search: 'Alumnx Jobs Search (MCP)',
};

function formatTime(iso: string): string {
  return formatLocalTime(iso);
}

function formatBytes(bytes?: number): string {
  if (!bytes) return '';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export const MessageBubble: React.FC<Props> = ({ message, onFeedback, onQuickPrompt, aiProvider }) => {
  const [showCitations, setShowCitations] = useState(false);
  const [showTokens, setShowTokens] = useState(false);
  const [copied, setCopied] = useState(false);
  const isUser = message.role === 'user';
  const isLocalOllama = aiProvider === 'ollama';

  const handleCopy = async () => {
    try {
      await navigator.clipboard.writeText(message.content);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      // clipboard unavailable
    }
  };

  if (isUser) {
    const isResume = message.message_type === 'resume_upload';
    const ext = (message.metadata?.file_ext || '.pdf').replace('.', '').toUpperCase();
    return (
      <div className="flex justify-end animate-wa-msg">
        <div className="max-w-[85%] sm:max-w-[72%] rounded-2xl rounded-tr-sm bg-[#D9FDD3] dark:bg-[#005c4b] px-3 py-2 shadow-sm border border-emerald-200/70 dark:border-[#005c4b]">
          {isResume ? (
            <div className="space-y-1.5">
              <div className="flex items-center gap-3 rounded-xl bg-white/75 dark:bg-[#025144] px-3 py-2.5 border border-emerald-200/80 dark:border-emerald-700/40">
                <div
                  className={`flex h-10 w-10 shrink-0 items-center justify-center rounded-lg text-xs font-bold text-white ${
                    ext === 'PDF' ? 'bg-rose-600' : ext === 'TXT' ? 'bg-slate-600' : 'bg-blue-600'
                  }`}
                >
                  {ext}
                </div>
                <div className="min-w-0 flex-1">
                  <div className="truncate text-sm font-semibold text-slate-900 dark:text-[#e9edef]">
                    {message.metadata?.filename || 'Resume'}
                  </div>
                  <div className="text-xs text-slate-500 dark:text-emerald-200/80">
                    {formatBytes(message.metadata?.file_size_bytes)} · {ext} Document
                  </div>
                </div>
                <FileText className="h-4 w-4 text-emerald-700 dark:text-emerald-300 shrink-0" />
              </div>
              {message.metadata?.note ? (
                <div className="flex flex-wrap items-end justify-between gap-x-2.5 gap-y-0.5 px-0.5">
                  <p className="whitespace-pre-wrap text-[14px] leading-snug text-slate-900 dark:text-[#e9edef] min-w-0">
                    {message.metadata.note}
                  </p>
                  <span className="ml-auto inline-flex items-center gap-1 shrink-0 text-[10.5px] leading-none text-slate-500 dark:text-emerald-200/75 pb-[1px]">
                    <span>{formatTime(message.created_at)}</span>
                    <CheckCheck className="h-3.5 w-3.5 text-sky-500 dark:text-sky-300" />
                  </span>
                </div>
              ) : (
                <div className="flex items-center justify-end gap-1 text-[10.5px] leading-none text-slate-500 dark:text-emerald-200/75 px-0.5">
                  <span>{formatTime(message.created_at)}</span>
                  <CheckCheck className="h-3.5 w-3.5 text-sky-500 dark:text-sky-300" />
                </div>
              )}
            </div>
          ) : (
            <div className="flex flex-wrap items-end justify-end gap-x-2.5 gap-y-0.5">
              <p className="whitespace-pre-wrap text-[14px] leading-snug text-slate-900 dark:text-[#e9edef] min-w-0 flex-1">
                {message.content}
              </p>
              <span className="ml-auto inline-flex items-center gap-1 shrink-0 text-[10.5px] leading-none text-slate-500 dark:text-emerald-200/75 pb-[1px]">
                <span>{formatTime(message.created_at)}</span>
                <CheckCheck className="h-3.5 w-3.5 text-sky-500 dark:text-sky-300" />
              </span>
            </div>
          )}
        </div>
      </div>
    );
  }

  const jobs = message.metadata?.jobs || [];
  const profile = message.metadata?.profile;
  const citations = message.citations || [];
  const hasStages = (message.stages || []).length > 0;

  return (
    <div className="flex justify-start items-start gap-2 animate-wa-msg">
      <div className="mt-0.5 shrink-0">
        <AssistantAvatar size="sm" />
      </div>
      <div className="max-w-[85%] sm:max-w-[78%] rounded-2xl rounded-tl-sm bg-white dark:bg-[#202c33] px-4 py-3 shadow-sm border border-slate-200/80 dark:border-[#2a3942] space-y-3">
        <MarkdownText content={message.content} />

        {/* Structured Resume Profile Summary */}
        {profile && (
          <div className="rounded-xl bg-slate-50 dark:bg-[#111b21] border border-slate-200 dark:border-[#2a3942] p-3 space-y-2">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <div className="text-xs font-semibold text-slate-800 dark:text-[#e9edef] flex items-center gap-1.5">
                <Sparkles className="h-3.5 w-3.5 text-emerald-600 dark:text-emerald-400" />
                Extracted Resume Profile: {profile.candidate_name}
              </div>
              <span className="rounded-full bg-emerald-100 dark:bg-emerald-900/50 px-2 py-0.5 text-[11px] font-medium text-emerald-800 dark:text-emerald-300">
                {(profile.full_time_experience_years ?? profile.experience_years)} yrs FT
                {(profile.internship_months ?? 0) > 0 ? ` · ${profile.internship_months} mo intern` : ''}
                {' · '}
                {profile.experience_level.replace('_', ' ')}
              </span>
            </div>
            {profile.summary && (
              <p className="text-xs text-slate-600 dark:text-slate-300 leading-relaxed">{profile.summary}</p>
            )}
            {profile.skills && profile.skills.length > 0 && (
              <div className="flex flex-wrap gap-1">
                {profile.skills.slice(0, 12).map((sk, idx) => (
                  <span
                    key={idx}
                    className="rounded-md bg-white dark:bg-[#202c33] border border-slate-200 dark:border-[#2a3942] px-2 py-0.5 text-[11px] text-slate-700 dark:text-slate-300"
                  >
                    {sk}
                  </span>
                ))}
              </div>
            )}
          </div>
        )}

        {/* Ranked Job Recommendations */}
        {jobs.length > 0 && (
          <div className="space-y-2.5">
            {jobs.map((job, idx) => (
              <div
                key={`${job.apply_url}-${idx}`}
                className="rounded-xl border border-slate-200 dark:border-[#2a3942] bg-slate-50/70 dark:bg-[#111b21] p-3 hover:border-emerald-300 dark:hover:border-emerald-600 transition-colors space-y-2"
              >
                <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-2.5">
                  <div className="flex items-start gap-2.5 min-w-0">
                    <div className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-emerald-100 dark:bg-emerald-900/50 text-emerald-700 dark:text-emerald-300">
                      <Briefcase className="h-4 w-4" />
                    </div>
                    <div className="min-w-0">
                      <div className="font-semibold text-sm text-slate-900 dark:text-[#e9edef] leading-snug">
                        {job.title}
                      </div>
                      <div className="text-xs text-slate-600 dark:text-slate-400 flex flex-wrap items-center gap-x-2 gap-y-0.5 mt-0.5">
                        {job.company && <span className="font-medium text-slate-700 dark:text-slate-300">{job.company}</span>}
                        {job.location && (
                          <span className="inline-flex items-center gap-0.5">
                            <MapPin className="h-3 w-3" /> {job.location}
                          </span>
                        )}
                        {job.mode && <span className="capitalize">· {job.mode}</span>}
                        {job.experience_required && <span>· {job.experience_required}</span>}
                      </div>
                    </div>
                  </div>

                  <div className="flex flex-row sm:flex-col items-center sm:items-end justify-between sm:justify-start gap-2 shrink-0">
                    {job.fit_score !== null && job.fit_score !== undefined && (
                      <span
                        className={`rounded-full px-2 py-0.5 text-[11px] font-bold ${
                          job.fit_score >= 75
                            ? 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950/70 dark:text-emerald-300'
                            : job.fit_score >= 55
                              ? 'bg-amber-100 text-amber-800 dark:bg-amber-950/70 dark:text-amber-300'
                              : 'bg-slate-200 text-slate-700 dark:bg-slate-800 dark:text-slate-300'
                        }`}
                      >
                        {job.fit_score}% Fit
                      </span>
                    )}
                    <a
                      href={job.apply_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="inline-flex items-center gap-1 rounded-lg bg-[#00A884] px-2.5 py-1 text-xs font-medium text-white hover:bg-[#008f70] active:scale-[0.97] transition-all"
                    >
                      View Job <ExternalLink className="h-3 w-3" />
                    </a>
                  </div>
                </div>

                {job.strengths && job.strengths.length > 0 && (
                  <div className="space-y-0.5">
                    {job.strengths.map((st, sIdx) => (
                      <div key={sIdx} className="flex items-start gap-1.5 text-xs text-emerald-800 dark:text-emerald-300">
                        <CheckCircle2 className="h-3.5 w-3.5 shrink-0 mt-0.5 text-emerald-600 dark:text-emerald-400" />
                        <span>{st}</span>
                      </div>
                    ))}
                  </div>
                )}

                {job.missing_qualifications && job.missing_qualifications.length > 0 && (
                  <div className="space-y-0.5">
                    {job.missing_qualifications.map((gap, gIdx) => (
                      <div key={gIdx} className="flex items-start gap-1.5 text-xs text-amber-800 dark:text-amber-300">
                        <AlertCircle className="h-3.5 w-3.5 shrink-0 mt-0.5 text-amber-600 dark:text-amber-400" />
                        <span>{gap}</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ))}

            <button
              type="button"
              onClick={() =>
                onQuickPrompt(
                  'Based on my resume and these recommended roles, what key skills should I highlight and which gaps should I close?',
                )
              }
              className="text-xs font-medium text-emerald-700 dark:text-emerald-400 hover:text-emerald-900 dark:hover:text-emerald-300 hover:underline"
            >
              Ask: What skills should I highlight or build for these roles? →
            </button>
          </div>
        )}

        {/* Expandable Source Citations */}
        {citations.length > 0 && (
          <div className="border-t border-slate-100 dark:border-[#2a3942] pt-2">
            <button
              type="button"
              onClick={() => setShowCitations((v) => !v)}
              className="flex items-center gap-1.5 text-xs font-medium text-slate-600 dark:text-slate-300 hover:text-slate-900 dark:hover:text-white"
            >
              <BookOpen className="h-3.5 w-3.5 text-emerald-600 dark:text-emerald-400" />
              <span>
                {citations.length} Source Citation{citations.length > 1 ? 's' : ''}
              </span>
              {showCitations ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
            </button>
            {showCitations && (
              <div className="mt-2 space-y-1.5 animate-wa-fade">
                {citations.map((cit, idx) => (
                  <div
                    key={idx}
                    className="rounded-lg bg-slate-50 dark:bg-[#111b21] border border-slate-200 dark:border-[#2a3942] p-2 text-xs"
                  >
                    <div className="flex items-center justify-between gap-2 font-medium text-slate-800 dark:text-[#e9edef]">
                      <span>
                        Page {cit.page_number} · {cit.section_title}
                      </span>
                      <span className="text-[11px] text-slate-500 dark:text-slate-400 shrink-0">
                        score {(cit.score * 100).toFixed(0)}%
                      </span>
                    </div>
                    <p className="mt-1 text-slate-600 dark:text-slate-300 leading-snug">{cit.excerpt}</p>
                  </div>
                ))}
              </div>
            )}
          </div>
        )}

        {/* Footer: Human Feedback + AI Sentiment + Query Token & Cost Pill */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 dark:border-[#2a3942] pt-2 text-[11px] text-slate-500 dark:text-slate-400">
          <div className="flex items-center gap-1">
            <span className="mr-1 text-slate-400">Rate:</span>
            {(
              [
                { value: 'happy', label: 'Happy', Icon: Smile, activeCls: 'bg-emerald-100 dark:bg-emerald-900/50 text-emerald-800 dark:text-emerald-300 border-emerald-300 dark:border-emerald-700' },
                { value: 'neutral', label: 'Neutral', Icon: Meh, activeCls: 'bg-amber-100 dark:bg-amber-900/50 text-amber-800 dark:text-amber-300 border-amber-300 dark:border-amber-700' },
                { value: 'not_happy', label: 'Not happy', Icon: Frown, activeCls: 'bg-rose-100 dark:bg-rose-900/50 text-rose-800 dark:text-rose-300 border-rose-300 dark:border-rose-700' },
              ] as const
            ).map(({ value, label, Icon, activeCls }) => {
              const active = message.human_feedback === value;
              return (
                <button
                  key={value}
                  type="button"
                  onClick={() => onFeedback(message.id, value)}
                  className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 transition-colors ${
                    active
                      ? activeCls
                      : 'border-slate-200 dark:border-[#2a3942] bg-white dark:bg-[#111b21] text-slate-600 dark:text-slate-300 hover:bg-slate-50 dark:hover:bg-[#2a3942]'
                  }`}
                  title={`Mark response as ${label}`}
                >
                  <Icon className="h-3 w-3" />
                  <span className="hidden sm:inline">{label}</span>
                </button>
              );
            })}
            {!message.human_feedback && message.ai_sentiment && (
              <span
                className="ml-1.5 rounded-full bg-sky-50 dark:bg-sky-950/60 border border-sky-200 dark:border-sky-800 px-2 py-0.5 text-[10px] text-sky-700 dark:text-sky-300"
                title={message.ai_sentiment_reason || 'AI-inferred sentiment'}
              >
                AI est: {message.ai_sentiment.replace('_', ' ')}
              </span>
            )}
            {message.metadata?.tool_trace && message.metadata.tool_trace.length > 1 && (
              <span
                className="ml-1 rounded-full bg-emerald-50 dark:bg-emerald-950/60 border border-emerald-200 dark:border-emerald-800 px-2 py-0.5 text-[10px] text-emerald-700 dark:text-emerald-300"
                title={`Multi-step query tools: ${message.metadata.tool_trace.join(', ')}`}
              >
                {message.metadata.tool_trace.length} tools
              </span>
            )}
          </div>

          <div className="flex items-center gap-2">
            {message.total_tokens > 0 && (
              <button
                type="button"
                onClick={() => setShowTokens((v) => !v)}
                className="inline-flex items-center gap-1 rounded-full bg-slate-100 dark:bg-[#111b21] px-2 py-0.5 text-[11px] font-mono text-slate-700 dark:text-slate-300 hover:bg-slate-200 dark:hover:bg-[#2a3942] transition-colors"
                title="View stage-wise token & estimated cost breakdown"
              >
                <Cpu className="h-3 w-3 text-slate-500 dark:text-slate-400" />
                {message.input_tokens}/{message.output_tokens} tok · ${message.estimated_cost_usd.toFixed(5)}
              </button>
            )}
            <button
              type="button"
              onClick={handleCopy}
              className="rounded-md p-1 text-slate-400 hover:bg-slate-100 dark:hover:bg-[#2a3942] hover:text-slate-700 dark:hover:text-slate-200 transition-colors"
              title={copied ? 'Copied!' : 'Copy response'}
              aria-label="Copy response"
            >
              {copied ? <Check className="h-3 w-3 text-emerald-600 dark:text-emerald-400" /> : <Copy className="h-3 w-3" />}
            </button>
            <span>{formatTime(message.created_at)}</span>
          </div>
        </div>

        {/* Inline Query-Level Stage Token Breakdown */}
        {showTokens && hasStages && (
          <div className="rounded-lg bg-slate-50 dark:bg-[#111b21] border border-slate-200 dark:border-[#2a3942] p-2.5 text-[11px] space-y-1 animate-wa-fade">
            <div className="font-semibold text-slate-700 dark:text-slate-200 flex flex-wrap justify-between gap-2">
              <span>
                {isLocalOllama
                  ? 'Stage Breakdown (Local Ollama: $0.00 actual)'
                  : 'Stage Breakdown (Provider reported)'}
              </span>
              <span className="text-emerald-700 dark:text-emerald-400">
                {isLocalOllama ? 'API-equiv' : 'Est. billed'}: ${message.estimated_cost_usd.toFixed(5)}
              </span>
            </div>
            {message.stages.map((st, idx) => (
              <div key={idx} className="flex flex-wrap justify-between gap-2 text-slate-600 dark:text-slate-300">
                <span className="font-medium">
                  {STAGE_LABELS[st.stage] ?? st.stage}
                </span>
                <span className="font-mono text-slate-500 dark:text-slate-400">
                  {st.input_tokens} in / {st.output_tokens} out · ${st.estimated_cost_usd.toFixed(5)}
                </span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
};
