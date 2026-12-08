import { apiClient } from './client'
import type { BookingDetail, BookingPage, ConversationDetail } from '../types/travel'

export const BOOKINGS_PAGE_SIZE = 20
export const bookingsApi = {
  list: (offset: number, signal: AbortSignal) => apiClient.request<BookingPage>(`bookings?limit=${BOOKINGS_PAGE_SIZE}&offset=${offset}`, { signal }),
  get: (id: number, signal: AbortSignal) => apiClient.request<BookingDetail>(`bookings/${id}`, { signal }),
  modify: (id: number, itineraryId: number, signal: AbortSignal) => apiClient.request<ConversationDetail>(`bookings/${id}/modification`,
    { method: 'POST', body: { expected_itinerary_id: itineraryId }, signal }),
  cancelModification: (id: number, modificationId: string, signal: AbortSignal) => apiClient.request<ConversationDetail>(`bookings/${id}/modification/cancel`,
    { method: 'POST', body: { modification_id: modificationId }, signal }),
}
