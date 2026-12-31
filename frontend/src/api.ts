import type {
  AnalyticsData,
  ChatMessage,
  ConversationDetail,
  ConversationSummary,
  ConversationTokenSummary,
  FeedbackValue,
  HealthStatus,
} from './types';

async function apiFetch<T>(url: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(url, init);
  if (!resp.ok) {
    let detail = `Request failed (${resp.status})`;
    try {
      const data = await resp.json();
      if (data?.detail) detail = String(data.detail);
    } catch {
      // ignore json parse error
    }
    throw new Error(detail);
  }
  return resp.json() as Promise<T>;
}

export function fetchHealth(): Promise<HealthStatus> {
  return apiFetch<HealthStatus>('/api/health');
}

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

export function sendChatMessage(
  message: string,
  conversationId?: string,
): Promise<{
  conversation_id: string;
  user_message: ChatMessage;
  assistant_message: ChatMessage;
  conversation_tokens: ConversationTokenSummary;
}> {
  return apiFetch('/api/chat', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      conversation_id: conversationId ?? null,
      message,
    }),
  });
}

export function uploadResume(
  conversationId: string,
  file: File,
  note?: string,
): Promise<{
  conversation_id: string;
  user_message: ChatMessage;
  assistant_message: ChatMessage;
  conversation_tokens: ConversationTokenSummary;
}> {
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
