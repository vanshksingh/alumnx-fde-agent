import '@testing-library/jest-dom';
import { render, screen, fireEvent } from '@testing-library/react';
import { describe, it, expect, vi } from 'vitest';
import { AuthScreen } from './components/AuthScreen';
import { TokenModal } from './components/TokenModal';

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
