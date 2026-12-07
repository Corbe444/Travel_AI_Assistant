import { sessionStore } from '../utils/session'

interface ValidationIssue { field: string; message: string }
interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  body?: unknown
  authenticated?: boolean
  signal?: AbortSignal
}
interface ClientOptions {
  baseUrl?: string
  getToken?: () => string | undefined
  onUnauthorized?: (token: string) => void
}

export class ApiError extends Error {
  constructor(public status: number, public issues: ValidationIssue[] = []) {
    super(status === 0 ? 'Connessione non riuscita. Controlla la rete e riprova.'
      : status === 401 ? 'La sessione non è valida. Accedi di nuovo.'
      : status === 422 ? 'Controlla i dati inseriti e riprova.'
      : status >= 500 ? 'Il servizio non è disponibile al momento. Riprova tra poco.'
      : 'Non è stato possibile completare la richiesta. Riprova.')
    this.name = 'ApiError'
  }
}

function validationIssues(payload: unknown): ValidationIssue[] {
  if (!payload || typeof payload !== 'object' || !('detail' in payload) || !Array.isArray(payload.detail)) return []
  return payload.detail.flatMap((issue: unknown) => {
    if (!issue || typeof issue !== 'object' || !('loc' in issue) || !Array.isArray(issue.loc)) return []
    const field: unknown = issue.loc.filter((item: unknown) => typeof item === 'string' && item !== 'body').at(-1)
    // Never echo raw backend errors, input, tokens, SQL or provider diagnostics.
    return typeof field === 'string' ? [{ field, message: 'Valore non valido. Controlla questo campo.' }] : []
  })
}

export function createApiClient({
  baseUrl = import.meta.env.VITE_API_BASE_URL || '/api/v1',
  getToken = () => sessionStore.get()?.accessToken,
  onUnauthorized = token => sessionStore.expireIfCurrent(token),
}: ClientOptions = {}) {
  const base = baseUrl.trim().replace(/\/+$/, '')
  return {
    async request<T>(path: string, options: RequestOptions = {}): Promise<T> {
      const token = options.authenticated === false ? undefined : getToken()
      const headers = new Headers({ Accept: 'application/json' })
      if (options.body !== undefined) headers.set('Content-Type', 'application/json')
      if (token) headers.set('Authorization', `Bearer ${token}`)
      let response: Response
      try {
        response = await fetch(`${base}/${path.replace(/^\/+/, '')}`, {
          method: options.method ?? 'GET', headers, signal: options.signal,
          ...(options.body !== undefined ? { body: JSON.stringify(options.body) } : {}),
          credentials: 'omit', cache: 'no-store',
        })
      } catch (error) {
        if (error instanceof DOMException && error.name === 'AbortError') throw error
        throw new ApiError(0)
      }
      let payload: unknown
      try { payload = response.status === 204 ? undefined : await response.json() }
      catch {
        if (response.ok) throw new ApiError(502)
      }
      if (!response.ok) {
        if (response.status === 401 && token) onUnauthorized(token)
        throw new ApiError(response.status, response.status === 422 ? validationIssues(payload) : [])
      }
      return payload as T
    },
  }
}

export const apiClient = createApiClient()
