import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  AlertTriangle,
  BarChart3,
  Cpu,
  FileUp,
  LogOut,
  Menu,
  MessageSquarePlus,
  Mic,
  MicOff,
  Moon,
  Paperclip,
  Search,
  Send,
  Sparkles,
  Sun,
  Trash2,
  X,
} from 'lucide-react';
import {
  createConversation,
  deleteConversation,
  fetchAnalytics,
  fetchAuthMe,
  fetchConversationDetail,
  fetchConversations,
  fetchHealth,
  logoutUser,
  streamChatMessage,
  submitFeedback,
  uploadResume,
} from './api';
import { AnalyticsDashboard } from './components/AnalyticsDashboard';
import { AssistantAvatar } from './components/AssistantAvatar';
import { getCategoryBadgeClass } from './utils/categoryStyle';
import { formatLocalDate } from './utils/date';
import { AuthScreen } from './components/AuthScreen';
import { MessageBubble } from './components/MessageBubble';
import { TokenModal } from './components/TokenModal';
import { useSpeechInput } from './hooks/useSpeechInput';
import type {
  AnalyticsData,
  AuthUser,
  ChatMessage,
  ConversationDetail,
  ConversationSummary,
  ConversationTokenSummary,
  FeedbackValue,
  HealthStatus,
} from './types';

const SUGGESTED_PROMPTS = [
  'What programs does Alumnx AI Labs offer and what are the fees?',
  'Tell me about Vijender Pochampally and his background.',
  'What do you build in the 6-week AI FDE Accelerator curriculum?',
  'What are the FDE Talent Hunt prizes and submission deadline?',
  'Find AI Engineer jobs on Alumnx Jobs.',
];

const EMPTY_TOKENS: ConversationTokenSummary = {
  input_tokens: 0,
  output_tokens: 0,
  total_tokens: 0,
  estimated_cost_usd: 0,
  local_actual_cost_usd: 0,
  stages: [],
};

export function App() {
  const searchParams = typeof window !== 'undefined' ? new URLSearchParams(window.location.search) : null;
  const previewLoader = searchParams?.get('previewLoader') === '1';
  const previewAnalyticsLoader = searchParams?.get('previewAnalyticsLoader') === '1';

  const [view, setView] = useState<'chat' | 'analytics'>(previewAnalyticsLoader ? 'analytics' : 'chat');
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [authUser, setAuthUser] = useState<AuthUser | null>(null);
  const [authChecked, setAuthChecked] = useState(false);
  const [darkMode, setDarkMode] = useState<boolean>(() => {
    try {
      return localStorage.getItem('alumnx-theme') === 'dark';
    } catch {
      return false;
    }
  });

  useEffect(() => {
    document.documentElement.classList.toggle('dark', darkMode);
    try {
      localStorage.setItem('alumnx-theme', darkMode ? 'dark' : 'light');
    } catch {
      // ignore storage failure
    }
  }, [darkMode]);

  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [conversations, setConversations] = useState<ConversationSummary[]>([]);
  const [searchQuery, setSearchQuery] = useState('');

  const [activeConvId, setActiveConvId] = useState<string | null>(null);
  const [activeDetail, setActiveDetail] = useState<ConversationDetail | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [convTokens, setConvTokens] = useState<ConversationTokenSummary>(EMPTY_TOKENS);

  const [inputText, setInputText] = useState('');
  const [pendingResume, setPendingResume] = useState<File | null>(null);
  const [sending, setSending] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [dragActive, setDragActive] = useState(false);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);

  const [tokenModalOpen, setTokenModalOpen] = useState(false);

  const [analytics, setAnalytics] = useState<AnalyticsData | null>(null);
  const [analyticsLoading, setAnalyticsLoading] = useState(false);
  const [daysFilter, setDaysFilter] = useState<number | null>(null);
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);
  const detailCacheRef = useRef<Record<string, ConversationDetail>>({});
  const prefetchInFlightRef = useRef<Set<string>>(new Set());
  const confirmDeleteTimerRef = useRef<number | null>(null);

  const fileInputRef = useRef<HTMLInputElement | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement | null>(null);
  const chatEndRef = useRef<HTMLDivElement | null>(null);
  const lastScrollSignalRef = useRef<string>('');

  const {
    listening,
    toggle: handleToggleSpeech,
    haloRef,
    barRefs,
  } = useSpeechInput({
    currentText: inputText,
    onTextChange: setInputText,
    onError: (msg) => setErrorBanner(msg),
  });

  const refreshHealth = useCallback(async () => {
    try {
      const h = await fetchHealth();
      setHealth(h);
    } catch {
      setHealth({
        status: 'degraded',
        llm_provider: 'ollama',
        ollama: { status: 'unavailable', error: 'Cannot reach backend server.' },
        kb_chunks: 0,
        conversations: 0,
        mcp_configured: false,
      });
    }
  }, []);

  const loadConversations = useCallback(async (q?: string) => {
    try {
      const list = await fetchConversations(q);
      setConversations(list);
    } catch {
      // handled silently if initial boot
    }
  }, []);

  const prefetchConversation = useCallback(async (id: string) => {
    if (detailCacheRef.current[id] || prefetchInFlightRef.current.has(id)) return;
    prefetchInFlightRef.current.add(id);
    try {
      const detail = await fetchConversationDetail(id);
      if (!detailCacheRef.current[id]) {
        detailCacheRef.current[id] = detail;
      }
    } catch {
      // silent background prefetch failure
    } finally {
      prefetchInFlightRef.current.delete(id);
    }
  }, []);

  const openConversation = useCallback(async (id: string) => {
    setErrorBanner(null);
    const cached = detailCacheRef.current[id];
    setActiveConvId(id);
    setView('chat');
    setSidebarOpen(false);
    if (cached) {
      setActiveDetail(cached);
      setMessages(cached.messages);
      setConvTokens(cached.conversation.token_summary);
    }
    try {
      const detail = await fetchConversationDetail(id);
      detailCacheRef.current[id] = detail;
      setActiveDetail(detail);
      setMessages(detail.messages);
      setConvTokens(detail.conversation.token_summary);
    } catch (err) {
      if (!cached) {
        setErrorBanner(err instanceof Error ? err.message : 'Failed to load conversation.');
      }
    }
  }, []);

  const loadAnalytics = useCallback(async (days: number | null) => {
    setAnalyticsLoading(true);
    try {
      const res = await fetchAnalytics(days);
      setAnalytics(res);
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : 'Failed to load analytics.');
    } finally {
      setAnalyticsLoading(false);
    }
  }, []);

  useEffect(() => {
    refreshHealth();
    fetchAuthMe()
      .then((res) => {
        if (res.authenticated && res.user) setAuthUser(res.user);
      })
      .catch(() => {})
      .finally(() => setAuthChecked(true));
  }, [refreshHealth]);

  useEffect(() => {
    if (!authUser) return;
    loadConversations();
  }, [authUser, loadConversations]);

  useEffect(() => {
    if (!authUser) return;
    const timer = setTimeout(() => {
      loadConversations(searchQuery);
    }, 200);
    return () => clearTimeout(timer);
  }, [authUser, searchQuery, loadConversations]);

  useEffect(() => {
    if (!authUser || searchQuery.trim() || conversations.length === 0) return;
    let cancelled = false;
    const targets = conversations
      .slice(0, 5)
      .map((c) => c.id)
      .filter((id) => id !== activeConvId && !detailCacheRef.current[id]);
    if (targets.length === 0) return;

    const runPrefetch = async () => {
      for (const id of targets) {
        if (cancelled) return;
        await prefetchConversation(id);
      }
    };

    const win = window as Window & {
      requestIdleCallback?: (cb: () => void, opts?: { timeout: number }) => number;
      cancelIdleCallback?: (handle: number) => void;
    };
    if (win.requestIdleCallback) {
      const handle = win.requestIdleCallback(() => {
        void runPrefetch();
      }, { timeout: 1500 });
      return () => {
        cancelled = true;
        win.cancelIdleCallback?.(handle);
      };
    }

    const timer = window.setTimeout(() => {
      void runPrefetch();
    }, 600);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [authUser, conversations, activeConvId, searchQuery, prefetchConversation]);

  useEffect(() => {
    if (view === 'analytics' && authUser) {
      loadAnalytics(daysFilter);
    }
  }, [view, daysFilter, authUser, loadAnalytics]);

  useEffect(() => {
    const lastMsg = messages[messages.length - 1];
    const signal = `${activeConvId || ''}:${messages.length}:${lastMsg?.id || ''}:${lastMsg?.content.length || 0}:${sending ? 1 : 0}:${uploading ? 1 : 0}`;
    if (signal !== lastScrollSignalRef.current) {
      lastScrollSignalRef.current = signal;
      chatEndRef.current?.scrollIntoView({ behavior: 'smooth' });
    }
  }, [activeConvId, messages, sending, uploading]);

  useEffect(() => {
    const el = textareaRef.current;
    if (!el) return;
    el.style.height = 'auto';
    el.style.height = `${Math.min(el.scrollHeight, 128)}px`;
  }, [inputText]);

  const handleNewChat = () => {
    setActiveConvId(null);
    setActiveDetail(null);
    setMessages([]);
    setConvTokens(EMPTY_TOKENS);
    setErrorBanner(null);
    setView('chat');
    setSidebarOpen(false);
  };

  const handleDeleteConversation = async (e: React.MouseEvent, id: string) => {
    e.stopPropagation();
    if (confirmDeleteId !== id) {
      setConfirmDeleteId(id);
      if (confirmDeleteTimerRef.current) window.clearTimeout(confirmDeleteTimerRef.current);
      confirmDeleteTimerRef.current = window.setTimeout(() => setConfirmDeleteId(null), 3000);
      return;
    }
    setConfirmDeleteId(null);
    if (confirmDeleteTimerRef.current) window.clearTimeout(confirmDeleteTimerRef.current);
    try {
      await deleteConversation(id);
      delete detailCacheRef.current[id];
      if (activeConvId === id) {
        handleNewChat();
      }
      await loadConversations(searchQuery);
      if (analytics) {
        loadAnalytics(daysFilter);
      }
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : 'Failed to delete conversation.');
    }
  };

  const handleLogout = async () => {
    try {
      await logoutUser();
    } catch {
      // ignore logout network failure
    }
    setAuthUser(null);
    detailCacheRef.current = {};
    setConversations([]);
    setActiveConvId(null);
    setActiveDetail(null);
    setMessages([]);
    setConvTokens(EMPTY_TOKENS);
    setAnalytics(null);
    setView('chat');
  };

  const handleSendText = async (overrideText?: string) => {
    if (!overrideText && pendingResume) {
      await handleSendResume(pendingResume, inputText);
      return;
    }
    const text = (overrideText ?? inputText).trim();
    if (!text || sending || uploading) return;

    setErrorBanner(null);
    if (!overrideText) setInputText('');
    setSending(true);

    const tempUserId = `temp-u-${Date.now()}`;
    const tempAsstId = `temp-a-${Date.now()}`;
    const optimisticMsg: ChatMessage = {
      id: tempUserId,
      conversation_id: activeConvId || 'pending',
      role: 'user',
      content: text,
      message_type: 'text',
      citations: [],
      metadata: {},
      question_category: null,
      human_feedback: null,
      ai_sentiment: null,
      ai_sentiment_reason: '',
      input_tokens: 0,
      output_tokens: 0,
      total_tokens: 0,
      estimated_cost_usd: 0,
      stages: [],
      created_at: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, optimisticMsg]);

    let streamedText = '';
    try {
      let resolvedConvId = activeConvId ?? undefined;
      await streamChatMessage(text, activeConvId ?? undefined, {
        onStart: (data) => {
          resolvedConvId = data.conversation_id;
          setActiveConvId(data.conversation_id);
          setMessages((prev) => [
            ...prev.filter((m) => m.id !== tempUserId),
            data.user_message,
          ]);
        },
        onDelta: (chunk) => {
          streamedText += chunk;
          const draftAsst: ChatMessage = {
            id: tempAsstId,
            conversation_id: resolvedConvId || 'pending',
            role: 'assistant',
            content: streamedText,
            message_type: 'kb_answer',
            citations: [],
            metadata: {},
            question_category: null,
            human_feedback: null,
            ai_sentiment: null,
            ai_sentiment_reason: '',
            input_tokens: 0,
            output_tokens: 0,
            total_tokens: 0,
            estimated_cost_usd: 0,
            stages: [],
            created_at: new Date().toISOString(),
          };
          setMessages((prev) => [
            ...prev.filter((m) => m.id !== tempAsstId),
            draftAsst,
          ]);
        },
        onDone: async (res) => {
          setActiveConvId(res.conversation_id);
          setMessages((prev) => [
            ...prev.filter((m) => m.id !== tempUserId && m.id !== tempAsstId && m.id !== res.user_message.id),
            res.user_message,
            res.assistant_message,
          ]);
          setConvTokens(res.conversation_tokens);
          const detail = await fetchConversationDetail(res.conversation_id);
          detailCacheRef.current[res.conversation_id] = detail;
          setActiveDetail(detail);
          await loadConversations(searchQuery);
        },
      });
    } catch (err) {
      setMessages((prev) => prev.filter((m) => m.id !== tempUserId && m.id !== tempAsstId));
      setErrorBanner(err instanceof Error ? err.message : 'Failed to send message.');
    } finally {
      setSending(false);
    }
  };

  const handleStageResume = (file: File) => {
    if (sending || uploading) return;
    const ext = file.name.split('.').pop()?.toLowerCase() || '';
    if (!['pdf', 'docx', 'doc', 'txt'].includes(ext)) {
      setErrorBanner('Please upload a resume in PDF (.pdf), Word (.docx, .doc), or Text (.txt) format.');
      return;
    }
    setErrorBanner(null);
    setPendingResume(file);
    if (fileInputRef.current) fileInputRef.current.value = '';
  };

  const handleSendResume = async (file: File, noteText: string) => {
    if (sending || uploading) return;
    const ext = file.name.split('.').pop()?.toLowerCase() || '';
    const cleanNote = noteText.trim();

    setErrorBanner(null);
    setPendingResume(null);
    setInputText('');
    setUploading(true);
    const tempResumeId = `temp-resume-${Date.now()}`;
    const extDot = `.${ext}`;
    const optimisticResumeMsg: ChatMessage = {
      id: tempResumeId,
      conversation_id: activeConvId || 'pending',
      role: 'user',
      content: cleanNote || `Uploaded resume: ${file.name}`,
      message_type: 'resume_upload',
      citations: [],
      metadata: {
        filename: file.name,
        file_size_bytes: file.size,
        file_ext: extDot,
        note: cleanNote || undefined,
      },
      question_category: 'Job Opportunities',
      human_feedback: null,
      ai_sentiment: null,
      ai_sentiment_reason: '',
      input_tokens: 0,
      output_tokens: 0,
      total_tokens: 0,
      estimated_cost_usd: 0,
      stages: [],
      created_at: new Date().toISOString(),
    };
    setMessages((prev) => [...prev, optimisticResumeMsg]);

    try {
      let convId = activeConvId;
      if (!convId) {
        const created = await createConversation(`Resume: ${file.name}`);
        convId = created.id;
        setActiveConvId(convId);
      }

      const res = await uploadResume(convId, file, cleanNote);
      setMessages((prev) => [
        ...prev.filter((m) => m.id !== tempResumeId),
        res.user_message,
        res.assistant_message,
      ]);
      setConvTokens(res.conversation_tokens);
      const detail = await fetchConversationDetail(convId);
      detailCacheRef.current[convId] = detail;
      setActiveDetail(detail);
      await loadConversations(searchQuery);
    } catch (err) {
      setMessages((prev) => prev.filter((m) => m.id !== tempResumeId));
      setErrorBanner(err instanceof Error ? err.message : 'Resume analysis failed.');
    } finally {
      setUploading(false);
    }
  };

  const handleFeedback = async (messageId: string, feedback: FeedbackValue) => {
    try {
      const updated = await submitFeedback(messageId, feedback);
      setMessages((prev) => prev.map((m) => (m.id === messageId ? updated : m)));
      if (activeConvId && detailCacheRef.current[activeConvId]) {
        const cached = detailCacheRef.current[activeConvId];
        detailCacheRef.current[activeConvId] = {
          ...cached,
          messages: cached.messages.map((m) => (m.id === messageId ? updated : m)),
        };
      }
      await loadConversations(searchQuery);
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : 'Failed to save feedback.');
    }
  };

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault();
    setDragActive(false);
    const file = e.dataTransfer.files?.[0];
    if (file) handleStageResume(file);
  };

  const ollamaHealthy = health?.ollama?.status === 'ok';
  const activeProviderLabel = health?.ai_provider
    ? `${health.ai_provider.toUpperCase()} · ${health.chat_model || health.ollama?.chat_model || ''}`
    : `Ollama · ${health?.ollama?.chat_model || ''}`;

  if (!authChecked || previewLoader) {
    return (
      <div
        className="whatsapp-wallpaper h-dvh w-screen flex items-center justify-center p-4"
        role="status"
        aria-live="polite"
        aria-label="Loading Alumnx AI Labs"
      >
        <div className="flex flex-col items-center gap-3">
          <div className="relative flex items-center justify-center">
            <span
              className="absolute inset-[-5px] rounded-full border-2 border-[#00A884]/20 border-t-[#00A884] animate-spin"
              aria-hidden="true"
            />
            <AssistantAvatar size="lg" />
          </div>
          <span className="text-sm font-semibold text-[#075E54] dark:text-[#e9edef] tracking-tight">
            Alumnx AI Labs
          </span>
        </div>
      </div>
    );
  }

  if (!authUser) {
    return (
      <AuthScreen
        darkMode={darkMode}
        onToggleDarkMode={() => setDarkMode((d) => !d)}
        onAuthenticated={(user) => {
          setAuthUser(user);
          setErrorBanner(null);
        }}
      />
    );
  }

  return (
    <div className="flex h-dvh w-screen overflow-hidden bg-[#eae6df] dark:bg-[#111b21] text-slate-900 dark:text-[#e9edef]">
      {/* Mobile Sidebar Backdrop */}
      {sidebarOpen && (
        <div
          className="fixed inset-0 z-30 bg-black/40 md:hidden"
          onClick={() => setSidebarOpen(false)}
        />
      )}

      {/* Left Sidebar (WhatsApp Web style) */}
      <aside
        className={`fixed inset-y-0 left-0 z-40 flex w-80 flex-col border-r border-slate-200 dark:border-[#2a3942] bg-white dark:bg-[#111b21] transition-transform md:static md:translate-x-0 ${
          sidebarOpen ? 'translate-x-0' : '-translate-x-full'
        }`}
      >
        {/* Sidebar Top Header */}
        <div className="h-16 shrink-0 bg-[#075E54] dark:bg-[#202c33] px-4 text-white flex items-center justify-between border-r border-emerald-950/30 dark:border-[#2a3942]">
          <div className="flex items-center gap-2.5">
            <AssistantAvatar size="md" />
            <div>
              <div className="text-sm font-bold leading-tight">Alumnx AI Labs</div>
              <div className="flex items-center gap-1.5 text-[11px] text-emerald-100 dark:text-slate-300">
                <span
                  className={`h-2 w-2 rounded-full ${
                    ollamaHealthy ? 'bg-emerald-300' : 'bg-rose-400'
                  }`}
                />
                <span>{ollamaHealthy ? activeProviderLabel : `${health?.ai_provider || 'Provider'} offline`}</span>
              </div>
            </div>
          </div>

          <div className="flex items-center gap-1">
            <button
              type="button"
              onClick={() => setDarkMode((d) => !d)}
              className="rounded-lg p-1.5 text-emerald-100 hover:bg-white/10 hover:text-white transition-colors"
              title={darkMode ? 'Switch to Day Mode' : 'Switch to Night Mode'}
              aria-label={darkMode ? 'Switch to Day Mode' : 'Switch to Night Mode'}
            >
              {darkMode ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
            </button>
            <button
              type="button"
              onClick={() => setSidebarOpen(false)}
              className="rounded-lg p-1 hover:bg-white/10 md:hidden"
            >
              <X className="h-5 w-5" />
            </button>
          </div>
        </div>

        {/* Navigation Switcher: Chat vs Analytics */}
        <div className="grid grid-cols-2 gap-1.5 bg-slate-100 dark:bg-[#111b21] p-2 border-b border-slate-200 dark:border-[#2a3942]">
          <button
            type="button"
            onClick={() => {
              setView('chat');
              setSidebarOpen(false);
            }}
            className={`flex items-center justify-center gap-1.5 rounded-lg py-1.5 text-xs font-semibold active:scale-[0.98] transition-all ${
              view === 'chat'
                ? 'bg-white dark:bg-[#2a3942] text-[#075E54] dark:text-emerald-300 shadow-xs'
                : 'text-slate-600 dark:text-slate-300 hover:bg-slate-200/70 dark:hover:bg-[#202c33] hover:text-slate-900 dark:hover:text-white'
            }`}
          >
            <Sparkles className="h-3.5 w-3.5" /> Chat Agent
          </button>
          <button
            type="button"
            onClick={() => {
              setView('analytics');
              setSidebarOpen(false);
            }}
            className={`flex items-center justify-center gap-1.5 rounded-lg py-1.5 text-xs font-semibold active:scale-[0.98] transition-all ${
              view === 'analytics'
                ? 'bg-[#075E54] dark:bg-[#00A884] text-white shadow-sm'
                : 'text-slate-600 dark:text-slate-300 hover:bg-slate-200/70 dark:hover:bg-[#202c33] hover:text-slate-900 dark:hover:text-white'
            }`}
          >
            <BarChart3 className="h-3.5 w-3.5" /> Analytics
          </button>
        </div>

        {/* Search + New Chat on one clean row */}
        <div className="p-2.5 flex items-center gap-2 border-b border-slate-200 dark:border-[#2a3942]">
          <div className="relative flex-1 min-w-0">
            <Search className="absolute left-2.5 top-2 h-3.5 w-3.5 text-slate-400" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search chats..."
              className="w-full rounded-lg bg-slate-100 dark:bg-[#202c33] pl-8 pr-3 py-1.5 text-xs text-slate-800 dark:text-[#e9edef] placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-emerald-500"
            />
          </div>
          <button
            type="button"
            onClick={handleNewChat}
            className="inline-flex items-center gap-1.5 shrink-0 rounded-lg bg-[#00A884] px-3 py-1.5 text-xs font-semibold text-white hover:bg-[#008f70] active:scale-[0.97] transition-all shadow-xs"
            title="Start a new conversation"
          >
            <MessageSquarePlus className="h-3.5 w-3.5" /> New
          </button>
        </div>

        {/* Persistent Conversation List */}
        <div className="flex-1 min-h-0 overflow-y-auto divide-y divide-slate-200/80 dark:divide-[#2a3942]">
          {conversations.length === 0 ? (
            <div className="p-6 text-center text-xs text-slate-400">
              No saved conversations yet. Ask a question or upload a resume to start!
            </div>
          ) : (
            conversations.map((conv) => {
              const isActive = conv.id === activeConvId && view === 'chat';
              return (
                <div
                  key={conv.id}
                  onClick={() => openConversation(conv.id)}
                  onMouseEnter={() => {
                    void prefetchConversation(conv.id);
                  }}
                  onFocus={() => {
                    void prefetchConversation(conv.id);
                  }}
                  className={`group cursor-pointer px-3.5 py-3 transition-colors ${
                    isActive
                      ? 'bg-emerald-50/90 dark:bg-[#2a3942] border-l-4 border-[#00A884]'
                      : 'hover:bg-slate-50 dark:hover:bg-[#202c33]'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="truncate text-xs font-semibold text-slate-900 dark:text-[#e9edef] flex-1 min-w-0">
                      {conv.title}
                    </div>
                    <div className="relative flex h-5 min-w-16 shrink-0 items-center justify-end">
                      <span
                        className={`font-mono text-[10px] text-slate-400 transition-opacity duration-150 ${
                          confirmDeleteId === conv.id ? 'opacity-0' : 'group-hover:opacity-0'
                        }`}
                      >
                        {conv.token_summary.total_tokens.toLocaleString()} tok
                      </span>
                      <button
                        type="button"
                        onClick={(e) => handleDeleteConversation(e, conv.id)}
                        className={`absolute right-0 rounded-md transition-all duration-150 ${
                          confirmDeleteId === conv.id
                            ? 'opacity-100 bg-rose-600 text-white px-1.5 py-0.5 text-[10px] font-semibold shadow-xs hover:bg-rose-700'
                            : 'opacity-0 group-hover:opacity-100 p-1 text-slate-400 hover:bg-rose-50 dark:hover:bg-rose-950/60 hover:text-rose-600 dark:hover:text-rose-400'
                        }`}
                        title={confirmDeleteId === conv.id ? 'Click again to delete permanently' : 'Delete conversation'}
                        aria-label={confirmDeleteId === conv.id ? 'Confirm delete conversation' : 'Delete conversation'}
                      >
                        {confirmDeleteId === conv.id ? 'Delete?' : <Trash2 className="h-3.5 w-3.5" />}
                      </button>
                    </div>
                  </div>
                  <p className="mt-0.5 truncate text-[11px] text-slate-500 dark:text-slate-400">
                    {(conv.last_message_preview || 'Empty conversation')
                      .replace(/[`*_#>]+/g, '')
                      .replace(/\s+[•\-]\s+/g, ' ')
                      .trim()}
                  </p>
                  <div className="mt-1.5 flex items-center justify-between text-[10px]">
                    <span
                      className={`rounded-md px-1.5 py-0.5 font-medium ${getCategoryBadgeClass(
                        conv.category && conv.category !== 'Others' ? conv.category : 'General Inquiry'
                      )}`}
                    >
                      {conv.category && conv.category !== 'Others' ? conv.category : 'General'}
                    </span>
                    <span className="text-slate-400 ml-auto">
                      {formatLocalDate(conv.updated_at)}
                    </span>
                  </div>
                </div>
              );
            })
          )}
        </div>

        {/* Footer Status & Account */}
        <div className="shrink-0 min-h-[68px] flex flex-col justify-center border-t border-slate-200 dark:border-[#2a3942] bg-[#f0f2f5] dark:bg-[#202c33] px-3.5 py-2.5 text-[11px] text-slate-500 dark:text-slate-400 space-y-1.5">
          <div className="flex items-center justify-between gap-2">
            <div className="min-w-0 truncate">
              <span className="font-semibold text-slate-700 dark:text-slate-200">{authUser.display_name}</span>
              <span className="ml-1.5 rounded bg-slate-200/80 dark:bg-[#2a3942] px-1.5 py-0.5 text-[9px] uppercase font-semibold text-slate-600 dark:text-slate-300">
                {authUser.role}
              </span>
            </div>
            <button
              type="button"
              onClick={handleLogout}
              className="inline-flex items-center gap-1 rounded-md px-1.5 py-0.5 text-slate-500 hover:bg-rose-50 dark:hover:bg-rose-950/60 hover:text-rose-600 dark:hover:text-rose-400 transition-colors shrink-0"
              title="Sign out"
            >
              <LogOut className="h-3.5 w-3.5" />
            </button>
          </div>
          <div className="flex items-center justify-between text-[10px]">
            <span>KB: {health?.kb_chunks ?? 0} chunks</span>
            <span>{health?.mcp_configured ? 'MCP Ready' : 'MCP Missing'}</span>
          </div>
        </div>
      </aside>

      {/* Main Content Area */}
      <main className="flex-1 flex flex-col min-w-0 min-h-0 overflow-hidden">
        {view === 'analytics' ? (
          <AnalyticsDashboard
            data={previewAnalyticsLoader ? null : analytics}
            loading={previewAnalyticsLoader || analyticsLoading}
            daysFilter={daysFilter}
            onDaysChange={setDaysFilter}
            onRefresh={() => loadAnalytics(daysFilter)}
            onOpenConversation={openConversation}
            onBackToChat={() => setView('chat')}
          />
        ) : (
          <div
            className="flex-1 flex flex-col min-h-0 relative"
            onDragOver={(e) => {
              e.preventDefault();
              setDragActive(true);
            }}
            onDragLeave={() => setDragActive(false)}
            onDrop={handleDrop}
          >
            {/* WhatsApp Chat Header */}
            <header className="h-16 shrink-0 bg-[#075E54] dark:bg-[#202c33] text-white px-4 flex items-center justify-between shadow-sm z-10 border-b border-transparent dark:border-[#2a3942]">
              <div className="flex items-center gap-3 min-w-0">
                <button
                  type="button"
                  onClick={() => setSidebarOpen(true)}
                  className="rounded-lg p-1.5 hover:bg-white/10 md:hidden"
                >
                  <Menu className="h-5 w-5" />
                </button>
                <AssistantAvatar size="md" />
                <div className="min-w-0">
                  <div className="font-semibold text-sm truncate">Alumnx AI Labs Assistant</div>
                  <div className="text-[11px] text-emerald-100 flex items-center gap-2 truncate">
                    <span>
                      {ollamaHealthy
                        ? 'online · RAG & MCP'
                        : `${(health?.ai_provider || 'Model').toUpperCase()} offline`}
                    </span>
                    {activeDetail?.conversation?.active_resume && (
                      <span className="rounded bg-white/15 px-1.5 py-0.5 text-[10px]">
                        Resume: {activeDetail.conversation.active_resume.filename}
                      </span>
                    )}
                  </div>
                </div>
              </div>

              <div className="flex items-center gap-2 shrink-0">
                <button
                  type="button"
                  onClick={() => setTokenModalOpen(true)}
                  className="inline-flex items-center gap-1.5 rounded-full bg-white/15 px-3 py-1.5 text-xs font-medium hover:bg-white/25 transition-colors"
                  title="View conversation token & cost breakdown"
                >
                  <Cpu className="h-3.5 w-3.5 text-emerald-200" />
                  <span className="hidden sm:inline font-mono">
                    {convTokens.total_tokens.toLocaleString()} tok · ${convTokens.estimated_cost_usd.toFixed(4)}
                  </span>
                  <span className="sm:hidden font-mono">{convTokens.total_tokens} tok</span>
                </button>
              </div>
            </header>

            {/* Provider Unavailable or Error Banner */}
            {(!ollamaHealthy && health) && (
              <div className="bg-rose-50 dark:bg-rose-950/60 border-b border-rose-200 dark:border-rose-800 px-4 py-2 text-xs text-rose-800 dark:text-rose-200 flex items-center gap-2">
                <AlertTriangle className="h-4 w-4 shrink-0 text-rose-600 dark:text-rose-400" />
                <span>
                  {health.ollama?.error ||
                    (health.ai_provider === 'ollama'
                      ? 'Local Ollama is unreachable at http://127.0.0.1:11434. Start Ollama to run inference.'
                      : `Model provider (${(health.ai_provider || 'AI').toUpperCase()}) is currently unavailable.`)}
                </span>
              </div>
            )}
            {errorBanner && (
              <div className="animate-wa-fade bg-amber-50 border-b border-amber-200 px-4 py-2 text-xs text-amber-900 flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <AlertTriangle className="h-4 w-4 shrink-0 text-amber-600" />
                  <span>{errorBanner}</span>
                </div>
                <button type="button" onClick={() => setErrorBanner(null)} className="text-amber-700">
                  <X className="h-4 w-4" />
                </button>
              </div>
            )}

            {/* Drag-and-Drop Overlay */}
            {dragActive && (
              <div className="animate-wa-fade absolute inset-0 z-20 flex items-center justify-center bg-emerald-900/40 backdrop-blur-[2px]">
                <div className="animate-wa-msg rounded-2xl bg-white px-8 py-6 text-center shadow-xl border-2 border-dashed border-emerald-500">
                  <FileUp className="animate-alumnx-float mx-auto h-10 w-10 text-emerald-600 mb-2" />
                  <div className="font-semibold text-slate-900">Drop your resume to analyze</div>
                  <div className="text-xs text-slate-500 mt-1">Supports PDF (.pdf), Word (.docx, .doc), and Text (.txt)</div>
                </div>
              </div>
            )}

            {/* Chat Messages Scroll Area */}
            <div className="whatsapp-wallpaper flex-1 min-h-0 overflow-y-auto px-3 sm:px-6 py-4 space-y-3">
              {messages.length === 0 ? (
                <div className="max-w-2xl mx-auto my-6 space-y-4">
                  <div className="animate-wa-msg rounded-2xl bg-white/95 dark:bg-[#202c33]/95 p-5 shadow-sm border border-slate-200/80 dark:border-[#2a3942] text-center space-y-3">
                    <div className="flex justify-center">
                      <div className="relative flex items-center justify-center">
                        <span
                          className="animate-alumnx-ring absolute inset-[-6px] rounded-full bg-[#00A884]/20 dark:bg-[#00A884]/25"
                          aria-hidden="true"
                        />
                        <div className="animate-alumnx-float">
                          <AssistantAvatar size="lg" />
                        </div>
                      </div>
                    </div>
                    <h2 className="text-base font-bold text-slate-900 dark:text-[#e9edef]">
                      Welcome to Alumnx AI Labs Assistant
                    </h2>
                    <p className="text-xs text-slate-600 dark:text-slate-300 leading-relaxed max-w-lg mx-auto">
                      Ask anything about Alumnx AI Labs programs, fees, curriculum, founder Vijender Pochampally,
                      success stories, or the FDE Talent Hunt, or upload your PDF, Word, or TXT resume to get
                      skill-ranked job recommendations directly from Alumnx Jobs.
                    </p>
                    <div className="pt-1 flex flex-wrap justify-center gap-2">
                      <button
                        type="button"
                        onClick={() => fileInputRef.current?.click()}
                        className="inline-flex items-center gap-1.5 rounded-full bg-[#00A884] px-4 py-2 text-xs font-semibold text-white hover:bg-[#008f70] active:scale-[0.98] transition-all shadow-xs"
                      >
                        <Paperclip className="h-3.5 w-3.5" /> Upload Resume (PDF / Word / TXT)
                      </button>
                    </div>
                  </div>

                  <div className="space-y-2">
                    <div className="text-center text-[11px] font-medium uppercase tracking-wider text-slate-500">
                      Try asking
                    </div>
                    <div className="flex flex-wrap justify-center gap-2">
                      {SUGGESTED_PROMPTS.map((q, i) => (
                        <button
                          key={q}
                          type="button"
                          onClick={() => handleSendText(q)}
                          style={{ animationDelay: `${80 + i * 45}ms` }}
                          className="animate-wa-fade rounded-full bg-white/90 dark:bg-[#202c33] hover:bg-white dark:hover:bg-[#2a3942] hover:-translate-y-0.5 active:scale-[0.98] border border-slate-200 dark:border-[#2a3942] px-3.5 py-1.5 text-xs text-slate-700 dark:text-[#e9edef] shadow-2xs transition-all"
                        >
                          {q}
                        </button>
                      ))}
                    </div>
                  </div>
                </div>
              ) : (
                messages.map((msg, idx) => {
                  const msgDay = formatLocalDate(msg.created_at, true);
                  const prevDay =
                    idx > 0
                      ? formatLocalDate(messages[idx - 1].created_at, true)
                      : null;
                  const showDatePill = idx === 0 || msgDay !== prevDay;
                  return (
                    <React.Fragment key={msg.id}>
                      {showDatePill && (
                        <div className="flex justify-center my-2">
                          <span className="rounded-lg bg-white/90 dark:bg-[#202c33]/95 px-3 py-1 text-[11px] font-medium text-slate-600 dark:text-slate-300 shadow-2xs border border-slate-200/70 dark:border-[#2a3942]">
                            {msgDay}
                          </span>
                        </div>
                      )}
                      <MessageBubble
                        message={msg}
                        onFeedback={handleFeedback}
                        onQuickPrompt={(p) => handleSendText(p)}
                        aiProvider={health?.ai_provider}
                      />
                    </React.Fragment>
                  );
                })
              )}

              {(sending || uploading) && (
                <div className="flex justify-start items-start gap-2 animate-wa-msg">
                  <div className="mt-0.5 shrink-0">
                    <AssistantAvatar size="sm" />
                  </div>
                  <div className="rounded-2xl rounded-tl-sm bg-white dark:bg-[#202c33] px-4 py-2.5 shadow-sm border border-slate-200 dark:border-[#2a3942] flex items-center gap-2.5 text-xs text-slate-600 dark:text-slate-300">
                    <div className="flex items-center gap-1" aria-hidden="true">
                      <span className="h-1.5 w-1.5 rounded-full bg-[#00A884] wa-typing-dot" />
                      <span className="h-1.5 w-1.5 rounded-full bg-[#00A884] wa-typing-dot" style={{ animationDelay: '0.15s' }} />
                      <span className="h-1.5 w-1.5 rounded-full bg-[#00A884] wa-typing-dot" style={{ animationDelay: '0.3s' }} />
                    </div>
                    <span>
                      {uploading
                        ? 'Analyzing resume & ranking Alumnx Jobs...'
                        : 'Typing...'}
                    </span>
                  </div>
                </div>
              )}
              <div ref={chatEndRef} />
            </div>

            {/* WhatsApp Input Footer */}
            <footer className="shrink-0 min-h-[68px] flex flex-col justify-center bg-[#f0f2f5] dark:bg-[#202c33] border-t border-slate-200 dark:border-[#2a3942] px-3 sm:px-4 py-3">
              <input
                ref={fileInputRef}
                type="file"
                accept=".pdf,.docx,.doc,.txt,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,application/msword,text/plain"
                className="hidden"
                onChange={(e) => {
                  const file = e.target.files?.[0];
                  if (file) handleStageResume(file);
                }}
              />
              {pendingResume && (
                <div className="w-full max-w-4xl mx-auto mb-2 flex items-center justify-between gap-2 rounded-xl bg-white dark:bg-[#2a3942] border border-emerald-300 dark:border-emerald-700/60 px-3 py-1.5 text-xs">
                  <div className="flex items-center gap-2 min-w-0">
                    <span className="rounded bg-emerald-100 dark:bg-emerald-900/60 px-1.5 py-0.5 text-[10px] font-bold uppercase text-emerald-800 dark:text-emerald-300">
                      {pendingResume.name.split('.').pop()}
                    </span>
                    <span className="truncate font-medium text-slate-800 dark:text-[#e9edef]">
                      {pendingResume.name}
                    </span>
                    <span className="hidden sm:inline text-slate-400 shrink-0">
                      (optional: add a note like &ldquo;looking for CSE jobs&rdquo;, then Send)
                    </span>
                  </div>
                  <button
                    type="button"
                    onClick={() => setPendingResume(null)}
                    className="rounded p-0.5 text-slate-400 hover:text-rose-600"
                    aria-label="Remove attached resume"
                  >
                    <X className="h-3.5 w-3.5" />
                  </button>
                </div>
              )}
              <div className="w-full max-w-4xl mx-auto flex items-end gap-2">
                <button
                  type="button"
                  onClick={() => fileInputRef.current?.click()}
                  disabled={sending || uploading}
                  className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-white dark:bg-[#2a3942] text-slate-600 dark:text-slate-300 hover:text-emerald-700 dark:hover:text-emerald-400 border border-slate-200 dark:border-[#3b4a54] shadow-2xs disabled:opacity-50 transition-colors"
                  title="Attach PDF, Word, or TXT resume"
                >
                  <Paperclip className="h-5 w-5" />
                </button>

                <div
                  className={`flex-1 flex items-center gap-2.5 rounded-2xl bg-white dark:bg-[#2a3942] px-4 py-2 border transition-colors ${
                    listening
                      ? 'border-[#00A884] ring-2 ring-emerald-200/70 dark:ring-emerald-900/60'
                      : 'border-slate-200 dark:border-[#3b4a54] focus-within:ring-2 focus-within:ring-emerald-500'
                  }`}
                >
                  <textarea
                    ref={textareaRef}
                    rows={1}
                    value={inputText}
                    onChange={(e) => setInputText(e.target.value)}
                    onKeyDown={(e) => {
                      if (e.key === 'Enter' && !e.shiftKey) {
                        e.preventDefault();
                        handleSendText();
                      } else if (e.key === 'Escape' && pendingResume) {
                        setPendingResume(null);
                      }
                    }}
                    placeholder={
                      listening
                        ? 'Listening...'
                        : pendingResume
                          ? 'Add preferences (e.g. "looking for CSE jobs in Hyderabad") or press Send...'
                          : 'Ask anything or attach a resume...'
                    }
                    className="w-full resize-none bg-transparent py-0.5 text-sm text-slate-900 dark:text-[#e9edef] placeholder:text-slate-400 dark:placeholder:text-slate-400 focus:outline-none max-h-32"
                  />
                  {listening && (
                    <div className="flex items-center gap-0.5 h-4 shrink-0" aria-hidden="true">
                      {[0, 1, 2, 3, 4].map((idx) => (
                        <span
                          key={idx}
                          ref={(el) => {
                            barRefs.current[idx] = el;
                          }}
                          className="w-1 rounded-full bg-slate-400"
                          style={{ height: '30%' }}
                        />
                      ))}
                    </div>
                  )}
                </div>

                {listening || (!inputText.trim() && !pendingResume) ? (
                  <div className="relative flex h-10 w-10 shrink-0 items-center justify-center">
                    {listening && (
                      <span
                        ref={haloRef}
                        className="pointer-events-none absolute inset-0 rounded-full bg-rose-500"
                        style={{ transform: 'scale(1.1)', opacity: 0.25 }}
                      />
                    )}
                    <button
                      type="button"
                      onClick={handleToggleSpeech}
                      disabled={sending || uploading}
                      className={`relative z-10 flex h-10 w-10 shrink-0 items-center justify-center rounded-full text-white disabled:opacity-50 transition-colors shadow-xs ${
                        listening
                          ? 'bg-rose-600 hover:bg-rose-700'
                          : 'bg-[#00A884] hover:bg-[#008f70]'
                      }`}
                      aria-label={listening ? 'Stop speech recognition' : 'Speak message'}
                      title={listening ? 'Listening... stops automatically on pause' : 'Speak to type'}
                    >
                      {listening ? <MicOff className="h-4 w-4" /> : <Mic className="h-4 w-4" />}
                    </button>
                  </div>
                ) : (
                  <button
                    type="button"
                    onClick={() => handleSendText()}
                    disabled={sending || uploading}
                    className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full bg-[#00A884] text-white hover:bg-[#008f70] disabled:opacity-50 transition-colors shadow-xs"
                    aria-label="Send message"
                    title="Send message"
                  >
                    <Send className="h-4 w-4" />
                  </button>
                )}
              </div>
            </footer>
          </div>
        )}
      </main>

      <TokenModal
        open={tokenModalOpen}
        onClose={() => setTokenModalOpen(false)}
        title={activeDetail?.conversation?.title || 'Current Conversation'}
        summary={convTokens}
        aiProvider={health?.ai_provider}
      />
    </div>
  );
}

export default App;
