import React, { useMemo, useState } from 'react';
import {
  ArrowLeft,
  BarChart3,
  Calendar,
  ChevronDown,
  Coins,
  Cpu,
  Download,
  MessageSquare,
  RefreshCw,
  Users,
} from 'lucide-react';
import type { AnalyticsData, FeedbackValue, SentimentBucket } from '../types';

interface Props {
  data: AnalyticsData | null;
  loading: boolean;
  daysFilter: number | null;
  onDaysChange: (days: number | null) => void;
  onRefresh: () => void;
  onOpenConversation: (conversationId: string) => void;
  onBackToChat: () => void;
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

const SENTIMENT_META: Record<FeedbackValue, { label: string; color: string; bg: string }> = {
  happy: {
    label: 'Happy',
    color: '#22c55e',
    bg: 'bg-emerald-100 text-emerald-800 dark:bg-emerald-950/70 dark:text-emerald-300',
  },
  neutral: {
    label: 'Neutral',
    color: '#f59e0b',
    bg: 'bg-amber-100 text-amber-800 dark:bg-amber-950/70 dark:text-amber-300',
  },
  not_happy: {
    label: 'Not happy',
    color: '#ef4444',
    bg: 'bg-rose-100 text-rose-800 dark:bg-rose-950/70 dark:text-rose-300',
  },
};

const DonutChart: React.FC<{ bucket: SentimentBucket }> = ({ bucket }) => {
  const total = Math.max(1, bucket.total);
  const segments = [
    { key: 'happy' as const, count: bucket.happy, color: '#22c55e' },
    { key: 'neutral' as const, count: bucket.neutral, color: '#f59e0b' },
    { key: 'not_happy' as const, count: bucket.not_happy, color: '#ef4444' },
  ];

  const radius = 44;
  const circumference = 2 * Math.PI * radius;
  let offsetAcc = 0;

  return (
    <div className="flex flex-col sm:flex-row items-center gap-4 sm:gap-5">
      <div className="relative h-28 w-28 shrink-0">
        <svg viewBox="0 0 112 112" className="h-full w-full -rotate-90">
          <circle
            cx="56"
            cy="56"
            r={radius}
            fill="transparent"
            className="stroke-slate-200 dark:stroke-[#2a3942]"
            strokeWidth="14"
          />
          {bucket.total > 0 &&
            segments.map((seg) => {
              const frac = seg.count / total;
              const dash = frac * circumference;
              const el = (
                <circle
                  key={seg.key}
                  cx="56"
                  cy="56"
                  r={radius}
                  fill="transparent"
                  stroke={seg.color}
                  strokeWidth="14"
                  strokeDasharray={`${dash} ${circumference}`}
                  strokeDashoffset={-offsetAcc}
                />
              );
              offsetAcc += dash;
              return el;
            })}
        </svg>
        <div className="absolute inset-0 flex flex-col items-center justify-center">
          <span className="text-lg font-bold text-slate-900 dark:text-[#e9edef]">{bucket.total}</span>
          <span className="text-[10px] text-slate-500 dark:text-slate-300">Responses</span>
        </div>
      </div>

      <div className="space-y-1.5 w-full sm:flex-1">
        {segments.map((seg) => {
          const pct = bucket.total > 0 ? Math.round((seg.count / bucket.total) * 100) : 0;
          return (
            <div key={seg.key} className="flex items-center justify-between text-xs">
              <div className="flex items-center gap-2">
                <span className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: seg.color }} />
                <span className="text-slate-700 dark:text-slate-200">{SENTIMENT_META[seg.key].label}</span>
              </div>
              <span className="font-semibold text-slate-900 dark:text-[#e9edef]">
                {pct}% <span className="font-normal text-slate-400">({seg.count})</span>
              </span>
            </div>
          );
        })}
      </div>
    </div>
  );
};

export const AnalyticsDashboard: React.FC<Props> = ({
  data,
  loading,
  daysFilter,
  onDaysChange,
  onRefresh,
  onOpenConversation,
  onBackToChat,
}) => {
  const [sentimentView, setSentimentView] = useState<'combined' | 'human_provided' | 'ai_evaluated'>('combined');

  const activeBucket = useMemo(() => {
    if (!data) return { happy: 0, neutral: 0, not_happy: 0, total: 0 };
    return data.sentiment_distribution[sentimentView];
  }, [data, sentimentView]);

  const trendChart = useMemo(() => {
    const pts = data?.token_trend || [];
    if (pts.length === 0) return null;
    const maxTok = Math.max(100, ...pts.map((p) => p.total_tokens));
    const width = 460;
    const height = 130;
    const padX = 24;
    const padY = 16;
    const stepX = pts.length > 1 ? (width - padX * 2) / (pts.length - 1) : 0;

    const coords = pts.map((p, idx) => {
      const x = pts.length === 1 ? width / 2 : padX + idx * stepX;
      const y = height - padY - (p.total_tokens / maxTok) * (height - padY * 2);
      return { x, y, ...p };
    });

    const linePath = coords.map((c, i) => `${i === 0 ? 'M' : 'L'} ${c.x} ${c.y}`).join(' ');
    return { coords, linePath, width, height };
  }, [data]);

  return (
    <div className="flex-1 overflow-y-auto bg-[#f4f5f4] dark:bg-[#111b21] animate-wa-fade">
      {/* Cohesive WhatsApp-Emerald Header */}
      <div className="min-h-16 py-2.5 sm:py-0 sm:h-16 bg-[#075E54] dark:bg-[#202c33] text-white px-4 sm:px-6 flex items-center shadow-sm border-b border-transparent dark:border-[#2a3942]">
        <div className="w-full max-w-7xl mx-auto flex flex-wrap items-center justify-between gap-2.5">
          <div className="flex items-center gap-2.5 sm:gap-3 min-w-0">
            <button
              type="button"
              onClick={onBackToChat}
              className="rounded-lg bg-white/10 p-2 hover:bg-white/20 active:scale-95 transition-all shrink-0"
              title="Back to WhatsApp Chat"
            >
              <ArrowLeft className="h-4 w-4" />
            </button>
            <div className="min-w-0">
              <h1 className="text-sm sm:text-lg font-bold tracking-tight flex items-center gap-2 truncate">
                <BarChart3 className="h-4 w-4 sm:h-5 sm:w-5 text-emerald-300 shrink-0" />
                Agent Analytics Dashboard
                {data?.is_demo && (
                  <span className="rounded-full bg-amber-400/20 border border-amber-300/40 px-2 py-0.5 text-[10px] font-semibold text-amber-200">
                    Demo Data
                  </span>
                )}
              </h1>
              <p className="hidden sm:block text-[11px] text-emerald-100/80 dark:text-slate-300 truncate">
                Interactions, Human vs AI sentiment, token consumption &amp; estimated costs
              </p>
            </div>
          </div>

          <div className="flex items-center gap-1.5 sm:gap-2 shrink-0">
            <div className="relative inline-flex items-center">
              <Calendar className="pointer-events-none absolute left-2.5 h-3.5 w-3.5 text-emerald-100" />
              <select
                value={daysFilter === null ? 'all' : String(daysFilter)}
                onChange={(e) => onDaysChange(e.target.value === 'all' ? null : Number(e.target.value))}
                aria-label="Filter analytics time range"
                className="appearance-none cursor-pointer rounded-lg bg-white/15 hover:bg-white/25 border border-white/20 pl-7 sm:pl-8 pr-7 sm:pr-8 py-1.5 text-xs font-semibold text-white shadow-xs transition-colors focus:outline-none focus:ring-2 focus:ring-emerald-400"
              >
                <option value="all" className="bg-white text-slate-900">All Time</option>
                <option value="7" className="bg-white text-slate-900">Last 7 Days</option>
                <option value="30" className="bg-white text-slate-900">Last 30 Days</option>
              </select>
              <ChevronDown className="pointer-events-none absolute right-2 h-3.5 w-3.5 text-emerald-100" />
            </div>
            <button
              type="button"
              onClick={onRefresh}
              disabled={loading}
              className="inline-flex items-center gap-1.5 rounded-lg bg-[#00A884] px-2.5 sm:px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#008f70] active:scale-95 disabled:opacity-50 transition-all"
              title="Refresh analytics"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${loading ? 'animate-spin' : ''}`} />
              <span className="hidden sm:inline">Refresh</span>
            </button>
            {data && (
              <button
                type="button"
                onClick={() => {
                  const blob = new Blob([JSON.stringify(data, null, 2)], { type: 'application/json' });
                  const url = URL.createObjectURL(blob);
                  const a = document.createElement('a');
                  a.href = url;
                  a.download = `alumnx-analytics-${new Date().toISOString().slice(0, 10)}.json`;
                  a.click();
                  URL.revokeObjectURL(url);
                }}
                className="inline-flex items-center gap-1.5 rounded-lg bg-white/15 border border-white/20 px-2.5 sm:px-3 py-1.5 text-xs font-semibold text-white hover:bg-white/25 active:scale-95 transition-all"
                title="Download analytics snapshot as JSON"
              >
                <Download className="h-3.5 w-3.5" />
                <span className="hidden sm:inline">Export</span>
              </button>
            )}
          </div>
        </div>
      </div>

      <div className="max-w-7xl mx-auto p-3.5 sm:p-6 space-y-4 sm:space-y-5">
        {!data ? (
          <div className="rounded-2xl bg-white dark:bg-[#202c33] p-12 text-center text-sm text-slate-500 dark:text-slate-300 shadow-sm border border-slate-200 dark:border-[#2a3942]">
            Loading analytics...
          </div>
        ) : (
          <>
            {data.is_demo && (
              <div className="rounded-xl bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-800/70 px-4 py-2.5 text-xs text-amber-900 dark:text-amber-200 flex items-center justify-between gap-2">
                <span>
                  <strong>Synthetic Demo Analytics:</strong> Showing illustrative sample metrics so evaluators can explore the dashboard without exposing private user data. Sign in as an admin to view live production analytics.
                </span>
              </div>
            )}

            {/* KPI Row */}
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
              <div className="rounded-2xl bg-white dark:bg-[#202c33] p-4 shadow-sm border border-slate-200/80 dark:border-[#2a3942] flex items-center gap-3.5">
                <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-emerald-50 dark:bg-emerald-950/60 text-[#075E54] dark:text-emerald-300">
                  <Users className="h-5 w-5" />
                </div>
                <div>
                  <div className="text-xs text-slate-500 dark:text-slate-400">Total Conversations</div>
                  <div className="text-2xl font-bold text-slate-900 dark:text-[#e9edef]">{data.kpis.total_conversations}</div>
                  <div className="text-[11px] text-slate-400">{data.kpis.resumes_analyzed} resumes analyzed</div>
                </div>
              </div>

              <div className="rounded-2xl bg-white dark:bg-[#202c33] p-4 shadow-sm border border-slate-200/80 dark:border-[#2a3942] flex items-center gap-3.5">
                <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-sky-50 dark:bg-sky-950/60 text-sky-600 dark:text-sky-300">
                  <MessageSquare className="h-5 w-5" />
                </div>
                <div>
                  <div className="text-xs text-slate-500 dark:text-slate-400">Total Queries</div>
                  <div className="text-2xl font-bold text-slate-900 dark:text-[#e9edef]">{data.kpis.total_queries}</div>
                  <div className="text-[11px] text-slate-400">{data.kpis.total_responses} assistant responses</div>
                </div>
              </div>

              <div className="rounded-2xl bg-white dark:bg-[#202c33] p-4 shadow-sm border border-slate-200/80 dark:border-[#2a3942] flex items-center gap-3.5">
                <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-teal-50 dark:bg-teal-950/60 text-teal-700 dark:text-teal-300">
                  <Cpu className="h-5 w-5" />
                </div>
                <div>
                  <div className="text-xs text-slate-500 dark:text-slate-400">Total Tokens</div>
                  <div className="text-2xl font-bold text-slate-900 dark:text-[#e9edef]">
                    {data.kpis.total_tokens.toLocaleString()}
                  </div>
                  <div className="text-[11px] text-slate-400">
                    {data.kpis.total_input_tokens.toLocaleString()} in / {data.kpis.total_output_tokens.toLocaleString()} out
                    {(data.kpis.cache_hit_pct ?? 0) > 0 && ` · ${data.kpis.cache_hit_pct}% cached`}
                  </div>
                </div>
              </div>

              <div className="rounded-2xl bg-white dark:bg-[#202c33] p-4 shadow-sm border border-slate-200/80 dark:border-[#2a3942] flex items-center gap-3.5">
                <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-emerald-50 dark:bg-emerald-950/60 text-emerald-600 dark:text-emerald-300">
                  <Coins className="h-5 w-5" />
                </div>
                <div>
                  <div className="text-xs text-slate-500 dark:text-slate-400">Estimated Cost (API-equiv)</div>
                  <div className="text-2xl font-bold text-slate-900 dark:text-[#e9edef]">
                    ${data.kpis.estimated_cost_usd.toFixed(4)}
                  </div>
                  <div className="text-[11px] text-emerald-700 dark:text-emerald-400 font-medium">
                    {(data.kpis.actual_cost_usd ?? 0) > 0
                      ? `Billed est: $${(data.kpis.actual_cost_usd ?? 0).toFixed(4)} · ${data.kpis.mcp_calls ?? 0} MCP calls`
                      : `Local actual spend: $0.00 · ${data.kpis.mcp_calls ?? 0} MCP calls`}
                  </div>
                </div>
              </div>
            </div>

            {/* Middle 3 Cards */}
            <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
              {/* Question Types */}
              <div className="rounded-2xl bg-white dark:bg-[#202c33] p-5 shadow-sm border border-slate-200/80 dark:border-[#2a3942] space-y-4">
                <h2 className="text-sm font-semibold text-slate-900 dark:text-[#e9edef]">Question Types</h2>
                {data.kpis.total_queries === 0 ? (
                  <p className="text-xs text-slate-400 py-8 text-center">No user queries recorded yet.</p>
                ) : (
                  <div className="space-y-3">
                    {data.question_types.map((qt) => (
                      <div key={qt.category} className="space-y-1">
                        <div className="flex justify-between text-xs">
                          <span className="text-slate-700 dark:text-slate-300 font-medium">{qt.category}</span>
                          <span className="text-slate-600 dark:text-slate-300 font-semibold">
                            {qt.percentage}% <span className="font-normal text-slate-400">({qt.count})</span>
                          </span>
                        </div>
                        <div className="h-2 rounded-full bg-slate-100 dark:bg-[#111b21] overflow-hidden">
                          <div
                            className="h-full rounded-full bg-[#00A884] transition-all duration-300"
                            style={{ width: `${qt.percentage}%` }}
                          />
                        </div>
                      </div>
                    ))}
                  </div>
                )}
              </div>

              {/* Sentiment Distribution */}
              <div className="rounded-2xl bg-white dark:bg-[#202c33] p-5 shadow-sm border border-slate-200/80 dark:border-[#2a3942] space-y-4">
                <div className="flex items-center justify-between gap-2">
                  <h2 className="text-sm font-semibold text-slate-900 dark:text-[#e9edef]">Sentiment Distribution</h2>
                  <div className="inline-flex rounded-lg bg-slate-100 dark:bg-[#111b21] p-0.5 text-[11px]">
                    {(
                      [
                        { id: 'combined', label: 'All' },
                        { id: 'human_provided', label: 'Human' },
                        { id: 'ai_evaluated', label: 'AI' },
                      ] as const
                    ).map((tab) => (
                      <button
                        key={tab.id}
                        type="button"
                        onClick={() => setSentimentView(tab.id)}
                        className={`rounded-md px-2 py-0.5 font-medium transition-colors ${
                          sentimentView === tab.id
                            ? 'bg-white dark:bg-[#2a3942] text-slate-900 dark:text-white shadow-xs'
                            : 'text-slate-500 dark:text-slate-400 hover:text-slate-800 dark:hover:text-white'
                        }`}
                      >
                        {tab.label}
                      </button>
                    ))}
                  </div>
                </div>
                <DonutChart bucket={activeBucket} />
              </div>

              {/* Feedback Source Differentiation */}
              <div className="rounded-2xl bg-white dark:bg-[#202c33] p-5 shadow-sm border border-slate-200/80 dark:border-[#2a3942] space-y-4">
                <div>
                  <h2 className="text-sm font-semibold text-slate-900 dark:text-[#e9edef]">Feedback Source</h2>
                  <p className="text-[11px] text-slate-500 dark:text-slate-400">
                    Explicitly differentiates Human Provided ratings vs Ollama AI-Evaluated sentiment
                  </p>
                </div>

                <div className="space-y-4 pt-1">
                  <div className="space-y-1.5">
                    <div className="flex justify-between text-xs">
                      <span className="font-medium text-emerald-800 dark:text-emerald-300">Human Provided</span>
                      <span className="font-bold text-slate-900 dark:text-[#e9edef]">
                        {data.feedback_source.human_pct}% ({data.feedback_source.human_provided})
                      </span>
                    </div>
                    <div className="h-3 rounded-full bg-slate-100 dark:bg-[#111b21] overflow-hidden">
                      <div
                        className="h-full rounded-full bg-[#00A884] transition-all duration-300"
                        style={{ width: `${data.feedback_source.human_pct}%` }}
                      />
                    </div>
                  </div>

                  <div className="space-y-1.5">
                    <div className="flex justify-between text-xs">
                      <span className="font-medium text-sky-700 dark:text-sky-300">AI Evaluated (Ollama)</span>
                      <span className="font-bold text-slate-900 dark:text-[#e9edef]">
                        {data.feedback_source.ai_pct}% ({data.feedback_source.ai_evaluated})
                      </span>
                    </div>
                    <div className="h-3 rounded-full bg-slate-100 dark:bg-[#111b21] overflow-hidden">
                      <div
                        className="h-full rounded-full bg-sky-500 transition-all duration-300"
                        style={{ width: `${data.feedback_source.ai_pct}%` }}
                      />
                    </div>
                  </div>
                </div>
              </div>
            </div>

            {/* Token Trend & Stage Breakdown */}
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
              <div className="rounded-2xl bg-white dark:bg-[#202c33] p-5 shadow-sm border border-slate-200/80 dark:border-[#2a3942] space-y-3">
                <h2 className="text-sm font-semibold text-slate-900 dark:text-[#e9edef]">Token Usage & Cost Trend</h2>
                {!trendChart ? (
                  <p className="text-xs text-slate-400 py-10 text-center">No token activity logged yet.</p>
                ) : (
                  <div className="space-y-2">
                    <svg viewBox={`0 0 ${trendChart.width} ${trendChart.height}`} className="w-full h-36">
                      <path
                        d={trendChart.linePath}
                        fill="none"
                        stroke="#00A884"
                        strokeWidth="2.5"
                        strokeLinecap="round"
                      />
                      {trendChart.coords.map((c, i) => (
                        <g key={i}>
                          <circle cx={c.x} cy={c.y} r="4" fill="#075E54" stroke="#fff" strokeWidth="1.5" />
                          <text
                            x={c.x}
                            y={trendChart.height - 2}
                            textAnchor="middle"
                            className="fill-slate-400 text-[9px]"
                          >
                            {c.date.slice(5)}
                          </text>
                        </g>
                      ))}
                    </svg>
                    <div className="flex flex-wrap gap-3 text-[11px] text-slate-500 dark:text-slate-400">
                      {data.token_trend.slice(-5).map((pt) => (
                        <span key={pt.date} className="rounded bg-slate-50 dark:bg-[#111b21] px-2 py-0.5 border border-slate-200 dark:border-[#2a3942]">
                          {pt.date}: {pt.total_tokens.toLocaleString()} tok (${pt.estimated_cost_usd.toFixed(4)})
                        </span>
                      ))}
                    </div>
                  </div>
                )}
              </div>

              <div className="rounded-2xl bg-white dark:bg-[#202c33] p-5 shadow-sm border border-slate-200/80 dark:border-[#2a3942] space-y-3">
                <h2 className="text-sm font-semibold text-slate-900 dark:text-[#e9edef]">Stage-wise Token Consumption</h2>
                {data.stage_breakdown.length === 0 ? (
                  <p className="text-xs text-slate-400 py-10 text-center">No stages logged yet.</p>
                ) : (
                  <div className="overflow-x-auto">
                    <table className="w-full min-w-[640px] text-left text-xs">
                      <thead className="border-b border-slate-200 dark:border-[#2a3942] text-slate-500 dark:text-slate-400">
                        <tr>
                          <th className="py-1.5 font-medium">Stage</th>
                          <th className="py-1.5 font-medium text-right">Calls</th>
                          <th className="py-1.5 font-medium text-right">Tokens (In/Out)</th>
                          <th className="py-1.5 font-medium text-right">Est. Cost</th>
                        </tr>
                      </thead>
                      <tbody className="divide-y divide-slate-100 dark:divide-[#2a3942]">
                        {data.stage_breakdown.map((st) => (
                          <tr key={st.stage}>
                            <td className="py-2 font-medium text-slate-800 dark:text-[#e9edef]">
                              {STAGE_LABELS[st.stage] ?? st.stage}
                            </td>
                            <td className="py-2 text-right text-slate-600 dark:text-slate-300">{st.calls}</td>
                            <td className="py-2 text-right font-mono text-slate-700 dark:text-slate-300">
                              {st.input_tokens.toLocaleString()} / {st.output_tokens.toLocaleString()}
                            </td>
                            <td className="py-2 text-right font-mono text-emerald-700 dark:text-emerald-400">
                              ${st.estimated_cost_usd.toFixed(5)}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            </div>

            {/* Provider / Model & Cache Economics */}
            {data.provider_breakdown && data.provider_breakdown.length > 0 && (
              <div className="rounded-2xl bg-white dark:bg-[#202c33] p-5 shadow-sm border border-slate-200/80 dark:border-[#2a3942] space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <h2 className="text-sm font-semibold text-slate-900 dark:text-[#e9edef]">Provider, Model &amp; Cache Breakdown</h2>
                  <span className="text-xs text-slate-500 dark:text-slate-400">
                    Cached: {(data.kpis.total_cached_input_tokens ?? 0).toLocaleString()} · Writes: {(data.kpis.total_cache_write_tokens ?? 0).toLocaleString()} · Avg latency: {data.kpis.avg_latency_ms ?? 0} ms
                  </span>
                </div>
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[640px] text-left text-xs">
                    <thead className="border-b border-slate-200 dark:border-[#2a3942] text-slate-500 dark:text-slate-400">
                      <tr>
                        <th className="py-1.5 font-medium">Provider / Model</th>
                        <th className="py-1.5 font-medium text-right">Calls</th>
                        <th className="py-1.5 font-medium text-right">Input</th>
                        <th className="py-1.5 font-medium text-right">Cached</th>
                        <th className="py-1.5 font-medium text-right">Cache Writes</th>
                        <th className="py-1.5 font-medium text-right">Output</th>
                        <th className="py-1.5 font-medium text-right">Hit %</th>
                        <th className="py-1.5 font-medium text-right">Est. USD</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 dark:divide-[#2a3942]">
                      {data.provider_breakdown.map((p) => (
                        <tr key={`${p.provider}-${p.model}`}>
                          <td className="py-2 font-medium text-slate-800 dark:text-[#e9edef]">
                            <span className="uppercase text-[10px] rounded bg-slate-100 dark:bg-[#111b21] px-1.5 py-0.5 mr-2 text-slate-600 dark:text-slate-300">
                              {p.provider}
                            </span>
                            {p.model}
                          </td>
                          <td className="py-2 text-right text-slate-600 dark:text-slate-300">{p.calls}</td>
                          <td className="py-2 text-right font-mono text-slate-700 dark:text-slate-300">{p.input_tokens.toLocaleString()}</td>
                          <td className="py-2 text-right font-mono text-emerald-700 dark:text-emerald-400">{p.cached_input_tokens.toLocaleString()}</td>
                          <td className="py-2 text-right font-mono text-slate-600 dark:text-slate-400">{p.cache_write_tokens.toLocaleString()}</td>
                          <td className="py-2 text-right font-mono text-slate-700 dark:text-slate-300">{p.output_tokens.toLocaleString()}</td>
                          <td className="py-2 text-right font-semibold text-emerald-700 dark:text-emerald-400">{p.cache_hit_pct}%</td>
                          <td className="py-2 text-right font-mono text-emerald-700 dark:text-emerald-400">${p.estimated_cost_usd.toFixed(5)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {/* Recent Conversations Table */}
            <div className="rounded-2xl bg-white dark:bg-[#202c33] p-5 shadow-sm border border-slate-200/80 dark:border-[#2a3942] space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold text-slate-900 dark:text-[#e9edef]">Recent Conversations</h2>
                <span className="text-xs text-slate-400">Click any row to open conversation</span>
              </div>

              {data.recent_conversations.length === 0 ? (
                <p className="text-xs text-slate-400 py-8 text-center">
                  Start a chat or upload a resume to populate conversation analytics.
                </p>
              ) : (
                <div className="overflow-x-auto">
                  <table className="w-full min-w-[640px] text-left text-xs">
                    <thead className="border-b border-slate-200 dark:border-[#2a3942] text-slate-500 dark:text-slate-400">
                      <tr>
                        <th className="py-2 pr-3 font-medium">#</th>
                        <th className="py-2 pr-3 font-medium">User Question (Sample)</th>
                        <th className="py-2 pr-3 font-medium">Category</th>
                        <th className="py-2 pr-3 font-medium">Feedback / Sentiment</th>
                        <th className="py-2 pr-3 font-medium">Feedback Source</th>
                        <th className="py-2 pr-3 font-medium text-right">Tokens (In / Out)</th>
                        <th className="py-2 font-medium text-right">Est. Cost</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-slate-100 dark:divide-[#2a3942]">
                      {data.recent_conversations.map((conv, idx) => {
                        const meta = SENTIMENT_META[conv.sentiment] || SENTIMENT_META.neutral;
                        return (
                          <tr
                            key={conv.conversation_id}
                            onClick={() => {
                              if (!data.is_demo) onOpenConversation(conv.conversation_id);
                            }}
                            className={`${data.is_demo ? '' : 'cursor-pointer hover:bg-slate-50 dark:hover:bg-[#2a3942]/70'} transition-colors`}
                          >
                            <td className="py-2.5 pr-3 text-slate-400">{idx + 1}</td>
                            <td className="py-2.5 pr-3 font-medium text-slate-900 dark:text-[#e9edef] max-w-xs truncate">
                              {conv.sample_question}
                            </td>
                            <td className="py-2.5 pr-3">
                              <span className="rounded-md bg-slate-100 dark:bg-[#111b21] px-2 py-0.5 text-[11px] text-slate-700 dark:text-slate-300">
                                {conv.category}
                              </span>
                            </td>
                            <td className="py-2.5 pr-3">
                              <span className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${meta.bg}`}>
                                {meta.label}
                              </span>
                            </td>
                            <td className="py-2.5 pr-3">
                              <span
                                className={`rounded-full px-2 py-0.5 text-[11px] font-semibold ${
                                  conv.feedback_source === 'Human Provided'
                                    ? 'bg-emerald-50 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800'
                                    : 'bg-sky-50 dark:bg-sky-950/60 text-sky-700 dark:text-sky-300 border border-sky-200 dark:border-sky-800'
                                }`}
                              >
                                {conv.feedback_source}
                              </span>
                            </td>
                            <td className="py-2.5 pr-3 text-right font-mono text-slate-700 dark:text-slate-300">
                              {conv.input_tokens.toLocaleString()} / {conv.output_tokens.toLocaleString()}
                            </td>
                            <td className="py-2.5 text-right font-mono text-emerald-700 dark:text-emerald-400">
                              ${conv.estimated_cost_usd.toFixed(5)}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          </>
        )}
      </div>
    </div>
  );
};
