import { apiClient } from './client'
import type { ImageAnalysis } from '../types/travel'

export const IMAGE_TIMEOUT_MS = 60_000
export function analyzeImage(id: number, image: File, signal: AbortSignal) {
  const form = new FormData()
  form.append('image', image)
  return apiClient.request<ImageAnalysis>(`conversations/${id}/images/analyze`, {
    method: 'POST', body: form, signal, timeoutMs: IMAGE_TIMEOUT_MS,
  })
}
