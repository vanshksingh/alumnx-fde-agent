import React, { useEffect } from 'react';
import { Cpu, DollarSign, X } from 'lucide-react';
import type { ConversationTokenSummary } from '../types';

interface Props {
  open: boolean;
  onClose: () => void;
  title: string;
  summary: ConversationTokenSummary;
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

export const TokenModal: React.FC<Props> = ({ open, onClose, title, summary, aiProvider }) => {
  useEffect(() => {
    if (!open) return;
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open, onClose]);

  if (!open) return null;
  const isLocalOllama = aiProvider === 'ollama';

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 backdrop-blur-[2px] animate-wa-fade"
      onClick={onClose}
    >
      <div
        className="w-full max-w-2xl rounded-2xl bg-white dark:bg-[#202c33] shadow-2xl border border-slate-200 dark:border-[#2a3942] overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center justify-between bg-[#075E54] dark:bg-[#111b21] px-5 py-4 text-white border-b border-transparent dark:border-[#2a3942]">
          <div className="min-w-0 pr-2">
            <h3 className="font-semibold text-base">Conversation Token & Cost Breakdown</h3>
            <p className="text-xs text-emerald-100/90 dark:text-slate-300 truncate max-w-md">{title}</p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 hover:bg-white/10 active:scale-95 transition-all shrink-0"
            aria-label="Close token breakdown"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="p-5 space-y-5">
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <div className="rounded-xl bg-slate-50 dark:bg-[#111b21] border border-slate-200 dark:border-[#2a3942] p-3">
              <div className="text-[11px] uppercase tracking-wider text-slate-500 dark:text-slate-400">Input Tokens</div>
              <div className="mt-1 text-lg font-bold text-slate-900 dark:text-[#e9edef]">
                {summary.input_tokens.toLocaleString()}
              </div>
            </div>
            <div className="rounded-xl bg-slate-50 dark:bg-[#111b21] border border-slate-200 dark:border-[#2a3942] p-3">
              <div className="text-[11px] uppercase tracking-wider text-slate-500 dark:text-slate-400">Output Tokens</div>
              <div className="mt-1 text-lg font-bold text-slate-900 dark:text-[#e9edef]">
                {summary.output_tokens.toLocaleString()}
              </div>
            </div>
            <div className="rounded-xl bg-emerald-50 dark:bg-emerald-950/50 border border-emerald-200 dark:border-emerald-800/70 p-3">
              <div className="text-[11px] uppercase tracking-wider text-emerald-700 dark:text-emerald-300">Total Tokens</div>
              <div className="mt-1 text-lg font-bold text-emerald-900 dark:text-emerald-200">
                {summary.total_tokens.toLocaleString()}
              </div>
            </div>
            <div className="rounded-xl bg-teal-50 dark:bg-teal-950/50 border border-teal-200 dark:border-teal-800/70 p-3">
              <div className="flex items-center gap-1 text-[11px] uppercase tracking-wider text-teal-700 dark:text-teal-300">
                <DollarSign className="h-3 w-3" /> Est. Cost
              </div>
              <div className="mt-1 text-lg font-bold text-teal-900 dark:text-teal-200">
                ${summary.estimated_cost_usd.toFixed(5)}
              </div>
              <div className="text-[10px] text-teal-700 dark:text-teal-400">
                {(summary.cache_hit_pct ?? 0) > 0
                  ? `Cache hit: ${summary.cache_hit_pct}%`
                  : isLocalOllama
                    ? 'Local Ollama: $0.00'
                    : 'No cache hits yet'}
              </div>
            </div>
          </div>

          <div>
            <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500 dark:text-slate-400 mb-2 flex items-center gap-1.5">
              <Cpu className="h-3.5 w-3.5" /> Stage-wise Breakdown
            </h4>
            {summary.stages.length === 0 ? (
              <p className="text-sm text-slate-500 dark:text-slate-400 py-4 text-center border border-slate-200 dark:border-[#2a3942] rounded-xl border-dashed">
                No inference stages logged in this conversation yet.
              </p>
            ) : (
              <div className="overflow-x-auto rounded-xl border border-slate-200 dark:border-[#2a3942]">
                <table className="w-full text-left text-xs">
                  <thead className="bg-slate-50 dark:bg-[#111b21] text-slate-600 dark:text-slate-400 border-b border-slate-200 dark:border-[#2a3942]">
                    <tr>
                      <th className="px-3 py-2 font-medium">Stage</th>
                      <th className="px-3 py-2 font-medium">Calls</th>
                      <th className="px-3 py-2 font-medium text-right">In</th>
                      {(summary.cached_input_tokens ?? 0) > 0 && (
                        <th className="px-3 py-2 font-medium text-right">Cached</th>
                      )}
                      <th className="px-3 py-2 font-medium text-right">Out</th>
                      <th className="px-3 py-2 font-medium text-right">Est. USD</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100 dark:divide-[#2a3942]">
                    {summary.stages.map((st, idx) => (
                      <tr key={idx} className="hover:bg-slate-50/60 dark:hover:bg-[#2a3942]/60">
                        <td className="px-3 py-2 font-medium text-slate-800 dark:text-[#e9edef]">
                          {STAGE_LABELS[st.stage] ?? st.stage}
                        </td>
                        <td className="px-3 py-2 text-slate-600 dark:text-slate-300">{st.calls ?? 1}</td>
                        <td className="px-3 py-2 text-right font-mono text-slate-700 dark:text-slate-300">
                          {st.input_tokens.toLocaleString()}
                        </td>
                        {(summary.cached_input_tokens ?? 0) > 0 && (
                          <td className="px-3 py-2 text-right font-mono text-emerald-700 dark:text-emerald-400">
                            {(st.cached_input_tokens ?? 0).toLocaleString()}
                          </td>
                        )}
                        <td className="px-3 py-2 text-right font-mono text-slate-700 dark:text-slate-300">
                          {st.output_tokens.toLocaleString()}
                        </td>
                        <td className="px-3 py-2 text-right font-mono text-emerald-700 dark:text-emerald-400">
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
      </div>
    </div>
  );
};
