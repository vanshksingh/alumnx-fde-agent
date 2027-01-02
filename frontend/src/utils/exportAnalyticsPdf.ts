import type { AnalyticsData } from '../types';

const STAGE_LABELS: Record<string, string> = {
  rag_answer: 'Answer Generation',
  embed: 'Vector Embedding',
  resume_parse: 'Resume Structuring',
  job_rank: 'Job Matching & Ranking',
  categorize: 'Question Categorization',
  sentiment_eval: 'Sentiment Evaluation',
  memory_summary: 'Conversation Memory Summary',
  mcp_search: 'Alumnx Jobs Search (MCP)',
};

function sanitizeText(value: unknown, maxLen = 80): string {
  const raw = String(value ?? '').replace(/[\u0000-\u001F\u007F]/g, ' ').trim();
  return raw.slice(0, maxLen);
}

function escapeHtml(value: unknown): string {
  return sanitizeText(value, 200)
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

function num(value: unknown, decimals?: number): string {
  const n = Number(value ?? 0);
  const safe = Number.isFinite(n) ? n : 0;
  return decimals !== undefined ? safe.toFixed(decimals) : Math.round(safe).toLocaleString();
}

export interface SanitizedAnalyticsExport {
  generated_at: string;
  range_label: string;
  kpis: {
    total_conversations: number;
    total_queries: number;
    total_responses: number;
    resumes_analyzed: number;
    mcp_calls: number;
    total_tokens: number;
    total_input_tokens: number;
    total_output_tokens: number;
    total_cached_input_tokens: number;
    cache_hit_pct: number;
    avg_latency_ms: number;
    estimated_cost_usd: number;
    actual_cost_usd: number;
  };
  question_types: { category: string; count: number; percentage: number }[];
  sentiment_distribution: {
    combined: { happy: number; neutral: number; not_happy: number; total: number };
    human_provided: { happy: number; neutral: number; not_happy: number; total: number };
    ai_evaluated: { happy: number; neutral: number; not_happy: number; total: number };
  };
  feedback_source: {
    human_provided: number;
    ai_evaluated: number;
    human_pct: number;
    ai_pct: number;
  };
  stage_breakdown: {
    stage: string;
    calls: number;
    input_tokens: number;
    output_tokens: number;
    estimated_cost_usd: number;
  }[];
  provider_breakdown: {
    provider: string;
    model: string;
    calls: number;
    input_tokens: number;
    cached_input_tokens: number;
    output_tokens: number;
    cache_hit_pct: number;
    estimated_cost_usd: number;
  }[];
}

/**
 * Strict allowlist sanitizer for analytics exports.
 * Intentionally excludes conversation IDs, titles, raw user questions,
 * deletion flags, and any internal/unexpected backend fields.
 */
export function sanitizeAnalyticsForExport(
  data: AnalyticsData,
  daysFilter: number | null,
): SanitizedAnalyticsExport {
  const rangeLabel =
    daysFilter === 7 ? 'Last 7 Days' : daysFilter === 30 ? 'Last 30 Days' : 'All Time';

  const safeBucket = (b?: { happy: number; neutral: number; not_happy: number; total: number }) => ({
    happy: Math.max(0, Number(b?.happy ?? 0) || 0),
    neutral: Math.max(0, Number(b?.neutral ?? 0) || 0),
    not_happy: Math.max(0, Number(b?.not_happy ?? 0) || 0),
    total: Math.max(0, Number(b?.total ?? 0) || 0),
  });

  return {
    generated_at: new Date().toISOString(),
    range_label: rangeLabel,
    kpis: {
      total_conversations: Number(data.kpis.total_conversations ?? 0) || 0,
      total_queries: Number(data.kpis.total_queries ?? 0) || 0,
      total_responses: Number(data.kpis.total_responses ?? 0) || 0,
      resumes_analyzed: Number(data.kpis.resumes_analyzed ?? 0) || 0,
      mcp_calls: Number(data.kpis.mcp_calls ?? 0) || 0,
      total_tokens: Number(data.kpis.total_tokens ?? 0) || 0,
      total_input_tokens: Number(data.kpis.total_input_tokens ?? 0) || 0,
      total_output_tokens: Number(data.kpis.total_output_tokens ?? 0) || 0,
      total_cached_input_tokens: Number(data.kpis.total_cached_input_tokens ?? 0) || 0,
      cache_hit_pct: Number(data.kpis.cache_hit_pct ?? 0) || 0,
      avg_latency_ms: Number(data.kpis.avg_latency_ms ?? 0) || 0,
      estimated_cost_usd: Number(data.kpis.estimated_cost_usd ?? 0) || 0,
      actual_cost_usd: Number(data.kpis.actual_cost_usd ?? 0) || 0,
    },
    question_types: (data.question_types || []).map((qt) => ({
      category: sanitizeText(qt.category, 60),
      count: Number(qt.count ?? 0) || 0,
      percentage: Number(qt.percentage ?? 0) || 0,
    })),
    sentiment_distribution: {
      combined: safeBucket(data.sentiment_distribution?.combined),
      human_provided: safeBucket(data.sentiment_distribution?.human_provided),
      ai_evaluated: safeBucket(data.sentiment_distribution?.ai_evaluated),
    },
    feedback_source: {
      human_provided: Number(data.feedback_source?.human_provided ?? 0) || 0,
      ai_evaluated: Number(data.feedback_source?.ai_evaluated ?? 0) || 0,
      human_pct: Number(data.feedback_source?.human_pct ?? 0) || 0,
      ai_pct: Number(data.feedback_source?.ai_pct ?? 0) || 0,
    },
    stage_breakdown: (data.stage_breakdown || []).map((st) => ({
      stage: sanitizeText(STAGE_LABELS[st.stage] ?? st.stage, 60),
      calls: Number(st.calls ?? 0) || 0,
      input_tokens: Number(st.input_tokens ?? 0) || 0,
      output_tokens: Number(st.output_tokens ?? 0) || 0,
      estimated_cost_usd: Number(st.estimated_cost_usd ?? 0) || 0,
    })),
    provider_breakdown: (data.provider_breakdown || []).map((p) => ({
      provider: sanitizeText(p.provider, 30),
      model: sanitizeText(p.model, 60),
      calls: Number(p.calls ?? 0) || 0,
      input_tokens: Number(p.input_tokens ?? 0) || 0,
      cached_input_tokens: Number(p.cached_input_tokens ?? 0) || 0,
      output_tokens: Number(p.output_tokens ?? 0) || 0,
      cache_hit_pct: Number(p.cache_hit_pct ?? 0) || 0,
      estimated_cost_usd: Number(p.estimated_cost_usd ?? 0) || 0,
    })),
  };
}

export function exportAnalyticsPdf(data: AnalyticsData, daysFilter: number | null): void {
  const report = sanitizeAnalyticsForExport(data, daysFilter);
  const displayCost =
    report.kpis.actual_cost_usd > 0 ? report.kpis.actual_cost_usd : report.kpis.estimated_cost_usd;
  const costLabel =
    report.kpis.actual_cost_usd > 0 ? 'Estimated Spend (USD)' : 'API-Equiv Cost (Local)';

  const sentimentRow = (
    label: string,
    bucket: { happy: number; neutral: number; not_happy: number; total: number },
  ) => {
    const happyPct = bucket.total > 0 ? Math.round((bucket.happy / bucket.total) * 100) : 0;
    return `<tr>
      <td>${escapeHtml(label)}</td>
      <td class="num">${num(bucket.happy)}</td>
      <td class="num">${num(bucket.neutral)}</td>
      <td class="num">${num(bucket.not_happy)}</td>
      <td class="num">${num(bucket.total)}</td>
      <td class="num accent">${happyPct}%</td>
    </tr>`;
  };

  const html = `<!doctype html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <title>Alumnx AI Labs - Analytics Report (${escapeHtml(report.range_label)})</title>
  <style>
    @page { size: A4; margin: 10mm 12mm; }
    * { box-sizing: border-box; }
    body {
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
      color: #0f172a;
      margin: 0;
      padding: 0;
      font-size: 10.5px;
      line-height: 1.32;
    }
    .header {
      display: flex;
      justify-content: space-between;
      align-items: flex-end;
      border-bottom: 2px solid #075E54;
      padding-bottom: 6px;
      margin-bottom: 10px;
    }
    .brand { font-size: 16px; font-weight: 700; color: #075E54; }
    .subtitle { font-size: 10px; color: #64748b; margin-top: 1px; }
    .meta { text-align: right; font-size: 10px; color: #475569; line-height: 1.3; }
    .kpi-grid {
      display: grid;
      grid-template-columns: repeat(4, 1fr);
      gap: 8px;
      margin-bottom: 10px;
    }
    .kpi {
      border: 1px solid #e2e8f0;
      border-radius: 6px;
      padding: 6px 9px;
      background: #f8fafc;
    }
    .kpi-label { font-size: 9px; color: #64748b; text-transform: uppercase; letter-spacing: 0.04em; }
    .kpi-val { font-size: 15px; font-weight: 700; margin-top: 2px; line-height: 1.15; font-variant-numeric: tabular-nums; }
    .kpi-sub { font-size: 9px; color: #64748b; margin-top: 1px; line-height: 1.25; }
    h2 {
      font-size: 11px;
      font-weight: 700;
      color: #0f172a;
      margin: 10px 0 4px;
      border-bottom: 1px solid #e2e8f0;
      padding-bottom: 2px;
      break-after: avoid;
    }
    table { width: 100%; border-collapse: collapse; margin-bottom: 6px; break-inside: avoid; }
    th, td { padding: 3.5px 6px; border-bottom: 1px solid #f1f5f9; text-align: left; }
    th { font-size: 9px; text-transform: uppercase; color: #64748b; letter-spacing: 0.03em; background: #f8fafc; }
    td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; }
    .accent { color: #047857; font-weight: 600; }
    .footer {
      margin-top: 10px;
      padding-top: 6px;
      border-top: 1px solid #e2e8f0;
      font-size: 9px;
      color: #64748b;
      display: flex;
      justify-content: space-between;
    }
  </style>
</head>
<body>
  <div class="header">
    <div>
      <div class="brand">Alumnx AI Labs</div>
      <div class="subtitle">Agent Analytics Summary Report (Sanitized Aggregate Export)</div>
    </div>
    <div class="meta">
      <div><strong>Range:</strong> ${escapeHtml(report.range_label)}</div>
      <div><strong>Generated:</strong> ${escapeHtml(report.generated_at.slice(0, 19).replace('T', ' '))} UTC</div>
    </div>
  </div>

  <div class="kpi-grid">
    <div class="kpi">
      <div class="kpi-label">Conversations</div>
      <div class="kpi-val">${num(report.kpis.total_conversations)}</div>
      <div class="kpi-sub">${num(report.kpis.resumes_analyzed)} resumes analyzed</div>
    </div>
    <div class="kpi">
      <div class="kpi-label">User Queries</div>
      <div class="kpi-val">${num(report.kpis.total_queries)}</div>
      <div class="kpi-sub">${num(report.kpis.total_responses)} responses · ${num(report.kpis.mcp_calls)} MCP calls</div>
    </div>
    <div class="kpi">
      <div class="kpi-label">Total Tokens</div>
      <div class="kpi-val">${num(report.kpis.total_tokens)}</div>
      <div class="kpi-sub">${num(report.kpis.cache_hit_pct)}% cache hit · ${num(report.kpis.avg_latency_ms)} ms avg</div>
    </div>
    <div class="kpi">
      <div class="kpi-label">${escapeHtml(costLabel)}</div>
      <div class="kpi-val">$${num(displayCost, 4)}</div>
      <div class="kpi-sub">${num(report.kpis.total_input_tokens)} in / ${num(report.kpis.total_output_tokens)} out</div>
    </div>
  </div>

  <h2>Question Types</h2>
  <table>
    <thead><tr><th>Category</th><th class="num">Count</th><th class="num">Share</th></tr></thead>
    <tbody>
      ${
        report.question_types.length
          ? report.question_types
              .map(
                (qt) =>
                  `<tr><td>${escapeHtml(qt.category)}</td><td class="num">${num(qt.count)}</td><td class="num">${num(qt.percentage)}%</td></tr>`,
              )
              .join('')
          : '<tr><td colspan="3">No queries recorded in this range.</td></tr>'
      }
    </tbody>
  </table>

  <h2>Sentiment Distribution &amp; Feedback Source</h2>
  <table>
    <thead><tr><th>View</th><th class="num">Happy</th><th class="num">Neutral</th><th class="num">Not Happy</th><th class="num">Total</th><th class="num">% Happy</th></tr></thead>
    <tbody>
      ${sentimentRow('All Responses', report.sentiment_distribution.combined)}
      ${sentimentRow(`Human Provided (${num(report.feedback_source.human_pct)}%)`, report.sentiment_distribution.human_provided)}
      ${sentimentRow(`AI Evaluated (${num(report.feedback_source.ai_pct)}%)`, report.sentiment_distribution.ai_evaluated)}
    </tbody>
  </table>

  <h2>Stage-wise Token Consumption</h2>
  <table>
    <thead><tr><th>Stage</th><th class="num">Calls</th><th class="num">Input</th><th class="num">Output</th><th class="num">Est. USD</th></tr></thead>
    <tbody>
      ${
        report.stage_breakdown.length
          ? report.stage_breakdown
              .map(
                (st) =>
                  `<tr><td>${escapeHtml(st.stage)}</td><td class="num">${num(st.calls)}</td><td class="num">${num(st.input_tokens)}</td><td class="num">${num(st.output_tokens)}</td><td class="num accent">$${num(st.estimated_cost_usd, 5)}</td></tr>`,
              )
              .join('')
          : '<tr><td colspan="5">No stage usage recorded.</td></tr>'
      }
    </tbody>
  </table>

  ${
    report.provider_breakdown.length
      ? `<h2>Provider &amp; Model Breakdown</h2>
  <table>
    <thead><tr><th>Provider / Model</th><th class="num">Calls</th><th class="num">Input</th><th class="num">Cached</th><th class="num">Output</th><th class="num">Hit %</th><th class="num">Est. USD</th></tr></thead>
    <tbody>
      ${report.provider_breakdown
        .map(
          (p) =>
            `<tr><td>${escapeHtml(p.provider.toUpperCase())} · ${escapeHtml(p.model)}</td><td class="num">${num(p.calls)}</td><td class="num">${num(p.input_tokens)}</td><td class="num">${num(p.cached_input_tokens)}</td><td class="num">${num(p.output_tokens)}</td><td class="num">${num(p.cache_hit_pct)}%</td><td class="num accent">$${num(p.estimated_cost_usd, 5)}</td></tr>`,
        )
        .join('')}
    </tbody>
  </table>`
      : ''
  }

  <div class="footer">
    <span>Aggregate metrics only · Conversation IDs and user prompts are omitted.</span>
    <span>alumnx-fde-agent</span>
  </div>
</body>
</html>`;

  const iframe = document.createElement('iframe');
  iframe.setAttribute('aria-hidden', 'true');
  iframe.style.position = 'fixed';
  iframe.style.right = '0';
  iframe.style.bottom = '0';
  iframe.style.width = '0';
  iframe.style.height = '0';
  iframe.style.border = '0';
  document.body.appendChild(iframe);

  const doc = iframe.contentWindow?.document;
  if (!doc || !iframe.contentWindow) {
    document.body.removeChild(iframe);
    return;
  }

  doc.open();
  doc.write(html);
  doc.close();

  const cleanup = () => {
    window.setTimeout(() => {
      if (iframe.parentNode) iframe.parentNode.removeChild(iframe);
    }, 500);
  };

  iframe.contentWindow.onafterprint = cleanup;
  window.setTimeout(() => {
    iframe.contentWindow?.focus();
    iframe.contentWindow?.print();
    cleanup();
  }, 150);
}
