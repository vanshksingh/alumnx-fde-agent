import React from 'react';
import { Cpu, DollarSign, X } from 'lucide-react';
import type { ConversationTokenSummary } from '../types';

interface Props {
  open: boolean;
  onClose: () => void;
  title: string;
  summary: ConversationTokenSummary;
}

const STAGE_LABELS: Record<string, string> = {
  rag_embed: 'KB Query Embedding (nomic-embed-text)',
  rag_answer: 'Grounded RAG Answer (qwen3.5:4b)',
  resume_extract: 'Resume Structuring (qwen3.5:4b)',
  job_rank: 'Job Fit Ranking & Gaps (qwen3.5:4b)',
  categorize: 'Question Categorization (qwen3.5:4b)',
  sentiment_eval: 'AI Sentiment Evaluation (qwen3.5:4b)',
};

export const TokenModal: React.FC<Props> = ({ open, onClose, title, summary }) => {
  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4 backdrop-blur-[1px]">
      <div className="w-full max-w-2xl rounded-2xl bg-white dark:bg-[#202c33] shadow-2xl border border-slate-200 dark:border-[#2a3942] overflow-hidden">
        <div className="flex items-center justify-between bg-[#075E54] dark:bg-[#111b21] px-5 py-4 text-white">
          <div>
            <h3 className="font-semibold text-base">Conversation Token & Cost Breakdown</h3>
            <p className="text-xs text-emerald-100 truncate max-w-md">{title}</p>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 hover:bg-white/10 transition-colors"
            aria-label="Close token breakdown"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="p-5 space-y-5">
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <div className="rounded-xl bg-slate-50 border border-slate-200 p-3">
              <div className="text-[11px] uppercase tracking-wider text-slate-500">Input Tokens</div>
              <div className="mt-1 text-lg font-bold text-slate-900">
                {summary.input_tokens.toLocaleString()}
              </div>
            </div>
            <div className="rounded-xl bg-slate-50 border border-slate-200 p-3">
              <div className="text-[11px] uppercase tracking-wider text-slate-500">Output Tokens</div>
              <div className="mt-1 text-lg font-bold text-slate-900">
                {summary.output_tokens.toLocaleString()}
              </div>
            </div>
            <div className="rounded-xl bg-emerald-50 border border-emerald-200 p-3">
              <div className="text-[11px] uppercase tracking-wider text-emerald-700">Total Tokens</div>
              <div className="mt-1 text-lg font-bold text-emerald-900">
                {summary.total_tokens.toLocaleString()}
              </div>
            </div>
            <div className="rounded-xl bg-indigo-50 border border-indigo-200 p-3">
              <div className="flex items-center gap-1 text-[11px] uppercase tracking-wider text-indigo-700">
                <DollarSign className="h-3 w-3" /> Est. Cost
              </div>
              <div className="mt-1 text-lg font-bold text-indigo-900">
                ${summary.estimated_cost_usd.toFixed(5)}
              </div>
              <div className="text-[10px] text-indigo-600">Local Ollama: $0.00</div>
            </div>
          </div>

          <div>
            <h4 className="text-xs font-semibold uppercase tracking-wider text-slate-500 mb-2 flex items-center gap-1.5">
              <Cpu className="h-3.5 w-3.5" /> Stage-wise Breakdown
            </h4>
            {summary.stages.length === 0 ? (
              <p className="text-sm text-slate-500 py-4 text-center border rounded-xl border-dashed">
                No inference stages logged in this conversation yet.
              </p>
            ) : (
              <div className="overflow-x-auto rounded-xl border border-slate-200">
                <table className="w-full text-left text-xs">
                  <thead className="bg-slate-50 text-slate-600 border-b border-slate-200">
                    <tr>
                      <th className="px-3 py-2 font-medium">Stage</th>
                      <th className="px-3 py-2 font-medium">Calls</th>
                      <th className="px-3 py-2 font-medium text-right">In</th>
                      <th className="px-3 py-2 font-medium text-right">Out</th>
                      <th className="px-3 py-2 font-medium text-right">Est. USD</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-slate-100">
                    {summary.stages.map((st, idx) => (
                      <tr key={idx} className="hover:bg-slate-50/60">
                        <td className="px-3 py-2 font-medium text-slate-800">
                          {STAGE_LABELS[st.stage] ?? st.stage}
                        </td>
                        <td className="px-3 py-2 text-slate-600">{st.calls ?? 1}</td>
                        <td className="px-3 py-2 text-right font-mono text-slate-700">
                          {st.input_tokens.toLocaleString()}
                        </td>
                        <td className="px-3 py-2 text-right font-mono text-slate-700">
                          {st.output_tokens.toLocaleString()}
                        </td>
                        <td className="px-3 py-2 text-right font-mono text-indigo-700">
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
