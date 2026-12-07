import { sessionStore } from '../utils/session'

interface ValidationIssue { field: string; message: string }
interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'PATCH' | 'DELETE'
  body?: unknown
  authenticated?: boolean
  signal?: AbortSignal
  timeoutMs?: number
  decodeError?: (payload: unknown) => unknown
}
interface ClientOptions {
  baseUrl?: string
  getToken?: () => string | undefined
  onUnauthorized?: (token: string) => void
}

export class ApiError extends Error {
  constructor(public status: number, public issues: ValidationIssue[] = [],
    public data?: unknown, public timedOut = false) {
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
      const multipart = options.body instanceof FormData
      if (options.body !== undefined && !multipart) headers.set('Content-Type', 'application/json')
      if (token) headers.set('Authorization', `Bearer ${token}`)
      const controller = new AbortController()
      const abort = () => controller.abort()
      options.signal?.addEventListener('abort', abort, { once: true })
      if (options.signal?.aborted) controller.abort()
      let timedOut = false
      const timer = setTimeout(() => { timedOut = true; controller.abort() }, options.timeoutMs ?? 20_000)
      try {
        const response = await fetch(`${base}/${path.replace(/^\/+/, '')}`, {
          method: options.method ?? 'GET', headers, signal: controller.signal,
          ...(options.body !== undefined ? { body: multipart ? options.body as FormData : JSON.stringify(options.body) } : {}),
          credentials: 'omit', cache: 'no-store',
        })
        let payload: unknown
        try { payload = response.status === 204 ? undefined : await response.json() }
        catch {
          if (response.ok) throw new ApiError(502)
        }
        if (!response.ok) {
          if (response.status === 401 && token) onUnauthorized(token)
          throw new ApiError(response.status, response.status === 422 ? validationIssues(payload) : [],
            options.decodeError?.(payload))
        }
        return payload as T
      } catch (error) {
        if (options.signal?.aborted) throw new DOMException('Aborted', 'AbortError')
        if (timedOut) throw new ApiError(0, [], undefined, true)
        if (error instanceof ApiError || (error instanceof DOMException && error.name === 'AbortError')) throw error
        throw new ApiError(0)
      } finally {
        clearTimeout(timer)
        options.signal?.removeEventListener('abort', abort)
      }
    },
  }
}

export const apiClient = createApiClient()
