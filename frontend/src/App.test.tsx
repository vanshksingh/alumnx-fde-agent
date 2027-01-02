import '@testing-library/jest-dom';
import { render, screen, fireEvent } from '@testing-library/react';
import { describe, it, expect, vi } from 'vitest';
import { AuthScreen } from './components/AuthScreen';
import { TokenModal } from './components/TokenModal';
import { sanitizeAnalyticsForExport } from './utils/exportAnalyticsPdf';

describe('AuthScreen', () => {
  it('renders guest entry and switches between Sign In and Create Account', () => {
    const onAuth = vi.fn();
    render(<AuthScreen darkMode={false} onToggleDarkMode={vi.fn()} onAuthenticated={onAuth} />);

    expect(screen.getByRole('button', { name: /continue as guest/i })).toBeInTheDocument();
    expect(screen.getAllByRole('button', { name: /sign in/i }).length).toBeGreaterThanOrEqual(1);

    fireEvent.click(screen.getByRole('button', { name: /create account/i }));
    expect(screen.getByPlaceholderText(/your name/i)).toBeInTheDocument();
  });
});

describe('TokenModal', () => {
  it('shows cache hit rate when cached tokens are present', () => {
    render(
      <TokenModal
        open={true}
        onClose={vi.fn()}
        title="Test Chat"
        summary={{
          input_tokens: 2000,
          cached_input_tokens: 1500,
          cache_hit_pct: 75,
          output_tokens: 200,
          total_tokens: 2200,
          estimated_cost_usd: 0.000165,
          local_actual_cost_usd: 0,
          stages: [
            {
              stage: 'rag_answer',
              model: 'gpt-6-luna',
              input_tokens: 2000,
              output_tokens: 200,
              total_tokens: 2200,
              estimated_cost_usd: 0.000165,
            },
          ],
        }}
      />,
    );

    expect(screen.getByText(/cache hit: 75%/i)).toBeInTheDocument();
    expect(screen.getByText(/answer generation/i)).toBeInTheDocument();
  });
});

describe('sanitizeAnalyticsForExport', () => {
  it('omits conversation IDs, titles, and raw user questions', () => {
    const out = sanitizeAnalyticsForExport(
      {
        is_demo: true,
        kpis: {
          total_conversations: 2,
          total_queries: 5,
          total_responses: 5,
          total_tokens: 1000,
          total_input_tokens: 700,
          total_output_tokens: 300,
          estimated_cost_usd: 0.0012,
          local_actual_cost_usd: 0,
          resumes_analyzed: 1,
        },
        question_types: [{ category: 'Programs\n<script>', count: 5, percentage: 100 }],
        sentiment_distribution: {
          combined: { happy: 4, neutral: 1, not_happy: 0, total: 5 },
          human_provided: { happy: 2, neutral: 0, not_happy: 0, total: 2 },
          ai_evaluated: { happy: 2, neutral: 1, not_happy: 0, total: 3 },
        },
        feedback_source: { human_provided: 2, ai_evaluated: 3, human_pct: 40, ai_pct: 60 },
        token_trend: [],
        stage_breakdown: [],
        recent_conversations: [
          {
            conversation_id: 'secret-uuid-123',
            title: 'Private Resume Chat',
            sample_question: 'My phone number is 555-0199',
            category: 'Resume',
            sentiment: 'happy',
            feedback_source: 'Human Provided',
            human_feedback: 'happy',
            ai_sentiment: 'happy',
            input_tokens: 100,
            output_tokens: 50,
            total_tokens: 150,
            estimated_cost_usd: 0.0001,
            updated_at: '2027-01-01T00:00:00Z',
          },
        ],
      },
      7,
    );

    const serialized = JSON.stringify(out);
    expect(out.range_label).toBe('Last 7 Days');
    expect(serialized).not.toContain('secret-uuid-123');
    expect(serialized).not.toContain('Private Resume Chat');
    expect(serialized).not.toContain('555-0199');
    expect(out.question_types[0].category).not.toContain('\n');
  });
});
