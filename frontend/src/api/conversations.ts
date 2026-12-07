import { apiClient } from './client'
import type { ChatResponse, ConversationDetail, ConversationPage, MessagePage, PersistedItinerary } from '../types/travel'

export const CHAT_TIMEOUT_MS = 120_000
// Only the public chat response shape is made available to the chat UI on errors.
// Raw HTTPException/provider bodies remain private to the client.
export function decodeChatError(value: unknown): ChatResponse | undefined {
  if (!value || typeof value !== 'object') return
  const data = value as Partial<ChatResponse>
  if (typeof data.id !== 'number' || typeof data.message !== 'string' || !data.preferences
    || !Array.isArray(data.missing_fields) || !Array.isArray(data.unresolved_fields)
    || !Array.isArray(data.questions) || !('pending_booking' in data) || !('planning_result' in data)) return
  return value as ChatResponse
}
export const conversationsApi = {
  list: (offset: number, signal: AbortSignal) => apiClient.request<ConversationPage>(`conversations?limit=20&offset=${offset}`, { signal }),
  create: (signal: AbortSignal) => apiClient.request<ConversationDetail>('conversations', { method: 'POST', body: {}, signal }),
  get: (id: number, signal: AbortSignal) => apiClient.request<ConversationDetail>(`conversations/${id}`, { signal }),
  history: (id: number, signal: AbortSignal, beforeId?: number) => apiClient.request<MessagePage>(
    `conversations/${id}/messages?limit=50${beforeId === undefined ? '' : `&before_id=${beforeId}`}`, { signal }),
  send: (id: number, message: string, signal: AbortSignal) => apiClient.request<ChatResponse>(`conversations/${id}/messages`, {
    method: 'POST', body: { message }, signal, timeoutMs: CHAT_TIMEOUT_MS, decodeError: decodeChatError,
  }),
  itinerary: (id: number, signal: AbortSignal) => apiClient.request<PersistedItinerary>(`itineraries/${id}`, { signal }),
}
