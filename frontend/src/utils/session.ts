import type { Session } from '../types/auth'

export const SESSION_KEY = 'travel-ai.session.v1'
type Reason = 'login' | 'logout' | 'expired'
type Listener = (session: Session | null, reason: Reason) => void
const listeners = new Set<Listener>()
let memory: Session | null | undefined

/** Memory fallback keeps login usable if browser storage is disabled. */
export const sessionStore = {
  get(): Session | null {
    if (memory !== undefined) return memory
    try {
      const raw: unknown = JSON.parse(sessionStorage.getItem(SESSION_KEY) ?? 'null')
      if (raw && typeof raw === 'object' && 'accessToken' in raw && 'expiresAt' in raw
        && typeof raw.accessToken === 'string' && raw.accessToken.length > 0
        && typeof raw.expiresAt === 'number' && Number.isFinite(raw.expiresAt) && raw.expiresAt > 0) {
        memory = { accessToken: raw.accessToken, expiresAt: raw.expiresAt }
      } else {
        memory = null
        sessionStorage.removeItem(SESSION_KEY)
      }
    } catch { memory = null }
    return memory
  },
  set(session: Session | null, reason: Reason) {
    memory = session
    try {
      if (session) sessionStorage.setItem(SESSION_KEY, JSON.stringify(session))
      else sessionStorage.removeItem(SESSION_KEY)
    } catch { /* No persistent storage available; retain the memory session. */ }
    listeners.forEach(listener => listener(session, reason))
  },
  expireIfCurrent(token: string) {
    if (sessionStore.get()?.accessToken === token) sessionStore.set(null, 'expired')
  },
  subscribe(listener: Listener) {
    listeners.add(listener)
    return () => { listeners.delete(listener) }
  },
}
