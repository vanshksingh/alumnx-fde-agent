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
  X,
} from 'lucide-react';
import type { AnalyticsData, FeedbackValue, SentimentBucket } from '../types';
import { getCategoryBadgeClass } from '../utils/categoryStyle';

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

const DonutChart: React.FC<{
  bucket: SentimentBucket;
  selectedSentiment: FeedbackValue | null;
  onSelectSentiment: (value: FeedbackValue) => void;
}> = ({ bucket, selectedSentiment, onSelectSentiment }) => {
  const [hovered, setHovered] = useState<FeedbackValue | null>(null);
  const total = Math.max(1, bucket.total);
  const segments = [
    { key: 'happy' as const, count: bucket.happy, color: '#10b981', barCls: 'bg-emerald-500' },
    { key: 'neutral' as const, count: bucket.neutral, color: '#f59e0b', barCls: 'bg-amber-500' },
    { key: 'not_happy' as const, count: bucket.not_happy, color: '#ef4444', barCls: 'bg-rose-500' },
  ];

  const activeKey = hovered || selectedSentiment;
  const activeCount = activeKey ? bucket[activeKey] : bucket.total;
  const activePct = bucket.total > 0 ? Math.round((activeCount / bucket.total) * 100) : 0;
  const activeLabel = activeKey ? SENTIMENT_META[activeKey].label : 'Total';

  const radius = 44;
  const circumference = 2 * Math.PI * radius;
  let offsetAcc = 0;

  return (
    <div className="space-y-4" onMouseLeave={() => setHovered(null)}>
      {/* Centered Donut */}
      <div className="flex items-center justify-center pt-1">
        <div className="relative h-32 w-32 shrink-0">
          <svg viewBox="0 0 112 112" className="h-full w-full -rotate-90">
            <circle
              cx="56"
              cy="56"
              r={radius}
              fill="none"
              className="stroke-slate-100 dark:stroke-[#111b21]"
              strokeWidth="12"
              pointerEvents="none"
            />
            {bucket.total > 0 &&
              segments.map((seg) => {
                const frac = seg.count / total;
                const dash = frac * circumference;
                const isHighlighted = !activeKey || activeKey === seg.key;
                const isActive = activeKey === seg.key;
                const el = (
                  <circle
                    key={seg.key}
                    cx="56"
                    cy="56"
                    r={radius}
                    fill="none"
                    stroke={seg.color}
                    strokeWidth={isActive ? 14 : 12}
                    strokeDasharray={`${dash} ${circumference}`}
                    strokeDashoffset={-offsetAcc}
                    opacity={isHighlighted ? 1 : 0.25}
                    pointerEvents="stroke"
                    className="cursor-pointer transition-all duration-200"
                    onMouseEnter={() => setHovered(seg.key)}
                    onClick={() => onSelectSentiment(seg.key)}
                  />
                );
                offsetAcc += dash;
                return el;
              })}
          </svg>
          <div className="pointer-events-none absolute inset-0 flex flex-col items-center justify-center px-5 text-center">
            <span className="text-xl font-bold leading-none text-slate-900 dark:text-[#e9edef] tabular-nums">
              {activeKey ? `${activePct}%` : activeCount}
            </span>
            <span className="mt-1 text-[10px] font-medium leading-tight uppercase tracking-wider text-slate-500 dark:text-slate-400">
              {activeLabel}
            </span>
            {activeKey && (
              <span className="mt-0.5 text-[10px] leading-none text-slate-400 dark:text-slate-500 tabular-nums">
                {activeCount} of {bucket.total}
              </span>
            )}
          </div>
        </div>
      </div>

      {/* Proportional stacked bar */}
      <div className="flex h-2 w-full overflow-hidden rounded-full bg-slate-100 dark:bg-[#111b21] gap-px">
        {bucket.total > 0 &&
          segments.map((seg) => {
            if (seg.count <= 0) return null;
            const pct = (seg.count / bucket.total) * 100;
            const dimmed = activeKey && activeKey !== seg.key;
            return (
              <button
                key={seg.key}
                type="button"
                aria-label={`${SENTIMENT_META[seg.key].label}: ${Math.round(pct)}%`}
                onMouseEnter={() => setHovered(seg.key)}
                onClick={() => onSelectSentiment(seg.key)}
                style={{ width: `${pct}%` }}
                className={`h-full ${seg.barCls} transition-opacity duration-200 ${
                  dimmed ? 'opacity-25' : 'opacity-100'
                }`}
              />
            );
          })}
      </div>

      {/* Clickable full-width legend rows */}
      <div className="space-y-1.5">
        {segments.map((seg) => {
          const pct = bucket.total > 0 ? Math.round((seg.count / bucket.total) * 100) : 0;
          const isSelected = selectedSentiment === seg.key;
          const isHovered = hovered === seg.key;
          return (
            <button
              key={seg.key}
              type="button"
              onMouseEnter={() => setHovered(seg.key)}
              onClick={() => onSelectSentiment(seg.key)}
              className={`w-full min-w-0 flex items-center justify-between gap-2 text-xs rounded-lg px-2.5 py-1.5 transition-all ${
                isSelected
                  ? 'bg-emerald-50/80 dark:bg-[#2a3942] ring-1 ring-emerald-500/40'
                  : isHovered
                    ? 'bg-slate-50 dark:bg-[#111b21]/80'
                    : 'hover:bg-slate-50 dark:hover:bg-[#111b21]/60'
              }`}
              title={`Click to filter conversations by ${SENTIMENT_META[seg.key].label}`}
            >
              <div className="flex items-center gap-2 min-w-0">
                <span className="h-2.5 w-2.5 shrink-0 rounded-full" style={{ backgroundColor: seg.color }} />
                <span className="font-medium text-slate-700 dark:text-slate-200 whitespace-nowrap">
                  {SENTIMENT_META[seg.key].label}
                </span>
              </div>
              <div className="flex items-center gap-1.5 shrink-0 tabular-nums whitespace-nowrap">
                <span className="font-semibold text-slate-900 dark:text-[#e9edef]">{pct}%</span>
                <span className="text-[11px] text-slate-400">({seg.count})</span>
              </div>
            </button>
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
  const [selectedCategory, setSelectedCategory] = useState<string | null>(null);
  const [selectedSentiment, setSelectedSentiment] = useState<FeedbackValue | null>(null);
  const [selectedSource, setSelectedSource] = useState<'Human Provided' | 'AI Evaluated' | null>(null);
  const [hoveredTrendIdx, setHoveredTrendIdx] = useState<number | null>(null);

  const activeBucket = useMemo(() => {
    if (!data) return { happy: 0, neutral: 0, not_happy: 0, total: 0 };
    return data.sentiment_distribution[sentimentView];
  }, [data, sentimentView]);

  const filteredConversations = useMemo(() => {
    const list = data?.recent_conversations || [];
    return list.filter((conv) => {
      if (selectedCategory && conv.category !== selectedCategory) return false;
      if (selectedSentiment && conv.sentiment !== selectedSentiment) return false;
      if (selectedSource && conv.feedback_source !== selectedSource) return false;
      return true;
    });
  }, [data, selectedCategory, selectedSentiment, selectedSource]);

  const hasActiveFilters = Boolean(selectedCategory || selectedSentiment || selectedSource);

  const clearFilters = () => {
    setSelectedCategory(null);
    setSelectedSentiment(null);
    setSelectedSource(null);
  };

  const trendChart = useMemo(() => {
    const pts = data?.token_trend || [];
    if (pts.length === 0) return null;
    const maxTok = Math.max(100, ...pts.map((p) => p.total_tokens));
    const width = 460;
    const height = 148;
    const padX = 28;
    const padY = 20;
    const bottomY = height - padY - 10;
    const stepX = pts.length > 1 ? (width - padX * 2) / (pts.length - 1) : 0;

    const coords = pts.map((p, idx) => {
      const x = pts.length === 1 ? width / 2 : padX + idx * stepX;
      const y = bottomY - (p.total_tokens / maxTok) * (bottomY - padY);
      return { x, y, ...p };
    });

    const linePath = coords.map((c, i) => `${i === 0 ? 'M' : 'L'} ${c.x} ${c.y}`).join(' ');
    const areaPath =
      coords.length > 1
        ? `${linePath} L ${coords[coords.length - 1].x} ${bottomY} L ${coords[0].x} ${bottomY} Z`
        : '';
    return { coords, linePath, areaPath, width, height, bottomY };
  }, [data]);

  const inspectedPoint =
    trendChart && trendChart.coords.length > 0
      ? trendChart.coords[hoveredTrendIdx ?? trendChart.coords.length - 1]
      : null;

  return (
    <div className="flex-1 overflow-y-auto bg-[#f4f5f4] dark:bg-[#111b21] animate-wa-fade">
      {/* Cohesive WhatsApp-Emerald Header */}
      <div className="min-h-16 py-2.5 bg-[#075E54] dark:bg-[#202c33] text-white px-3.5 sm:px-6 flex items-center shadow-sm border-b border-transparent dark:border-[#2a3942]">
        <div className="w-full max-w-7xl mx-auto flex flex-col sm:flex-row sm:flex-wrap lg:flex-nowrap items-stretch sm:items-center justify-between gap-2.5">
          <div className="flex items-center gap-2.5 sm:gap-3 min-w-0 flex-1">
            <button
              type="button"
              onClick={onBackToChat}
              className="rounded-lg bg-white/10 p-2 hover:bg-white/20 active:scale-95 transition-all shrink-0"
              title="Back to WhatsApp Chat"
              aria-label="Back to chat"
            >
              <ArrowLeft className="h-4 w-4" />
            </button>
            <div className="min-w-0 flex-1">
              <h1 className="text-sm sm:text-base lg:text-lg font-bold tracking-tight flex items-center gap-1.5 sm:gap-2 min-w-0">
                <BarChart3 className="h-4 w-4 sm:h-5 sm:w-5 text-emerald-300 shrink-0" />
                <span className="truncate">Agent Analytics Dashboard</span>
                {data?.is_demo && (
                  <span className="shrink-0 whitespace-nowrap rounded-full bg-amber-400/20 border border-amber-300/40 px-2 py-0.5 text-[10px] font-semibold text-amber-200">
                    Demo Data
                  </span>
                )}
              </h1>
              <p className="hidden sm:block text-[11px] text-emerald-100/80 dark:text-slate-300 truncate">
                Click any category, sentiment, or feedback bar to filter conversations
              </p>
            </div>
          </div>

          <div className="flex items-center justify-end gap-2 shrink-0 w-full sm:w-auto">
            <div className="relative inline-flex items-center flex-1 sm:flex-initial min-w-0">
              <Calendar className="pointer-events-none absolute left-2.5 h-3.5 w-3.5 text-emerald-100 shrink-0" />
              <select
                value={daysFilter === null ? 'all' : String(daysFilter)}
                onChange={(e) => onDaysChange(e.target.value === 'all' ? null : Number(e.target.value))}
                aria-label="Filter analytics time range"
                className="w-full sm:w-auto h-8 appearance-none cursor-pointer rounded-lg bg-white/15 hover:bg-white/25 border border-white/20 pl-8 pr-7 text-xs font-semibold text-white shadow-xs transition-colors focus:outline-none focus:ring-2 focus:ring-emerald-400"
              >
                <option value="all" className="bg-white text-slate-900">All Time</option>
                <option value="7" className="bg-white text-slate-900">Last 7 Days</option>
                <option value="30" className="bg-white text-slate-900">Last 30 Days</option>
              </select>
              <ChevronDown className="pointer-events-none absolute right-2 h-3.5 w-3.5 text-emerald-100 shrink-0" />
            </div>
            <button
              type="button"
              onClick={onRefresh}
              disabled={loading}
              className="h-8 inline-flex items-center justify-center gap-1.5 rounded-lg bg-[#00A884] px-2.5 sm:px-3 text-xs font-semibold text-white hover:bg-[#008f70] active:scale-95 disabled:opacity-50 transition-all shrink-0"
              title="Refresh analytics"
              aria-label="Refresh analytics"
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
                className="h-8 inline-flex items-center justify-center gap-1.5 rounded-lg bg-white/15 border border-white/20 px-2.5 sm:px-3 text-xs font-semibold text-white hover:bg-white/25 active:scale-95 transition-all shrink-0"
                title="Download analytics snapshot as JSON"
                aria-label="Export analytics JSON"
              >
                <Download className="h-3.5 w-3.5" />
                <span className="hidden sm:inline">Export</span>
              </button>
            )}
          </div>
        </div>
      </div>

      <div className={`max-w-7xl mx-auto p-3.5 sm:p-6 space-y-4 sm:space-y-5 transition-opacity duration-200 ${loading && data ? 'opacity-75' : 'opacity-100'}`}>
        {!data ? (
          <div className="space-y-4 sm:space-y-5 animate-wa-fade" role="status" aria-live="polite" aria-label="Loading analytics">
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
              {[0, 1, 2, 3].map((i) => (
                <div
                  key={i}
                  className="alumnx-skeleton rounded-2xl bg-white dark:bg-[#202c33] p-4 shadow-sm border border-slate-200/80 dark:border-[#2a3942] flex items-center gap-3.5"
                >
                  <div className="h-11 w-11 shrink-0 rounded-xl bg-slate-200/70 dark:bg-[#111b21]" />
                  <div className="flex-1 space-y-2">
                    <div className="h-3 w-24 rounded bg-slate-200/70 dark:bg-[#111b21]" />
                    <div className="h-6 w-16 rounded bg-slate-200/80 dark:bg-[#2a3942]" />
                    <div className="h-2.5 w-28 rounded bg-slate-100 dark:bg-[#111b21]" />
                  </div>
                </div>
              ))}
            </div>

            <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">
              {[0, 1, 2].map((i) => (
                <div
                  key={i}
                  className="alumnx-skeleton rounded-2xl bg-white dark:bg-[#202c33] p-5 shadow-sm border border-slate-200/80 dark:border-[#2a3942] space-y-3"
                >
                  <div className="h-4 w-32 rounded bg-slate-200/80 dark:bg-[#2a3942]" />
                  {[0, 1, 2, 3].map((j) => (
                    <div key={j} className="space-y-1.5">
                      <div className="flex justify-between">
                        <div className="h-3 w-28 rounded bg-slate-200/60 dark:bg-[#111b21]" />
                        <div className="h-3 w-12 rounded bg-slate-200/60 dark:bg-[#111b21]" />
                      </div>
                      <div className="h-2 w-full rounded-full bg-slate-100 dark:bg-[#111b21]" />
                    </div>
                  ))}
                </div>
              ))}
            </div>
          </div>
        ) : (
          <>
            {data.is_demo && (
              <div className="animate-wa-fade rounded-xl bg-amber-50 dark:bg-amber-950/40 border border-amber-200 dark:border-amber-800/70 px-4 py-2.5 text-xs text-amber-900 dark:text-amber-200 flex items-center justify-between gap-2">
                <span>
                  <strong>Synthetic Demo Analytics:</strong> Showing illustrative sample metrics so evaluators can explore the dashboard without exposing private user data. Sign in as an admin to view live production analytics.
                </span>
              </div>
            )}

            {/* KPI Row */}
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
              <div className="animate-wa-fade rounded-2xl bg-white dark:bg-[#202c33] p-4 shadow-sm border border-slate-200/80 dark:border-[#2a3942] hover:border-emerald-300/70 dark:hover:border-emerald-700/60 hover:-translate-y-0.5 hover:shadow-md transition-all flex items-center gap-3.5" style={{ animationDelay: '0ms' }}>
                <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-emerald-50 dark:bg-emerald-950/60 text-[#075E54] dark:text-emerald-300">
                  <Users className="h-5 w-5" />
                </div>
                <div className="min-w-0">
                  <div className="text-xs text-slate-500 dark:text-slate-400">Total Conversations</div>
                  <div className="text-2xl font-bold text-slate-900 dark:text-[#e9edef] tabular-nums">{data.kpis.total_conversations}</div>
                  <div className="text-[11px] text-slate-400 tabular-nums">{data.kpis.resumes_analyzed} resumes analyzed</div>
                </div>
              </div>

              <div className="animate-wa-fade rounded-2xl bg-white dark:bg-[#202c33] p-4 shadow-sm border border-slate-200/80 dark:border-[#2a3942] hover:border-sky-300/70 dark:hover:border-sky-700/60 hover:-translate-y-0.5 hover:shadow-md transition-all flex items-center gap-3.5" style={{ animationDelay: '50ms' }}>
                <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-sky-50 dark:bg-sky-950/60 text-sky-600 dark:text-sky-300">
                  <MessageSquare className="h-5 w-5" />
                </div>
                <div className="min-w-0">
                  <div className="text-xs text-slate-500 dark:text-slate-400">Total Queries</div>
                  <div className="text-2xl font-bold text-slate-900 dark:text-[#e9edef] tabular-nums">{data.kpis.total_queries}</div>
                  <div className="text-[11px] text-slate-400 tabular-nums">{data.kpis.total_responses} assistant responses</div>
                </div>
              </div>

              <div className="animate-wa-fade rounded-2xl bg-white dark:bg-[#202c33] p-4 shadow-sm border border-slate-200/80 dark:border-[#2a3942] hover:border-teal-300/70 dark:hover:border-teal-700/60 hover:-translate-y-0.5 hover:shadow-md transition-all flex items-center gap-3.5" style={{ animationDelay: '100ms' }}>
                <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-teal-50 dark:bg-teal-950/60 text-teal-700 dark:text-teal-300">
                  <Cpu className="h-5 w-5" />
                </div>
                <div className="min-w-0">
                  <div className="text-xs text-slate-500 dark:text-slate-400">Total Tokens</div>
                  <div className="text-2xl font-bold text-slate-900 dark:text-[#e9edef] tabular-nums">
                    {data.kpis.total_tokens.toLocaleString()}
                  </div>
                  <div className="text-[11px] text-slate-400 tabular-nums">
                    {data.kpis.total_input_tokens.toLocaleString()} in / {data.kpis.total_output_tokens.toLocaleString()} out
                    {(data.kpis.cache_hit_pct ?? 0) > 0 && ` · ${data.kpis.cache_hit_pct}% cached`}
                    {(data.kpis.deleted_chat_tokens ?? 0) > 0 &&
                      ` · ${(data.kpis.deleted_chat_tokens ?? 0).toLocaleString()} from deleted`}
                  </div>
                </div>
              </div>

              <div className="animate-wa-fade rounded-2xl bg-white dark:bg-[#202c33] p-4 shadow-sm border border-slate-200/80 dark:border-[#2a3942] hover:border-emerald-300/70 dark:hover:border-emerald-700/60 hover:-translate-y-0.5 hover:shadow-md transition-all flex items-center gap-3.5" style={{ animationDelay: '150ms' }}>
                <div className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl bg-emerald-50 dark:bg-emerald-950/60 text-emerald-600 dark:text-emerald-300">
                  <Coins className="h-5 w-5" />
                </div>
                <div className="min-w-0">
                  <div className="text-xs text-slate-500 dark:text-slate-400">
                    {(data.kpis.actual_cost_usd ?? 0) > 0 ? 'Estimated Spend (USD)' : 'API-Equiv Cost (Local)'}
                  </div>
                  <div className="text-2xl font-bold text-slate-900 dark:text-[#e9edef] tabular-nums">
                    ${data.kpis.estimated_cost_usd.toFixed(4)}
                  </div>
                  <div className="text-[11px] text-emerald-700 dark:text-emerald-400 font-medium tabular-nums">
                    {(data.kpis.actual_cost_usd ?? 0) > 0
                      ? `Billed est: $${(data.kpis.actual_cost_usd ?? 0).toFixed(4)} · ${data.kpis.mcp_calls ?? 0} MCP calls`
                      : `Local actual spend: $0.00 · ${data.kpis.mcp_calls ?? 0} MCP calls`}
                  </div>
                </div>
              </div>
            </div>

            {/* Middle 3 Interactive Cards */}
            <div className="grid grid-cols-1 lg:grid-cols-3 gap-4 items-stretch">
              {/* Question Types (clickable cross-filter) */}
              {(() => {
                const topCategory = data.question_types.reduce<{ category: string; count: number; percentage: number } | null>(
                  (best, cur) => (!best || cur.count > best.count ? cur : best),
                  null,
                );
                return (
                  <div className="animate-wa-fade rounded-2xl bg-white dark:bg-[#202c33] p-5 shadow-sm border border-slate-200/80 dark:border-[#2a3942] flex flex-col gap-3.5" style={{ animationDelay: '180ms' }}>
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <h2 className="text-sm font-semibold text-slate-900 dark:text-[#e9edef]">Question Types</h2>
                        <p className="text-[11px] text-slate-500 dark:text-slate-400">
                          Click a category to filter
                        </p>
                      </div>
                      <span className="shrink-0 rounded-full bg-slate-100 dark:bg-[#111b21] border border-slate-200/80 dark:border-[#2a3942] px-2 py-0.5 text-[10px] font-semibold text-slate-600 dark:text-slate-300 tabular-nums whitespace-nowrap">
                        {data.kpis.total_queries} queries
                      </span>
                    </div>

                    {data.kpis.total_queries === 0 ? (
                      <p className="text-xs text-slate-400 py-10 text-center flex-1 flex items-center justify-center">
                        No user queries recorded yet.
                      </p>
                    ) : (
                      <div className="space-y-1.5 flex-1">
                        {data.question_types.map((qt) => {
                          const active = selectedCategory === qt.category;
                          return (
                            <button
                              key={qt.category}
                              type="button"
                              onClick={() => setSelectedCategory(active ? null : qt.category)}
                              className={`w-full min-w-0 text-left space-y-1.5 rounded-xl px-2.5 py-2 transition-all ${
                                active
                                  ? 'bg-emerald-50/90 dark:bg-[#2a3942] ring-1 ring-emerald-500/40'
                                  : 'hover:bg-slate-50 dark:hover:bg-[#111b21]/60'
                              }`}
                              title={`Click to filter by ${qt.category}`}
                            >
                              <div className="flex items-center justify-between gap-2 text-xs">
                                <span className="text-slate-700 dark:text-slate-200 font-medium truncate">
                                  {qt.category}
                                </span>
                                <span className="shrink-0 whitespace-nowrap tabular-nums">
                                  <span className="font-semibold text-slate-900 dark:text-[#e9edef]">{qt.percentage}%</span>{' '}
                                  <span className="text-[11px] text-slate-400">({qt.count})</span>
                                </span>
                              </div>
                              <div className="h-2 rounded-full bg-slate-100 dark:bg-[#111b21] overflow-hidden">
                                <div
                                  className="animate-alumnx-bar h-full rounded-full bg-[#00A884] transition-all duration-300"
                                  style={{ width: `${qt.percentage}%` }}
                                />
                              </div>
                            </button>
                          );
                        })}
                      </div>
                    )}

                    <div className="mt-auto pt-3 border-t border-slate-100 dark:border-[#2a3942] flex items-center justify-between gap-2 text-[11px]">
                      <span className="text-slate-400">Top category</span>
                      <span className="font-semibold text-slate-700 dark:text-slate-200 truncate">
                        {topCategory && topCategory.count > 0
                          ? `${topCategory.category} (${topCategory.percentage}%)`
                          : '—'}
                      </span>
                    </div>
                  </div>
                );
              })()}

              {/* Sentiment Distribution (interactive donut + legend filter) */}
              <div className="animate-wa-fade rounded-2xl bg-white dark:bg-[#202c33] p-5 shadow-sm border border-slate-200/80 dark:border-[#2a3942] flex flex-col gap-3.5" style={{ animationDelay: '220ms' }}>
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <h2 className="text-sm font-semibold text-slate-900 dark:text-[#e9edef]">Sentiment Distribution</h2>
                    <p className="text-[11px] text-slate-500 dark:text-slate-400">
                      Hover or click a segment to filter
                    </p>
                  </div>
                  <span className="shrink-0 rounded-full bg-emerald-50 dark:bg-emerald-950/60 border border-emerald-200/70 dark:border-emerald-800/60 px-2 py-0.5 text-[10px] font-semibold text-emerald-700 dark:text-emerald-300 tabular-nums whitespace-nowrap">
                    {activeBucket.total > 0
                      ? `${Math.round((activeBucket.happy / activeBucket.total) * 100)}% Happy`
                      : 'No data'}
                  </span>
                </div>

                <div className="grid grid-cols-3 gap-1 rounded-xl bg-slate-100 dark:bg-[#111b21] p-1 text-[11px]">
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
                      className={`rounded-lg py-1 font-medium transition-all ${
                        sentimentView === tab.id
                          ? 'bg-white dark:bg-[#2a3942] text-slate-900 dark:text-white shadow-xs'
                          : 'text-slate-500 dark:text-slate-400 hover:text-slate-800 dark:hover:text-white'
                      }`}
                    >
                      {tab.label}
                    </button>
                  ))}
                </div>

                <DonutChart
                  bucket={activeBucket}
                  selectedSentiment={selectedSentiment}
                  onSelectSentiment={(val) =>
                    setSelectedSentiment((cur) => (cur === val ? null : val))
                  }
                />

                <div className="mt-auto pt-3 border-t border-slate-100 dark:border-[#2a3942] flex items-center justify-between gap-2 text-[11px]">
                  <span className="text-slate-400">Active view</span>
                  <span className="font-semibold text-slate-700 dark:text-slate-200 tabular-nums">
                    {sentimentView === 'combined'
                      ? 'All'
                      : sentimentView === 'human_provided'
                        ? 'Human'
                        : 'AI'}{' '}
                    ({activeBucket.total})
                  </span>
                </div>
              </div>

              {/* Feedback Source Differentiation (clickable filter) */}
              {(() => {
                const totalRated = data.feedback_source.human_provided + data.feedback_source.ai_evaluated;
                const humanBucket = data.sentiment_distribution.human_provided;
                const aiBucket = data.sentiment_distribution.ai_evaluated;
                const humanHappyPct = humanBucket.total > 0 ? Math.round((humanBucket.happy / humanBucket.total) * 100) : null;
                const aiHappyPct = aiBucket.total > 0 ? Math.round((aiBucket.happy / aiBucket.total) * 100) : null;
                return (
                  <div className="animate-wa-fade rounded-2xl bg-white dark:bg-[#202c33] p-5 shadow-sm border border-slate-200/80 dark:border-[#2a3942] flex flex-col gap-3.5" style={{ animationDelay: '260ms' }}>
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <h2 className="text-sm font-semibold text-slate-900 dark:text-[#e9edef]">Feedback Source</h2>
                        <p className="text-[11px] text-slate-500 dark:text-slate-400">
                          Click to isolate Human vs AI rows
                        </p>
                      </div>
                      <span className="shrink-0 rounded-full bg-slate-100 dark:bg-[#111b21] border border-slate-200/80 dark:border-[#2a3942] px-2 py-0.5 text-[10px] font-semibold text-slate-600 dark:text-slate-300 tabular-nums whitespace-nowrap">
                        {totalRated} rated
                      </span>
                    </div>

                    {/* Proportional split bar */}
                    <div className="space-y-1.5">
                      <div className="flex h-2.5 w-full overflow-hidden rounded-full bg-slate-100 dark:bg-[#111b21] gap-px">
                        {totalRated > 0 && (
                          <>
                            {data.feedback_source.human_pct > 0 && (
                              <div
                                className={`h-full bg-[#00A884] transition-opacity duration-200 ${
                                  selectedSource === 'AI Evaluated' ? 'opacity-25' : 'opacity-100'
                                }`}
                                style={{ width: `${data.feedback_source.human_pct}%` }}
                              />
                            )}
                            {data.feedback_source.ai_pct > 0 && (
                              <div
                                className={`h-full bg-sky-500 transition-opacity duration-200 ${
                                  selectedSource === 'Human Provided' ? 'opacity-25' : 'opacity-100'
                                }`}
                                style={{ width: `${data.feedback_source.ai_pct}%` }}
                              />
                            )}
                          </>
                        )}
                      </div>
                      <div className="flex items-center justify-between text-[10px] font-medium tabular-nums text-slate-400">
                        <span className="inline-flex items-center gap-1">
                          <span className="h-1.5 w-1.5 rounded-full bg-[#00A884]" />
                          Human {data.feedback_source.human_pct}%
                        </span>
                        <span className="inline-flex items-center gap-1">
                          <span className="h-1.5 w-1.5 rounded-full bg-sky-500" />
                          AI {data.feedback_source.ai_pct}%
                        </span>
                      </div>
                    </div>

                    <div className="space-y-2.5 flex-1">
                      <button
                        type="button"
                        onClick={() =>
                          setSelectedSource((cur) => (cur === 'Human Provided' ? null : 'Human Provided'))
                        }
                        className={`w-full text-left rounded-xl p-3 border transition-all space-y-2 ${
                          selectedSource === 'Human Provided'
                            ? 'bg-emerald-50/90 dark:bg-[#2a3942] border-emerald-400/70 ring-1 ring-emerald-500/30'
                            : 'bg-slate-50/70 dark:bg-[#111b21]/50 border-slate-200/70 dark:border-[#2a3942] hover:border-emerald-300/70 dark:hover:border-emerald-700/60'
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="inline-flex items-center gap-2 text-xs font-semibold text-emerald-800 dark:text-emerald-300">
                            <span className="h-2.5 w-2.5 rounded-full bg-[#00A884] shrink-0" />
                            Human Provided
                          </span>
                          <span className="shrink-0 whitespace-nowrap tabular-nums text-xs">
                            <span className="font-bold text-slate-900 dark:text-[#e9edef]">
                              {data.feedback_source.human_pct}%
                            </span>{' '}
                            <span className="text-[11px] text-slate-400">
                              ({data.feedback_source.human_provided})
                            </span>
                          </span>
                        </div>
                        <div className="h-2 rounded-full bg-white dark:bg-[#111b21] overflow-hidden">
                          <div
                            className="animate-alumnx-bar h-full rounded-full bg-[#00A884] transition-all duration-300"
                            style={{ width: `${data.feedback_source.human_pct}%` }}
                          />
                        </div>
                        <div className="flex items-center justify-between gap-2 text-[10.5px] text-slate-500 dark:text-slate-400 tabular-nums">
                          <span>
                            {humanBucket.happy} Happy · {humanBucket.neutral} Neutral · {humanBucket.not_happy} Not Happy
                          </span>
                          {humanHappyPct !== null && (
                            <span className="shrink-0 font-semibold text-emerald-700 dark:text-emerald-400">
                              {humanHappyPct}% pos
                            </span>
                          )}
                        </div>
                      </button>

                      <button
                        type="button"
                        onClick={() =>
                          setSelectedSource((cur) => (cur === 'AI Evaluated' ? null : 'AI Evaluated'))
                        }
                        className={`w-full text-left rounded-xl p-3 border transition-all space-y-2 ${
                          selectedSource === 'AI Evaluated'
                            ? 'bg-sky-50/90 dark:bg-[#2a3942] border-sky-400/70 ring-1 ring-sky-500/30'
                            : 'bg-slate-50/70 dark:bg-[#111b21]/50 border-slate-200/70 dark:border-[#2a3942] hover:border-sky-300/70 dark:hover:border-sky-700/60'
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="inline-flex items-center gap-2 text-xs font-semibold text-sky-700 dark:text-sky-300">
                            <span className="h-2.5 w-2.5 rounded-full bg-sky-500 shrink-0" />
                            AI Evaluated
                          </span>
                          <span className="shrink-0 whitespace-nowrap tabular-nums text-xs">
                            <span className="font-bold text-slate-900 dark:text-[#e9edef]">
                              {data.feedback_source.ai_pct}%
                            </span>{' '}
                            <span className="text-[11px] text-slate-400">
                              ({data.feedback_source.ai_evaluated})
                            </span>
                          </span>
                        </div>
                        <div className="h-2 rounded-full bg-white dark:bg-[#111b21] overflow-hidden">
                          <div
                            className="animate-alumnx-bar h-full rounded-full bg-sky-500 transition-all duration-300"
                            style={{ width: `${data.feedback_source.ai_pct}%` }}
                          />
                        </div>
                        <div className="flex items-center justify-between gap-2 text-[10.5px] text-slate-500 dark:text-slate-400 tabular-nums">
                          <span>
                            {aiBucket.happy} Happy · {aiBucket.neutral} Neutral · {aiBucket.not_happy} Not Happy
                          </span>
                          {aiHappyPct !== null && (
                            <span className="shrink-0 font-semibold text-sky-700 dark:text-sky-400">
                              {aiHappyPct}% pos
                            </span>
                          )}
                        </div>
                      </button>
                    </div>

                    <div className="mt-auto pt-3 border-t border-slate-100 dark:border-[#2a3942] flex items-center justify-between gap-2 text-[11px]">
                      <span className="text-slate-400">Direct human coverage</span>
                      <span className="font-semibold text-slate-700 dark:text-slate-200 tabular-nums">
                        {totalRated > 0
                          ? `${data.feedback_source.human_provided} of ${totalRated} (${data.feedback_source.human_pct}%)`
                          : '—'}
                      </span>
                    </div>
                  </div>
                );
              })()}
            </div>

            {/* Interactive Token Trend & Stage Breakdown */}
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-4 items-stretch">
              <div className="animate-wa-fade rounded-2xl bg-white dark:bg-[#202c33] p-5 shadow-sm border border-slate-200/80 dark:border-[#2a3942] flex flex-col gap-3.5" style={{ animationDelay: '300ms' }}>
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="min-w-0">
                    <h2 className="text-sm font-semibold text-slate-900 dark:text-[#e9edef]">Token Usage &amp; Cost Trend</h2>
                    <p className="text-[11px] text-slate-500 dark:text-slate-400">
                      Daily token volume and estimated spend
                    </p>
                  </div>
                  {inspectedPoint && (
                    <div className="flex items-center gap-2 rounded-full bg-emerald-50 dark:bg-[#111b21] border border-emerald-200/70 dark:border-[#2a3942] px-2.5 py-0.5 text-[10.5px] font-mono tabular-nums">
                      <span className="font-sans font-semibold text-slate-700 dark:text-slate-200">{inspectedPoint.date}</span>
                      <span className="text-slate-500 dark:text-slate-400">
                        {inspectedPoint.total_tokens.toLocaleString()} tok
                      </span>
                      <span className="font-semibold text-emerald-700 dark:text-emerald-400">
                        ${inspectedPoint.estimated_cost_usd.toFixed(5)}
                      </span>
                    </div>
                  )}
                </div>
                {!trendChart ? (
                  <p className="text-xs text-slate-400 py-10 text-center flex-1 flex items-center justify-center">
                    No token activity logged yet.
                  </p>
                ) : (
                  <div className="flex-1 flex flex-col justify-between gap-2">
                    <div className="flex-1 flex items-center">
                      <svg
                        viewBox={`0 0 ${trendChart.width} ${trendChart.height}`}
                        className="w-full h-44 overflow-visible"
                        onMouseLeave={() => setHoveredTrendIdx(null)}
                      >
                      <defs>
                        <linearGradient id="waTrendGrad" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="0%" stopColor="#00A884" stopOpacity="0.24" />
                          <stop offset="100%" stopColor="#00A884" stopOpacity="0.01" />
                        </linearGradient>
                      </defs>
                      {trendChart.areaPath && (
                        <path d={trendChart.areaPath} fill="url(#waTrendGrad)" />
                      )}
                      <path
                        d={trendChart.linePath}
                        fill="none"
                        stroke="#00A884"
                        strokeWidth="2.5"
                        strokeLinecap="round"
                        strokeLinejoin="round"
                      />
                      {inspectedPoint && (
                        <line
                          x1={inspectedPoint.x}
                          y1={14}
                          x2={inspectedPoint.x}
                          y2={trendChart.bottomY}
                          stroke="#00A884"
                          strokeWidth="1"
                          strokeDasharray="3 3"
                          opacity="0.55"
                        />
                      )}
                      {trendChart.coords.map((c, i) => {
                        const isActive =
                          hoveredTrendIdx === i ||
                          (hoveredTrendIdx === null && i === trendChart.coords.length - 1);
                        return (
                          <g
                            key={c.date}
                            className="cursor-pointer"
                            onMouseEnter={() => setHoveredTrendIdx(i)}
                            onClick={() => setHoveredTrendIdx(i)}
                          >
                            {/* Generous invisible hit area for easy hover/tap */}
                            <rect
                              x={c.x - 24}
                              y={0}
                              width={48}
                              height={trendChart.height}
                              fill="transparent"
                            />
                            {isActive && (
                              <circle cx={c.x} cy={c.y} r="9" fill="#00A884" opacity="0.2" />
                            )}
                            <circle
                              cx={c.x}
                              cy={c.y}
                              r={isActive ? '5' : '3.5'}
                              fill={isActive ? '#00A884' : '#075E54'}
                              stroke="#fff"
                              strokeWidth="1.5"
                              className="transition-all duration-150"
                            />
                            <text
                              x={c.x}
                              y={trendChart.height - 4}
                              textAnchor="middle"
                              className={`text-[9px] transition-colors ${
                                isActive
                                  ? 'fill-emerald-700 dark:fill-emerald-300 font-semibold'
                                  : 'fill-slate-400'
                              }`}
                            >
                              {c.date.slice(5)}
                            </text>
                          </g>
                        );
                      })}
                      </svg>
                    </div>
                    {inspectedPoint && (
                      <div className="mt-auto flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-500 dark:text-slate-400 pt-2.5 border-t border-slate-100 dark:border-[#2a3942] tabular-nums">
                        <span>
                          In: <strong className="font-mono text-slate-700 dark:text-slate-200">{inspectedPoint.input_tokens.toLocaleString()}</strong>
                          {' · '}Cached: <strong className="font-mono text-emerald-700 dark:text-emerald-400">{(inspectedPoint.cached_input_tokens ?? 0).toLocaleString()}</strong>
                          {' · '}Out: <strong className="font-mono text-slate-700 dark:text-slate-200">{inspectedPoint.output_tokens.toLocaleString()}</strong>
                        </span>
                        <span className="text-[10px] text-slate-400">Hover or tap any day</span>
                      </div>
                    )}
                  </div>
                )}
              </div>

              {(() => {
                const totalStageCalls = data.stage_breakdown.reduce((acc, s) => acc + s.calls, 0);
                const totalStageTokens = data.stage_breakdown.reduce(
                  (acc, s) => acc + s.input_tokens + s.output_tokens,
                  0,
                );
                const totalStageCost = data.stage_breakdown.reduce(
                  (acc, s) => acc + s.estimated_cost_usd,
                  0,
                );
                const maxStageTokens = Math.max(
                  1,
                  ...data.stage_breakdown.map((s) => s.input_tokens + s.output_tokens),
                );
                return (
                  <div className="animate-wa-fade rounded-2xl bg-white dark:bg-[#202c33] p-5 shadow-sm border border-slate-200/80 dark:border-[#2a3942] flex flex-col gap-3.5" style={{ animationDelay: '340ms' }}>
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <h2 className="text-sm font-semibold text-slate-900 dark:text-[#e9edef]">Stage-wise Token Consumption</h2>
                        <p className="text-[11px] text-slate-500 dark:text-slate-400">
                          Breakdown of LLM and tool calls per pipeline stage
                        </p>
                      </div>
                      <span className="shrink-0 rounded-full bg-slate-100 dark:bg-[#111b21] border border-slate-200/80 dark:border-[#2a3942] px-2 py-0.5 text-[10px] font-semibold text-slate-600 dark:text-slate-300 tabular-nums whitespace-nowrap">
                        {totalStageCalls} calls
                      </span>
                    </div>
                    {data.stage_breakdown.length === 0 ? (
                      <p className="text-xs text-slate-400 py-10 text-center flex-1 flex items-center justify-center">
                        No stages logged yet.
                      </p>
                    ) : (
                      <div className="overflow-x-auto flex-1">
                        <table className="w-full text-left text-xs">
                          <thead className="border-b border-slate-200 dark:border-[#2a3942] text-slate-500 dark:text-slate-400">
                            <tr>
                              <th className="py-1.5 pr-2 font-medium">Stage</th>
                              <th className="py-1.5 px-1.5 font-medium text-right">Calls</th>
                              <th className="py-1.5 px-1.5 font-medium text-right">In / Out</th>
                              <th className="py-1.5 pl-1.5 font-medium text-right">Cost</th>
                            </tr>
                          </thead>
                          <tbody className="divide-y divide-slate-100 dark:divide-[#2a3942]">
                            {data.stage_breakdown.map((st) => {
                              const sharePct = Math.round(((st.input_tokens + st.output_tokens) / maxStageTokens) * 100);
                              return (
                                <tr key={st.stage} className="hover:bg-slate-50/70 dark:hover:bg-[#111b21]/50 transition-colors">
                                  <td className="py-2 pr-2 font-medium text-slate-800 dark:text-[#e9edef]">
                                    <div>{STAGE_LABELS[st.stage] ?? st.stage}</div>
                                    <div className="mt-1 h-1 w-full max-w-[140px] rounded-full bg-slate-100 dark:bg-[#111b21] overflow-hidden">
                                      <div
                                        className="animate-alumnx-bar h-full rounded-full bg-[#00A884]/80"
                                        style={{ width: `${sharePct}%` }}
                                      />
                                    </div>
                                  </td>
                                  <td className="py-2 px-1.5 text-right tabular-nums text-slate-600 dark:text-slate-300">{st.calls}</td>
                                  <td className="py-2 px-1.5 text-right font-mono tabular-nums text-slate-700 dark:text-slate-300 whitespace-nowrap">
                                    {st.input_tokens.toLocaleString()} / {st.output_tokens.toLocaleString()}
                                  </td>
                                  <td className="py-2 pl-1.5 text-right font-mono tabular-nums text-emerald-700 dark:text-emerald-400 whitespace-nowrap">
                                    ${st.estimated_cost_usd.toFixed(5)}
                                  </td>
                                </tr>
                              );
                            })}
                          </tbody>
                        </table>
                      </div>
                    )}

                    <div className="mt-auto flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-500 dark:text-slate-400 pt-2.5 border-t border-slate-100 dark:border-[#2a3942] tabular-nums">
                      <span>
                        Total: <strong className="font-mono text-slate-700 dark:text-slate-200">{totalStageTokens.toLocaleString()} tok</strong>
                      </span>
                      <span className="font-mono font-semibold text-emerald-700 dark:text-emerald-400">
                        ${totalStageCost.toFixed(5)}
                      </span>
                    </div>
                  </div>
                );
              })()}
            </div>

            {/* Provider / Model & Cache Economics */}
            {data.provider_breakdown && data.provider_breakdown.length > 0 && (
              <div className="animate-wa-fade rounded-2xl bg-white dark:bg-[#202c33] p-5 shadow-sm border border-slate-200/80 dark:border-[#2a3942] space-y-3.5" style={{ animationDelay: '380ms' }}>
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div className="min-w-0">
                    <h2 className="text-sm font-semibold text-slate-900 dark:text-[#e9edef]">Provider, Model &amp; Cache Breakdown</h2>
                    <p className="text-[11px] text-slate-500 dark:text-slate-400">
                      Prompt caching efficiency and spend by model
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5 text-[10.5px] tabular-nums">
                    <span className="rounded-full bg-emerald-50 dark:bg-emerald-950/60 border border-emerald-200/70 dark:border-emerald-800/60 px-2 py-0.5 font-medium text-emerald-700 dark:text-emerald-300 whitespace-nowrap">
                      Cached: {(data.kpis.total_cached_input_tokens ?? 0).toLocaleString()}
                    </span>
                    <span className="rounded-full bg-slate-100 dark:bg-[#111b21] border border-slate-200/80 dark:border-[#2a3942] px-2 py-0.5 font-medium text-slate-600 dark:text-slate-300 whitespace-nowrap">
                      Writes: {(data.kpis.total_cache_write_tokens ?? 0).toLocaleString()}
                    </span>
                    <span className="rounded-full bg-sky-50 dark:bg-sky-950/60 border border-sky-200/70 dark:border-sky-800/60 px-2 py-0.5 font-medium text-sky-700 dark:text-sky-300 whitespace-nowrap">
                      Avg latency: {data.kpis.avg_latency_ms ?? 0} ms
                    </span>
                  </div>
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
                        <tr key={`${p.provider}-${p.model}`} className="hover:bg-slate-50/70 dark:hover:bg-[#111b21]/50 transition-colors">
                          <td className="py-2 font-medium text-slate-800 dark:text-[#e9edef]">
                            <span className="uppercase text-[10px] rounded bg-slate-100 dark:bg-[#111b21] px-1.5 py-0.5 mr-2 text-slate-600 dark:text-slate-300">
                              {p.provider}
                            </span>
                            {p.model}
                          </td>
                          <td className="py-2 text-right tabular-nums text-slate-600 dark:text-slate-300">{p.calls}</td>
                          <td className="py-2 text-right font-mono tabular-nums text-slate-700 dark:text-slate-300">{p.input_tokens.toLocaleString()}</td>
                          <td className="py-2 text-right font-mono tabular-nums text-emerald-700 dark:text-emerald-400">{p.cached_input_tokens.toLocaleString()}</td>
                          <td className="py-2 text-right font-mono tabular-nums text-slate-600 dark:text-slate-400">{p.cache_write_tokens.toLocaleString()}</td>
                          <td className="py-2 text-right font-mono tabular-nums text-slate-700 dark:text-slate-300">{p.output_tokens.toLocaleString()}</td>
                          <td className="py-2 text-right font-semibold tabular-nums text-emerald-700 dark:text-emerald-400">{p.cache_hit_pct}%</td>
                          <td className="py-2 text-right font-mono tabular-nums text-emerald-700 dark:text-emerald-400">${p.estimated_cost_usd.toFixed(5)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            )}

            {/* Recent Conversations Table (cross-filtered) */}
            <div className="animate-wa-fade rounded-2xl bg-white dark:bg-[#202c33] p-5 shadow-sm border border-slate-200/80 dark:border-[#2a3942] space-y-3.5" style={{ animationDelay: '420ms' }}>
              <div className="flex flex-wrap items-start justify-between gap-2">
                <div className="space-y-1 min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <h2 className="text-sm font-semibold text-slate-900 dark:text-[#e9edef]">
                      Recent Conversations
                    </h2>
                    {selectedCategory && (
                      <button
                        type="button"
                        onClick={() => setSelectedCategory(null)}
                        className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-semibold ${getCategoryBadgeClass(selectedCategory)}`}
                      >
                        {selectedCategory} <X className="h-2.5 w-2.5" />
                      </button>
                    )}
                    {selectedSentiment && (
                      <button
                        type="button"
                        onClick={() => setSelectedSentiment(null)}
                        className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[10px] font-semibold ${SENTIMENT_META[selectedSentiment].bg}`}
                      >
                        {SENTIMENT_META[selectedSentiment].label} <X className="h-2.5 w-2.5" />
                      </button>
                    )}
                    {selectedSource && (
                      <button
                        type="button"
                        onClick={() => setSelectedSource(null)}
                        className="inline-flex items-center gap-1 rounded-full bg-slate-100 dark:bg-[#111b21] border border-slate-200 dark:border-[#2a3942] px-2 py-0.5 text-[10px] font-semibold text-slate-700 dark:text-slate-200"
                      >
                        {selectedSource} <X className="h-2.5 w-2.5" />
                      </button>
                    )}
                    {hasActiveFilters && (
                      <button
                        type="button"
                        onClick={clearFilters}
                        className="text-[11px] font-medium text-rose-600 dark:text-rose-400 hover:underline"
                      >
                        Clear all
                      </button>
                    )}
                  </div>
                  <p className="text-[11px] text-slate-500 dark:text-slate-400">
                    Click any row to open conversation
                  </p>
                </div>
                <span className="shrink-0 rounded-full bg-slate-100 dark:bg-[#111b21] border border-slate-200/80 dark:border-[#2a3942] px-2 py-0.5 text-[10px] font-semibold text-slate-600 dark:text-slate-300 tabular-nums whitespace-nowrap">
                  {filteredConversations.length} {hasActiveFilters ? 'matching' : 'shown'}
                </span>
              </div>

              {filteredConversations.length === 0 ? (
                <p className="text-xs text-slate-400 py-8 text-center">
                  {hasActiveFilters
                    ? 'No conversations match the selected filters.'
                    : 'Start a chat or upload a resume to populate conversation analytics.'}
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
                      {filteredConversations.map((conv, idx) => {
                        const isDeleted = Boolean(conv.is_deleted);
                        const meta = SENTIMENT_META[conv.sentiment] || SENTIMENT_META.neutral;
                        return (
                          <tr
                            key={conv.conversation_id}
                            onClick={() => {
                              if (!data.is_demo && !isDeleted) onOpenConversation(conv.conversation_id);
                            }}
                            className={`${
                              isDeleted
                                ? 'bg-slate-50/70 dark:bg-[#111b21]/40 text-slate-500 dark:text-slate-400'
                                : data.is_demo
                                  ? ''
                                  : 'cursor-pointer hover:bg-slate-50 dark:hover:bg-[#2a3942]/70'
                            } transition-colors`}
                          >
                            <td className="py-2.5 pr-3 text-slate-400">{idx + 1}</td>
                            <td className="py-2.5 pr-3 font-medium text-slate-900 dark:text-[#e9edef] max-w-xs truncate">
                              {isDeleted ? (
                                <span className="inline-flex items-center gap-1.5">
                                  <span className="rounded bg-slate-200/80 dark:bg-[#2a3942] px-1.5 py-0.5 text-[10px] font-semibold text-slate-600 dark:text-slate-300">
                                    Deleted
                                  </span>
                                  <span className="italic text-slate-500 dark:text-slate-400 truncate">
                                    {conv.sample_question}
                                  </span>
                                </span>
                              ) : (
                                conv.sample_question
                              )}
                            </td>
                            <td className="py-2.5 pr-3">
                              <span className={`rounded-md px-2 py-0.5 text-[11px] font-medium ${getCategoryBadgeClass(conv.category)}`}>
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
