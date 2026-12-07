import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { ApiError } from '../api/client'
import { authApi } from '../api/auth'
import { sessionStore } from '../utils/session'
import type { AuthStatus, LoginRequest, PublicUser } from '../types/auth'
import { AuthContext } from './auth-context'

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState(sessionStore.get)
  const [status, setStatus] = useState<AuthStatus>(() => sessionStore.get() ? 'checking' : 'anonymous')
  const [user, setUser] = useState<PublicUser | null>(null)
  const [notice, setNotice] = useState<string | null>(null)
  const operation = useRef(0)
  const invalidatePending = useCallback(() => { operation.current++ }, [])

  useEffect(() => sessionStore.subscribe((next, reason) => {
    setSession(next)
    if (next === null) {
      operation.current++
      setUser(null)
      setStatus('anonymous')
      setNotice(reason === 'expired' ? 'La sessione è scaduta. Accedi di nuovo per continuare.' : null)
    }
  }), [])

  const restore = useCallback(async (signal?: AbortSignal) => {
    const saved = sessionStore.get()
    if (!saved) return
    const current = ++operation.current
    if (saved.expiresAt <= Date.now()) {
      sessionStore.set(null, 'expired')
      return
    }
    setStatus('checking')
    try {
      const profile = await authApi.me(signal)
      if (current === operation.current && !signal?.aborted) {
        setUser(profile)
        setStatus('authenticated')
      }
    } catch (error) {
      if (current !== operation.current || signal?.aborted) return
      if (error instanceof ApiError && error.status === 401) sessionStore.set(null, 'expired')
      else setStatus('unavailable')
    }
  }, [])

  useEffect(() => {
    const controller = new AbortController()
    void restore(controller.signal)
    return () => { controller.abort(); invalidatePending() }
  }, [restore, invalidatePending])

  useEffect(() => {
    if (!session) return
    let timer: ReturnType<typeof setTimeout>
    const check = () => {
      const remaining = session.expiresAt - Date.now()
      if (remaining <= 0) sessionStore.expireIfCurrent(session.accessToken)
      else timer = setTimeout(check, Math.min(remaining, 2_147_483_647))
    }
    check()
    return () => clearTimeout(timer)
  }, [session])

  const login = useCallback(async (credentials: LoginRequest) => {
    const current = ++operation.current
    setNotice(null)
    try {
      const result = await authApi.login(credentials)
      if (current !== operation.current) return
      sessionStore.set({ accessToken: result.access_token, expiresAt: Date.now() + result.expires_in * 1000 }, 'login')
      const profile = await authApi.me()
      if (current === operation.current) {
        setUser(profile)
        setStatus('authenticated')
      }
    } catch (error) {
      if (current === operation.current) sessionStore.set(null, 'logout')
      throw error
    }
  }, [])

  const logout = useCallback(() => { sessionStore.set(null, 'logout') }, [])
  const retry = useCallback(() => { void restore() }, [restore])
  const value = useMemo(() => ({ status, user, notice, login, register: authApi.register, logout, retry }),
    [status, user, notice, login, logout, retry])
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}
