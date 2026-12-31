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

const API_BASE = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '');

function apiUrl(path: string): string {
  return `${API_BASE}${path}`;
}

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(apiUrl(path), {
    ...init,
    credentials: 'include',
  });
  if (!resp.ok) {
    let detail = `Request failed (${resp.status})`;
    try {
      const data = await resp.json();
      if (data?.detail) detail = String(data.detail);
    } catch {
      // ignore parse error
    }
    throw new Error(detail);
  }
  return resp.json() as Promise<T>;
}

// Health
export function fetchHealth(): Promise<HealthStatus> {
  return apiFetch<HealthStatus>('/api/health');
}

// Authentication
export function fetchAuthMe(): Promise<{ authenticated: boolean; user: AuthUser | null }> {
  return apiFetch('/api/auth/me');
}

export async function loginUser(email: string, password: string): Promise<AuthUser> {
  const data = await apiFetch<{ user: AuthUser }>('/api/auth/login', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, password }),
  });
  return data.user;
}

export async function registerUser(
  email: string,
  displayName: string,
  password: string,
): Promise<AuthUser> {
  const data = await apiFetch<{ user: AuthUser }>('/api/auth/register', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, display_name: displayName, password }),
  });
  return data.user;
}

export async function continueAsGuest(): Promise<AuthUser> {
  const data = await apiFetch<{ user: AuthUser }>('/api/auth/guest', {
    method: 'POST',
  });
  return data.user;
}

export function logoutUser(): Promise<{ logged_out: boolean }> {
  return apiFetch('/api/auth/logout', { method: 'POST' });
}

// Conversations
export async function fetchConversations(query?: string): Promise<ConversationSummary[]> {
  const qs = query?.trim() ? `?q=${encodeURIComponent(query.trim())}` : '';
  const data = await apiFetch<{ conversations: ConversationSummary[] }>(`/api/conversations${qs}`);
  return data.conversations;
}

export async function createConversation(title?: string): Promise<{ id: string; title: string }> {
  const data = await apiFetch<{ conversation: { id: string; title: string } }>('/api/conversations', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ title }),
  });
  return data.conversation;
}

export function fetchConversationDetail(id: string): Promise<ConversationDetail> {
  return apiFetch<ConversationDetail>(`/api/conversations/${encodeURIComponent(id)}`);
}

export function deleteConversation(id: string): Promise<{ deleted: boolean }> {
  return apiFetch<{ deleted: boolean }>(`/api/conversations/${encodeURIComponent(id)}`, {
    method: 'DELETE',
  });
}

export interface ChatTurnResponse {
  conversation_id: string;
  user_message: ChatMessage;
  assistant_message: ChatMessage;
  conversation_tokens: ConversationTokenSummary;
}

export function sendChatMessage(
  message: string,
  conversationId?: string,
): Promise<ChatTurnResponse> {
  return apiFetch('/api/chat', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      conversation_id: conversationId ?? null,
      message,
    }),
  });
}

export async function streamChatMessage(
  message: string,
  conversationId: string | undefined,
  callbacks: {
    onStart?: (data: { conversation_id: string; user_message: ChatMessage }) => void;
    onDelta?: (text: string) => void;
    onDone?: (data: ChatTurnResponse) => void;
  },
): Promise<void> {
  const resp = await fetch(apiUrl('/api/chat/stream'), {
    method: 'POST',
    credentials: 'include',
    headers: {
      'Content-Type': 'application/json',
      Accept: 'text/event-stream',
    },
    body: JSON.stringify({
      conversation_id: conversationId ?? null,
      message,
    }),
  });
  if (!resp.ok || !resp.body) {
    let detail = `Request failed (${resp.status})`;
    try {
      const err = await resp.json();
      if (err?.detail) detail = String(err.detail);
    } catch {
      // ignore
    }
    throw new Error(detail);
  }

  const reader = resp.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    const blocks = buffer.split('\n\n');
    buffer = blocks.pop() || '';

    for (const block of blocks) {
      let eventName = 'message';
      let dataLine = '';
      for (const line of block.split('\n')) {
        if (line.startsWith('event:')) eventName = line.slice(6).trim();
        else if (line.startsWith('data:')) dataLine += line.slice(5).trim();
      }
      if (!dataLine) continue;
      const parsed = JSON.parse(dataLine);
      if (eventName === 'start') callbacks.onStart?.(parsed);
      else if (eventName === 'delta') callbacks.onDelta?.(parsed.text || '');
      else if (eventName === 'done') callbacks.onDone?.(parsed);
      else if (eventName === 'error') throw new Error(parsed.detail || 'Stream error.');
    }
  }
}

export function uploadResume(
  conversationId: string,
  file: File,
  note?: string,
): Promise<ChatTurnResponse> {
  const form = new FormData();
  form.append('file', file);
  if (note && note.trim()) {
    form.append('note', note.trim());
  }
  return apiFetch(`/api/conversations/${encodeURIComponent(conversationId)}/resume`, {
    method: 'POST',
    body: form,
  });
}

export async function submitFeedback(
  messageId: string,
  feedback: FeedbackValue,
): Promise<ChatMessage> {
  const data = await apiFetch<{ message: ChatMessage }>(
    `/api/messages/${encodeURIComponent(messageId)}/feedback`,
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ feedback }),
    },
  );
  return data.message;
}

export function fetchAnalytics(days?: number | null): Promise<AnalyticsData> {
  const qs = days ? `?days=${days}` : '';
  return apiFetch<AnalyticsData>(`/api/analytics${qs}`);
}

export function fetchDemoAnalytics(): Promise<AnalyticsData> {
  return apiFetch<AnalyticsData>('/api/analytics/demo');
}
