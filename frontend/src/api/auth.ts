import type { LoginRequest, PublicUser, RegisterRequest, TokenResponse } from '../types/auth'
import { apiClient } from './client'

export const authApi = {
  register: (body: RegisterRequest) => apiClient.request<PublicUser>('/auth/register', {
    method: 'POST', body, authenticated: false,
  }),
  login: (body: LoginRequest) => apiClient.request<TokenResponse>('/auth/login', {
    method: 'POST', body, authenticated: false,
  }),
  me: (signal?: AbortSignal) => apiClient.request<PublicUser>('/auth/me', { signal }),
}
