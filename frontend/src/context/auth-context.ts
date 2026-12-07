import { createContext } from 'react'
import type { AuthStatus, LoginRequest, PublicUser, RegisterRequest } from '../types/auth'

export interface AuthContextValue {
  status: AuthStatus
  user: PublicUser | null
  notice: string | null
  login: (credentials: LoginRequest) => Promise<void>
  register: (data: RegisterRequest) => Promise<PublicUser>
  logout: () => void
  retry: () => void
}
export const AuthContext = createContext<AuthContextValue | undefined>(undefined)
