/** Mirrors backend/app/schemas/auth.py. Dates are ISO strings on the wire. */
export interface LoginRequest { email: string; password: string }
export interface RegisterRequest extends LoginRequest { name: string }
export interface PublicUser { id: number; name: string; email: string; created_at: string }
export interface TokenResponse { access_token: string; token_type: 'bearer'; expires_in: number }
export interface Session { accessToken: string; expiresAt: number }
export type AuthStatus = 'checking' | 'anonymous' | 'authenticated' | 'unavailable'
