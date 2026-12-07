import { apiClient } from './client'
import type { BookingDetail, BookingPage } from '../types/travel'

export const BOOKINGS_PAGE_SIZE = 20
export const bookingsApi = {
  list: (offset: number, signal: AbortSignal) => apiClient.request<BookingPage>(`bookings?limit=${BOOKINGS_PAGE_SIZE}&offset=${offset}`, { signal }),
  get: (id: number, signal: AbortSignal) => apiClient.request<BookingDetail>(`bookings/${id}`, { signal }),
}
