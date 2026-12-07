import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { describe, expect, it, vi } from 'vitest'
import { AuthProvider } from '../context/AuthProvider'
import { AppRoutes } from './AppRoutes'
import { apiClient } from '../api/client'
import { SESSION_KEY, sessionStore } from '../utils/session'

const profile = { id: 7, name: 'Giulia Rossi', email: 'giulia@example.com', created_at: '2026-12-07T10:00:00Z' }
const token = { access_token: 'mock-access-token', token_type: 'bearer', expires_in: 3600 }
const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status })
function renderApp(path = '/login') {
  return render(<MemoryRouter initialEntries={[path]}><AuthProvider><AppRoutes /></AuthProvider></MemoryRouter>)
}
function mockHttp() {
  const handler = vi.fn<(url: string, init?: RequestInit) => Promise<Response>>(async url => {
    if (url.endsWith('/login')) return json(token)
    if (url.endsWith('/register')) return json(profile, 201)
    if (url.endsWith('/me')) return json(profile)
    if (url.includes('/conversations?')) return json({ items: [], total: 0, limit: 20, offset: 0 })
    if (url.includes('/bookings?')) return json({ items: [], total: 0, limit: 20, offset: 0 })
    throw new Error('Unexpected mocked route')
  })
  vi.stubGlobal('fetch', handler)
  return handler
}
async function fillLogin(password = 'correct-password') {
  const user = userEvent.setup()
  await user.type(screen.getByLabelText('Email'), 'giulia@example.com')
  await user.type(screen.getByLabelText('Password'), password)
  return user
}

describe('authentication and routing', () => {
  it.each(['/chat', '/bookings'])('redirects an anonymous visitor from %s to login', path => {
    const fetcher = mockHttp()
    renderApp(path)
    expect(screen.getByRole('heading', { name: 'Bentornato, esploratore.' })).toBeInTheDocument()
    expect(screen.queryByRole('navigation', { name: 'Navigazione principale' })).not.toBeInTheDocument()
    expect(fetcher).not.toHaveBeenCalled()
  })

  it('logs in, fetches the real public-user contract and logs out without a backend endpoint', async () => {
    const fetcher = mockHttp()
    renderApp()
    const user = await fillLogin('short') // Backend login accepts 1–128 characters.
    await user.click(screen.getByRole('button', { name: 'Accedi' }))
    expect(await screen.findByRole('heading', { name: /Ciao, Giulia/ })).toBeInTheDocument()
    expect(screen.getByText('Giulia Rossi')).toBeInTheDocument()
    expect(new Headers(fetcher.mock.calls[1]?.[1]?.headers).get('Authorization')).toBe('Bearer mock-access-token')
    expect(sessionStorage.getItem(SESSION_KEY)).toContain('mock-access-token')
    expect(sessionStorage.getItem(SESSION_KEY)).not.toContain('short')
    await user.click(screen.getByRole('button', { name: 'Logout' }))
    expect(await screen.findByRole('heading', { name: 'Bentornato, esploratore.' })).toBeInTheDocument()
    expect(sessionStorage.getItem(SESSION_KEY)).toBeNull()
    expect(fetcher.mock.calls.filter(([url]) => url.includes('/auth/'))).toHaveLength(2)
  })

  it('returns to bookings after an intercepted login and navigates to the chat', async () => {
    mockHttp()
    renderApp('/bookings')
    const user = await fillLogin()
    await user.click(screen.getByRole('button', { name: 'Accedi' }))
    expect(await screen.findByRole('heading', { name: 'Le mie prenotazioni.' })).toBeInTheDocument()
    await user.click(screen.getByRole('link', { name: 'Torna alla chat' }))
    expect(await screen.findByRole('heading', { name: /Ciao, Giulia/ })).toBeInTheDocument()
  })

  it('restores a session through /me and redirects an authenticated login visitor to chat', async () => {
    const fetcher = mockHttp()
    sessionStore.set({ accessToken: 'restored', expiresAt: Date.now() + 60_000 }, 'login')
    renderApp()
    expect(await screen.findByRole('heading', { name: /Ciao, Giulia/ })).toBeInTheDocument()
    expect(fetcher.mock.calls.filter(([url]) => url.includes('/auth/'))).toEqual([
      ['/api/v1/auth/me', expect.objectContaining({ method: 'GET' })],
    ])
  })

  it('rejects a locally expired session without a network request', async () => {
    const fetcher = mockHttp()
    sessionStore.set({ accessToken: 'expired', expiresAt: Date.now() - 1 }, 'login')
    renderApp('/chat')
    expect(await screen.findByRole('heading', { name: 'Bentornato, esploratore.' })).toBeInTheDocument()
    expect(screen.getByText(/La sessione è scaduta/)).toBeInTheDocument()
    expect(fetcher).not.toHaveBeenCalled()
    expect(sessionStore.get()).toBeNull()
  })

  it('expires the authenticated session on the client timer', async () => {
    vi.useFakeTimers()
    mockHttp()
    sessionStore.set({ accessToken: 'expiring', expiresAt: Date.now() + 1000 }, 'login')
    await act(async () => { renderApp('/chat') })
    expect(screen.getByRole('heading', { name: /Ciao, Giulia/ })).toBeInTheDocument()
    await act(async () => { await vi.advanceTimersByTimeAsync(1001) })
    expect(screen.getByRole('heading', { name: 'Bentornato, esploratore.' })).toBeInTheDocument()
    expect(sessionStore.get()).toBeNull()
  })

  it('clears session and redirects on a server 401 during recovery', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(json({ detail: 'Unauthorized' }, 401)))
    sessionStore.set({ accessToken: 'invalid', expiresAt: Date.now() + 60_000 }, 'login')
    renderApp('/bookings')
    expect(await screen.findByRole('heading', { name: 'Bentornato, esploratore.' })).toBeInTheDocument()
    expect(screen.getByText(/La sessione è scaduta/)).toBeInTheDocument()
    expect(sessionStore.get()).toBeNull()
  })

  it('expires an already authenticated session when a later protected request returns 401', async () => {
    const fetcher = mockHttp()
    sessionStore.set({ accessToken: 'active', expiresAt: Date.now() + 60_000 }, 'login')
    renderApp('/chat')
    await screen.findByRole('heading', { name: /Ciao, Giulia/ })
    fetcher.mockResolvedValueOnce(json({}, 401))
    await act(async () => { await apiClient.request('/protected').catch(() => undefined) })
    expect(screen.getByRole('heading', { name: 'Bentornato, esploratore.' })).toBeInTheDocument()
  })

  it('keeps a stored session on temporary backend failure and allows retry', async () => {
    const fetcher = mockHttp().mockResolvedValueOnce(json({}, 503))
    sessionStore.set({ accessToken: 'retryable', expiresAt: Date.now() + 60_000 }, 'login')
    renderApp('/chat')
    expect(await screen.findByRole('heading', { name: 'Riprendiamo tra un momento.' })).toBeInTheDocument()
    expect(sessionStore.get()?.accessToken).toBe('retryable')
    await userEvent.click(screen.getByRole('button', { name: 'Riprova' }))
    expect(await screen.findByRole('heading', { name: /Ciao, Giulia/ })).toBeInTheDocument()
    expect(fetcher.mock.calls.filter(([url]) => url.includes('/auth/'))).toHaveLength(2)
  })

  it.each([401, 503, 0])('shows a comprehensible login error for %s, without exposing internals', async status => {
    const fetcher = mockHttp()
    if (status === 0) fetcher.mockRejectedValueOnce(new TypeError('PRIVATE_BACKEND_DETAILS'))
    else fetcher.mockResolvedValueOnce(json({ detail: 'PRIVATE_BACKEND_DETAILS' }, status))
    renderApp()
    const user = await fillLogin()
    await user.click(screen.getByRole('button', { name: 'Accedi' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(status === 401 ? 'Email o password non corrette' : status === 0 ? 'Connessione non riuscita' : 'non è disponibile')
    expect(screen.queryByText(/PRIVATE_BACKEND_DETAILS/)).not.toBeInTheDocument()
    expect(sessionStore.get()).toBeNull()
    expect(screen.getByLabelText('Password')).toHaveValue('')
  })

  it('validates missing credentials and supports show/hide password', async () => {
    const fetcher = mockHttp()
    renderApp()
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: 'Accedi' }))
    expect(screen.getByText('Inserisci la tua email.')).toBeInTheDocument()
    expect(fetcher).not.toHaveBeenCalled()
    await user.type(screen.getByLabelText('Password'), 'secret')
    await user.click(screen.getByRole('button', { name: 'Mostra password' }))
    expect(screen.getByLabelText('Password')).toHaveAttribute('type', 'text')
    await user.click(screen.getByRole('button', { name: 'Nascondi password' }))
    expect(screen.getByLabelText('Password')).toHaveAttribute('type', 'password')
  })

  it('prevents duplicate submissions while waiting for login', async () => {
    let resolve!: (response: Response) => void
    const fetcher = mockHttp().mockImplementationOnce(() => new Promise<Response>(done => { resolve = done }))
    renderApp()
    const user = await fillLogin()
    const button = screen.getByRole('button', { name: 'Accedi' })
    const form = button.closest('form')!
    fireEvent.submit(form)
    fireEvent.submit(form)
    expect(button).toBeDisabled()
    expect(fetcher).toHaveBeenCalledTimes(1)
    await act(async () => { resolve(json(token)) })
    expect(await screen.findByRole('heading', { name: /Ciao, Giulia/ })).toBeInTheDocument()
    expect(user).toBeDefined()
  })

  it('registers using the backend contract and then asks for a separate login', async () => {
    const fetcher = mockHttp()
    renderApp('/register')
    const user = userEvent.setup()
    await user.type(screen.getByLabelText('Nome'), '  Giulia  Rossi  ')
    await user.type(screen.getByLabelText('Email'), 'GIULIA@example.com')
    await user.type(screen.getByLabelText('Password'), 'new-password-123')
    await user.click(screen.getByRole('button', { name: 'Crea il tuo account' }))
    expect(await screen.findByRole('heading', { name: 'Bentornato, esploratore.' })).toBeInTheDocument()
    expect(screen.getByRole('status')).toHaveTextContent('Account creato')
    expect(screen.getByLabelText('Email')).toHaveValue('giulia@example.com')
    expect(JSON.parse(fetcher.mock.calls[0]?.[1]?.body as string)).toEqual({
      name: 'Giulia Rossi', email: 'giulia@example.com', password: 'new-password-123',
    })
    expect(fetcher).toHaveBeenCalledTimes(1)
    expect(sessionStore.get()).toBeNull()
    expect(sessionStorage.getItem(SESSION_KEY)).toBeNull()
  })

  it('enforces the real registration password minimum before HTTP', async () => {
    const fetcher = mockHttp()
    renderApp('/register')
    const user = userEvent.setup()
    await user.type(screen.getByLabelText('Nome'), 'Giulia')
    await user.type(screen.getByLabelText('Email'), 'giulia@example.com')
    await user.type(screen.getByLabelText('Password'), 'too-short')
    await user.click(screen.getByRole('button', { name: 'Crea il tuo account' }))
    expect(screen.getByText('La password deve contenere almeno 12 caratteri.')).toBeInTheDocument()
    expect(fetcher).not.toHaveBeenCalled()
  })

  it.each([409, 422])('shows registration error %s and remains on the form', async status => {
    mockHttp().mockResolvedValueOnce(json(status === 422 ? { detail: [{ loc: ['body', 'email'], msg: 'PRIVATE' }] } : {}, status))
    renderApp('/register')
    const user = userEvent.setup()
    await user.type(screen.getByLabelText('Nome'), 'Giulia')
    await user.type(screen.getByLabelText('Email'), 'giulia@example.com')
    await user.type(screen.getByLabelText('Password'), 'new-password-123')
    await user.click(screen.getByRole('button', { name: 'Crea il tuo account' }))
    expect(await screen.findByRole('alert')).toHaveTextContent(status === 409 ? 'già registrata' : 'Controlla i dati')
    if (status === 422) expect(screen.getByLabelText('Email')).toHaveAttribute('aria-invalid', 'true')
    expect(sessionStore.get()).toBeNull()
  })

  it('does not create a session when logout occurs during an in-flight recovery', async () => {
    let resolve!: (response: Response) => void
    mockHttp().mockImplementationOnce(() => new Promise<Response>(done => { resolve = done }))
    sessionStore.set({ accessToken: 'pending', expiresAt: Date.now() + 60_000 }, 'login')
    renderApp('/chat')
    act(() => sessionStore.set(null, 'logout'))
    await act(async () => { resolve(json(profile)) })
    await waitFor(() => expect(screen.getByRole('heading', { name: 'Bentornato, esploratore.' })).toBeInTheDocument())
    expect(sessionStore.get()).toBeNull()
  })
})
