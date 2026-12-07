import { describe, expect, it, vi } from 'vitest'
import { ApiError, createApiClient } from './client'

describe('Fetch API client', () => {
  it('joins the configured base URL, JSON-encodes body and supplies Bearer', async () => {
    const fetcher = vi.fn().mockResolvedValue(new Response('{"id":7}', { status: 201 }))
    vi.stubGlobal('fetch', fetcher)
    const client = createApiClient({ baseUrl: '/api/v1/', getToken: () => 'test-token' })
    expect(await client.request<{ id: number }>('/items', { method: 'POST', body: { name: 'Test' } })).toEqual({ id: 7 })
    const [url, options] = fetcher.mock.calls[0] as [string, RequestInit]
    expect(url).toBe('/api/v1/items')
    expect(new Headers(options.headers).get('Authorization')).toBe('Bearer test-token')
    expect(new Headers(options.headers).get('Content-Type')).toBe('application/json')
    expect(options.body).toBe('{"name":"Test"}')
    expect(options.credentials).toBe('omit')
    expect(options.cache).toBe('no-store')
  })

  it('does not send an existing token to login or register', async () => {
    const fetcher = vi.fn().mockResolvedValue(new Response('{}'))
    vi.stubGlobal('fetch', fetcher)
    const client = createApiClient({ getToken: () => 'private-token' })
    await client.request('/auth/login', { authenticated: false, method: 'POST', body: {} })
    expect(new Headers(fetcher.mock.calls[0]?.[1].headers).has('Authorization')).toBe(false)
  })

  it('invalidates an authenticated 401 using the token of the failed request', async () => {
    const unauthorized = vi.fn()
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('{"detail":"PRIVATE"}', { status: 401 })))
    const client = createApiClient({ getToken: () => 'expired', onUnauthorized: unauthorized })
    await expect(client.request('/auth/me')).rejects.toMatchObject({ status: 401 })
    expect(unauthorized).toHaveBeenCalledExactlyOnceWith('expired')
  })

  it('does not invalidate a session for incorrect login credentials', async () => {
    const unauthorized = vi.fn()
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('{}', { status: 401 })))
    await expect(createApiClient({ onUnauthorized: unauthorized }).request('/auth/login', { authenticated: false }))
      .rejects.toMatchObject({ status: 401 })
    expect(unauthorized).not.toHaveBeenCalled()
  })

  it('maps FastAPI 422 locations without echoing inputs or internal details', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response(JSON.stringify({ detail: [
      { loc: ['body', 'password'], msg: 'PRIVATE', input: 'SECRET_PASSWORD' },
      { loc: ['body', 'email'], type: 'value_error' },
    ] }), { status: 422 })))
    const failure = await createApiClient().request('/auth/register').catch((error: unknown) => error)
    expect(failure).toBeInstanceOf(ApiError)
    expect(failure).toMatchObject({ status: 422, issues: [
      { field: 'password', message: expect.any(String) }, { field: 'email', message: expect.any(String) },
    ] })
    expect(JSON.stringify(failure)).not.toMatch(/PRIVATE|SECRET_PASSWORD/)
  })

  it.each([403, 409, 500, 503])('sanitizes HTTP %s, including non-JSON upstream failures', async status => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('<html>PRIVATE_SQL_CREDENTIALS</html>', { status })))
    const error = await createApiClient().request('/auth/me').catch((error: unknown) => error)
    expect(error).toMatchObject({ status })
    expect(String(error)).not.toContain('PRIVATE')
  })

  it('reports network failures without leaking the underlying exception', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('PRIVATE_URL')))
    await expect(createApiClient().request('/auth/me')).rejects.toMatchObject({ status: 0 })
  })

  it('passes through caller cancellation and accepts 204', async () => {
    const controller = new AbortController()
    const fetcher = vi.fn().mockResolvedValueOnce(new Response(null, { status: 204 }))
      .mockRejectedValueOnce(new DOMException('Aborted', 'AbortError'))
    vi.stubGlobal('fetch', fetcher)
    const client = createApiClient()
    expect(await client.request<void>('/empty', { signal: controller.signal })).toBeUndefined()
    expect(fetcher.mock.calls[0]?.[1].signal).toBeInstanceOf(AbortSignal)
    expect(fetcher.mock.calls[0]?.[1].signal.aborted).toBe(false)
    await expect(client.request('/auth/me')).rejects.toMatchObject({ name: 'AbortError' })
  })

  it('rejects invalid JSON in successful responses', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('invalid')))
    await expect(createApiClient().request('/auth/me')).rejects.toMatchObject({ status: 502 })
  })

  it('forwards cancellation while a request is in flight and removes its deadline', async () => {
    vi.useFakeTimers()
    const caller = new AbortController()
    const fetcher = vi.fn((_url: string, init: RequestInit) => new Promise<Response>((_resolve, reject) => {
      init.signal!.addEventListener('abort', () => reject(new DOMException('Aborted', 'AbortError')))
    }))
    vi.stubGlobal('fetch', fetcher)
    const result = createApiClient().request('/conversations', { signal: caller.signal }).catch((failure: unknown) => failure)
    caller.abort()
    expect(await result).toMatchObject({ name: 'AbortError' })
    expect(fetcher.mock.calls[0]![1].signal!.aborted).toBe(true)
    expect(vi.getTimerCount()).toBe(0)
  })

  it('uses a configurable deadline without retrying POST or exposing diagnostics', async () => {
    vi.useFakeTimers()
    const fetcher = vi.fn((_url: string, init: RequestInit) => new Promise<Response>((_resolve, reject) => {
      init.signal!.addEventListener('abort', () => reject(new DOMException('PRIVATE', 'AbortError')))
    }))
    vi.stubGlobal('fetch', fetcher)
    const result = createApiClient().request('/messages', { method: 'POST', timeoutMs: 120_000 }).catch((failure: unknown) => failure)
    await vi.advanceTimersByTimeAsync(119_999)
    expect(fetcher.mock.calls[0]![1].signal!.aborted).toBe(false)
    await vi.advanceTimersByTimeAsync(1)
    expect(await result).toMatchObject({ status: 0, timedOut: true })
    expect(String(await result)).not.toContain('PRIVATE')
    expect(fetcher).toHaveBeenCalledTimes(1)
    expect(vi.getTimerCount()).toBe(0)
  })
})
