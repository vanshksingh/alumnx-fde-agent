import React, { useState } from 'react';
import { ArrowRight, Loader2, Lock, Mail, Moon, Sparkles, Sun, User as UserIcon } from 'lucide-react';
import { continueAsGuest, loginUser, registerUser } from '../api';
import type { AuthUser } from '../types';
import { AssistantAvatar } from './AssistantAvatar';

interface Props {
  darkMode: boolean;
  onToggleDarkMode: () => void;
  onAuthenticated: (user: AuthUser) => void;
}

export const AuthScreen: React.FC<Props> = ({ darkMode, onToggleDarkMode, onAuthenticated }) => {
  const [mode, setMode] = useState<'login' | 'register'>('login');
  const [email, setEmail] = useState('');
  const [displayName, setDisplayName] = useState('');
  const [password, setPassword] = useState('');
  const [loading, setLoading] = useState<'submit' | 'guest' | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setLoading('submit');
    try {
      const user =
        mode === 'login'
          ? await loginUser(email.trim(), password)
          : await registerUser(email.trim(), displayName.trim(), password);
      onAuthenticated(user);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Authentication failed.');
    } finally {
      setLoading(null);
    }
  };

  const handleGuest = async () => {
    setError(null);
    setLoading('guest');
    try {
      const user = await continueAsGuest();
      onAuthenticated(user);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not start guest session.');
    } finally {
      setLoading(null);
    }
  };

  return (
    <div className="whatsapp-wallpaper h-dvh w-screen overflow-y-auto flex flex-col items-center justify-center p-4 relative text-slate-900 dark:text-[#e9edef]">
      <button
        type="button"
        onClick={onToggleDarkMode}
        className="absolute top-4 right-4 rounded-full bg-white/90 dark:bg-[#202c33] border border-slate-200 dark:border-[#2a3942] p-2 text-slate-700 dark:text-slate-200 shadow-sm hover:bg-white dark:hover:bg-[#2a3942] transition-colors"
        aria-label={darkMode ? 'Switch to Day Mode' : 'Switch to Night Mode'}
      >
        {darkMode ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
      </button>

      <div className="w-full max-w-md rounded-2xl bg-white/95 dark:bg-[#202c33]/95 shadow-xl border border-slate-200/80 dark:border-[#2a3942] overflow-hidden animate-wa-fade">
        <div className="bg-[#075E54] dark:bg-[#111b21] px-6 py-5 text-white flex items-center gap-3.5 border-b border-transparent dark:border-[#2a3942]">
          <div className="relative flex items-center justify-center shrink-0">
            <span
              className="animate-alumnx-ring absolute inset-[-5px] rounded-full bg-emerald-300/25"
              aria-hidden="true"
            />
            <AssistantAvatar size="md" />
          </div>
          <div>
            <h1 className="text-base font-bold leading-tight">Alumnx AI Labs</h1>
            <p className="text-xs text-emerald-100/90 dark:text-slate-300 mt-0.5">
              FDE Talent Hunt Assistant · Chat, Resume &amp; Jobs
            </p>
          </div>
        </div>

        <div className="p-6 space-y-5">
          {/* Primary Frictionless Guest Action for Evaluators */}
          <div className="space-y-2">
            <button
              type="button"
              onClick={handleGuest}
              disabled={loading !== null}
              className="w-full inline-flex items-center justify-center gap-2 rounded-xl bg-[#00A884] hover:bg-[#008f70] active:scale-[0.99] px-4 py-2.5 text-sm font-semibold text-white shadow-sm disabled:opacity-60 transition-all"
            >
              {loading === 'guest' ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <Sparkles className="h-4 w-4" />
              )}
              Continue as Guest
              <ArrowRight className="h-4 w-4" />
            </button>
            <p className="text-center text-[11px] text-slate-500 dark:text-slate-400">
              Instant isolated session for judges and evaluators. No signup required.
            </p>
          </div>

          <div className="flex items-center gap-3 text-[11px] uppercase tracking-wider text-slate-400">
            <div className="h-px flex-1 bg-slate-200 dark:bg-[#2a3942]" />
            <span>or sign in for saved history</span>
            <div className="h-px flex-1 bg-slate-200 dark:bg-[#2a3942]" />
          </div>

          {/* Login / Register Toggle */}
          <div className="grid grid-cols-2 gap-1 rounded-xl bg-slate-100 dark:bg-[#111b21] p-1">
            <button
              type="button"
              onClick={() => {
                setMode('login');
                setError(null);
              }}
              className={`rounded-lg py-1.5 text-xs font-semibold transition-all ${
                mode === 'login'
                  ? 'bg-white dark:bg-[#2a3942] text-[#075E54] dark:text-emerald-300 shadow-xs'
                  : 'text-slate-600 dark:text-slate-400'
              }`}
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={() => {
                setMode('register');
                setError(null);
              }}
              className={`rounded-lg py-1.5 text-xs font-semibold transition-all ${
                mode === 'register'
                  ? 'bg-white dark:bg-[#2a3942] text-[#075E54] dark:text-emerald-300 shadow-xs'
                  : 'text-slate-600 dark:text-slate-400'
              }`}
            >
              Create Account
            </button>
          </div>

          {error && (
            <div className="animate-wa-fade rounded-xl bg-rose-50 dark:bg-rose-950/60 border border-rose-200 dark:border-rose-800 px-3 py-2 text-xs text-rose-800 dark:text-rose-200">
              {error}
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-3">
            {mode === 'register' && (
              <div>
                <label className="block text-[11px] font-medium text-slate-600 dark:text-slate-300 mb-1">
                  Display Name
                </label>
                <div className="relative">
                  <UserIcon className="h-4 w-4 text-slate-400 absolute left-3 top-2.5" />
                  <input
                    type="text"
                    value={displayName}
                    onChange={(e) => setDisplayName(e.target.value)}
                    placeholder="Your name"
                    required
                    maxLength={80}
                    className="w-full rounded-xl bg-slate-50 dark:bg-[#111b21] border border-slate-200 dark:border-[#2a3942] pl-9 pr-3 py-2 text-sm text-slate-900 dark:text-[#e9edef] placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-[#00A884]"
                  />
                </div>
              </div>
            )}

            <div>
              <label className="block text-[11px] font-medium text-slate-600 dark:text-slate-300 mb-1">
                {mode === 'login' ? 'Email or Username' : 'Email Address'}
              </label>
              <div className="relative">
                <Mail className="h-4 w-4 text-slate-400 absolute left-3 top-2.5" />
                <input
                  type={mode === 'login' ? 'text' : 'email'}
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder={mode === 'login' ? 'you@example.com or Guest' : 'you@example.com'}
                  required
                  autoComplete="email"
                  className="w-full rounded-xl bg-slate-50 dark:bg-[#111b21] border border-slate-200 dark:border-[#2a3942] pl-9 pr-3 py-2 text-sm text-slate-900 dark:text-[#e9edef] placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-[#00A884]"
                />
              </div>
              {mode === 'login' && (
                <p className="mt-1 text-[10.5px] text-slate-500 dark:text-slate-400">
                  Test login: <strong>Guest</strong> / <strong>Guest</strong>
                </p>
              )}
            </div>

            <div>
              <label className="block text-[11px] font-medium text-slate-600 dark:text-slate-300 mb-1">
                Password
              </label>
              <div className="relative">
                <Lock className="h-4 w-4 text-slate-400 absolute left-3 top-2.5" />
                <input
                  type="password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder={mode === 'register' ? 'At least 8 characters' : 'Enter password'}
                  required
                  minLength={mode === 'register' ? 8 : 1}
                  autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
                  className="w-full rounded-xl bg-slate-50 dark:bg-[#111b21] border border-slate-200 dark:border-[#2a3942] pl-9 pr-3 py-2 text-sm text-slate-900 dark:text-[#e9edef] placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-[#00A884]"
                />
              </div>
            </div>

            <button
              type="submit"
              disabled={loading !== null}
              className="w-full inline-flex items-center justify-center gap-2 rounded-xl bg-[#075E54] hover:bg-[#064e46] active:scale-[0.99] px-4 py-2.5 text-sm font-semibold text-white disabled:opacity-60 transition-all"
            >
              {loading === 'submit' && <Loader2 className="h-4 w-4 animate-spin" />}
              {mode === 'login' ? 'Sign In' : 'Create Account'}
            </button>
          </form>
        </div>
      </div>
    </div>
  );
};
