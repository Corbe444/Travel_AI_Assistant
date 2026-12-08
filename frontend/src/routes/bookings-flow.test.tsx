import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { describe, expect, it, vi } from 'vitest'
import { AuthProvider } from '../context/AuthProvider'
import { AppRoutes } from './AppRoutes'
import { sessionStore } from '../utils/session'
import { booked, pending, modifying, reply } from '../test/travel-fixtures'
import type { BookingDetail, BookingSummary, ConversationDetail } from '../types/travel'

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status })
function deferred<T>() { let resolve!: (value: T) => void; const promise = new Promise<T>(done => { resolve = done }); return { promise, resolve } }
function summary(id = 88, destination = 'Roma', price = '440.00'): BookingSummary {
  return { booking_id: id, status: 'confirmed', created_at: '2026-12-07T12:00:00Z', simulated: true,
    itinerary: { itinerary_id: 1005, conversation_id: 1, status: 'booked', destination: { city_id: 1, name: destination, country: 'IT', timezone: 'Europe/Rome' },
      start_date: '2027-03-10', end_date: '2027-03-12', travelers: 2, total_price: price } }
}
function detail(id = 88, destination = 'Roma'): BookingDetail {
  const booking = booked().booking!
  return { ...booking, booking_id: id, itinerary: { ...booking.itinerary, destination: { ...booking.itinerary.destination, name: destination } } }
}
function renderApp(path: string) {
  return render(<MemoryRouter initialEntries={[path]}><AuthProvider><AppRoutes /></AuthProvider></MemoryRouter>)
}
function setup(path = '/bookings', items = [summary()], initial: ConversationDetail = booked()) {
  const state = { items, conversation: initial, profile: { id: 7, name: 'Giulia Rossi', email: 'g@example.com', created_at: '2026-12-07T10:00:00Z' },
    modify: vi.fn<(init: RequestInit) => Promise<Response>>(async (): Promise<Response> => { state.conversation = modifying(); return json(state.conversation) }),
    cancel: vi.fn<(init: RequestInit) => Promise<Response>>(async (): Promise<Response> => { state.conversation = booked(); return json(state.conversation) }),
    list: vi.fn<(offset: number, init: RequestInit) => Promise<Response>>(async (offset): Promise<Response> => json({ items: state.items, total: state.items.length, limit: 20, offset })),
    detail: vi.fn<(id: number, init: RequestInit) => Promise<Response>>(async id => json(detail(id))),
    send: vi.fn(async () => { state.conversation = booked(); state.items = [summary()]; return json({ ...state.conversation,
      message: 'Prenotazione completata.', questions: [], reused_result: false, presentation_fallback: false, error: null, booking_problem: null }) }) }
  const fetcher = vi.fn(async (url: string, init: RequestInit = {}) => {
    if (url.endsWith('/auth/me')) return json(state.profile)
    if (url.endsWith('/auth/login')) return json({ access_token: 'new-test-token', expires_in: 3600, token_type: 'bearer' })
    if (url.includes('/conversations?')) return json({ items: [state.conversation], total: 1, limit: 20, offset: 0 })
    if (url.includes('/conversations/1/messages?')) return json({ items: [], limit: 50, next_before_id: null })
    if (url.endsWith('/conversations/1/messages')) return state.send()
    if (url.endsWith('/conversations/1')) return json(state.conversation)
    if (url.endsWith('/bookings/88/modification/cancel')) return state.cancel(init)
    if (url.endsWith('/bookings/88/modification')) return state.modify(init)
    if (url.includes('/bookings?')) return state.list(Number(new URL(url, 'http://localhost').searchParams.get('offset')), init)
    if (/\/bookings\/\d+$/.test(url)) return state.detail(Number(url.split('/').at(-1)), init)
    throw new Error('Unexpected mocked route')
  })
  vi.stubGlobal('fetch', fetcher)
  sessionStore.set({ accessToken: 'bookings-test-token', expiresAt: Date.now() + 3_600_000 }, 'login')
  return { state, fetcher, ...renderApp(path) }
}

describe('booking dashboard and details', () => {
  it.each(['/bookings', '/bookings/88'])('starts modification from %s and navigates to the original conversation', async path => {
    const { state } = setup(path)
    const button = await screen.findByRole('button', { name: 'Modifica prenotazione #88' }, { timeout: 5000 })
    fireEvent.click(button); fireEvent.click(button)
    expect(await screen.findByRole('heading', { name: 'Il viaggio originale resta valido' })).toBeVisible()
    await waitFor(() => expect(screen.getByRole('textbox')).toBeEnabled())
    expect(state.modify).toHaveBeenCalledTimes(1)
    expect(JSON.parse(state.modify.mock.calls[0]![0].body as string)).toEqual({ expected_itinerary_id: 1005 })
    expect(screen.getByRole('button', { name: 'Annulla modifica' })).toBeEnabled()
    expect(screen.getByText('Confronta il viaggio originale: Roma')).toBeVisible()
    expect(screen.getByLabelText('Allega un’immagine')).toBeEnabled()
  })
  it('resumes selected modification after refresh, compares server totals and confirms the exact challenge', async () => {
    const initial = modifying(true)
    const { state, fetcher } = setup('/chat/1', [summary()], initial)
    await waitFor(() => expect(screen.getByRole('button', { name: 'Conferma modifica' })).toBeEnabled())
    expect(screen.getByText('Prezzo originale').nextSibling).toHaveTextContent('440,00')
    expect(screen.getByText('Nuovo prezzo').nextSibling).toHaveTextContent('500,00')
    expect(screen.getByText('Differenza').nextSibling).toHaveTextContent('60,00')
    expect(screen.getByLabelText('Allega un’immagine')).toBeDisabled()
    state.send.mockImplementation(async () => {
      const current = booked()
      current.booking = { ...current.booking!, itinerary: { ...current.booking!.itinerary, itinerary_id: 2006,
        destination: { ...current.booking!.itinerary.destination, name: 'Firenze' }, total_price: '500.00' } }
      state.conversation = current
      state.items = [{ ...summary(88, 'Firenze', '500.00'), itinerary: { ...summary(88, 'Firenze', '500.00').itinerary, itinerary_id: 2006 } }]
      return json(reply(current))
    })
    await userEvent.click(screen.getByRole('button', { name: 'Conferma modifica' }))
    await screen.findByRole('heading', { name: 'Prenotazione simulata confermata' })
    expect(screen.queryByRole('button', { name: 'Annulla modifica' })).not.toBeInTheDocument()
    expect(state.send).toHaveBeenCalledTimes(1)
    const sent = fetcher.mock.calls.find(([url]) => url.endsWith('/messages'))!
    expect(JSON.parse(sent[1]!.body as string)).toEqual({ message: initial.pending_booking!.confirmation_message })
    await userEvent.click(screen.getByRole('link', { name: 'Le mie prenotazioni' }))
    expect(await screen.findByRole('article', { name: 'Prenotazione #88: Firenze' })).toHaveTextContent('500,00')
  })
  it('cancels modification, restores the booked view and disables the composer', async () => {
    const { state } = setup('/chat/1', [summary()], modifying(true))
    const button = await screen.findByRole('button', { name: 'Annulla modifica' })
    await waitFor(() => expect(button).toBeEnabled())
    fireEvent.click(button); fireEvent.click(button)
    await screen.findByRole('heading', { name: 'Prenotazione simulata confermata' })
    expect(state.cancel).toHaveBeenCalledTimes(1)
    expect(JSON.parse(state.cancel.mock.calls[0]![0].body as string)).toEqual({ modification_id: 'aabbcc112233' })
    expect(screen.getByRole('textbox')).toBeDisabled()
    expect(state.send).not.toHaveBeenCalled()
  })
  it('recovers cancellation conflicts and never exposes backend diagnostics', async () => {
    const { state } = setup('/chat/1', [summary()], modifying())
    await waitFor(() => expect(screen.getByRole('button', { name: 'Annulla modifica' })).toBeEnabled())
    state.cancel.mockImplementation(async () => { state.conversation = booked(); return json({ detail: 'PRIVATE_SQL' }, 409) })
    await userEvent.click(screen.getByRole('button', { name: 'Annulla modifica' }))
    await screen.findByRole('heading', { name: 'Prenotazione simulata confermata' })
    expect(screen.queryByText('PRIVATE_SQL')).not.toBeInTheDocument()
    expect(state.cancel).toHaveBeenCalledTimes(1)
  })
  it.each([409, 503])('handles modification start HTTP %s without losing the booking', async status => {
    const { state } = setup()
    state.modify.mockResolvedValueOnce(json({ detail: 'PRIVATE_CREDENTIALS' }, status))
    await userEvent.click(await screen.findByRole('button', { name: 'Modifica prenotazione #88' }))
    expect(await screen.findByRole('alert')).not.toHaveTextContent('PRIVATE_CREDENTIALS')
    expect(screen.getByRole('article', { name: 'Prenotazione #88: Roma' })).toBeVisible()
  })
  it('aborts modification start on logout and ignores its late response', async () => {
    const { state } = setup()
    const late = deferred<Response>()
    state.modify.mockReturnValue(late.promise)
    await userEvent.click(await screen.findByRole('button', { name: 'Modifica prenotazione #88' }))
    const signal = state.modify.mock.calls[0]![0].signal!
    await userEvent.click(screen.getByRole('button', { name: 'Logout' }))
    await screen.findByRole('heading', { name: 'Bentornato, esploratore.' })
    expect(signal.aborted).toBe(true)
    await act(async () => late.resolve(json(modifying())))
    expect(screen.queryByRole('heading', { name: 'Il viaggio originale resta valido' })).not.toBeInTheDocument()
  })
  it.each(['logout', 'dashboard'])('aborts cancellation on %s and ignores its late response', async action => {
    const { state } = setup('/chat/1', [summary()], modifying(true))
    await waitFor(() => expect(screen.getByRole('button', { name: 'Annulla modifica' })).toBeEnabled())
    const late = deferred<Response>()
    state.cancel.mockReturnValue(late.promise)
    await userEvent.click(screen.getByRole('button', { name: 'Annulla modifica' }))
    const signal = state.cancel.mock.calls[0]![0].signal!
    if (action === 'logout') {
      await userEvent.click(screen.getByRole('button', { name: 'Logout' }))
      await screen.findByRole('heading', { name: 'Bentornato, esploratore.' })
    } else {
      await userEvent.click(screen.getByRole('link', { name: 'Le mie prenotazioni' }))
      await screen.findByRole('article', { name: 'Prenotazione #88: Roma' })
    }
    expect(signal.aborted).toBe(true)
    await act(async () => late.resolve(json(booked())))
    expect(screen.queryByRole('heading', { name: 'Prenotazione simulata confermata' })).not.toBeInTheDocument()
    expect(state.cancel).toHaveBeenCalledTimes(1)
  })
  it('shows loading then real summary fields, confirmed prices and the API order', async () => {
    const { state, fetcher } = setup()
    const response = deferred<Response>()
    state.list.mockReturnValueOnce(response.promise)
    expect(await screen.findByText('Recupero prenotazioni…')).toBeVisible()
    expect(screen.getByRole('button', { name: 'Aggiorna prenotazioni' })).toBeDisabled()
    await act(async () => response.resolve(json({ items: [summary(77, 'Firenze', '1234.56'), summary()], total: 25, limit: 20, offset: 0 })))
    const cards = screen.getAllByRole('article')
    expect(cards[0]).toHaveAccessibleName('Prenotazione #77: Firenze')
    expect(cards[1]).toHaveAccessibleName('Prenotazione #88: Roma')
    expect(cards[0]).toHaveTextContent('1234,56')
    expect(cards[0]).toHaveTextContent('Confermata')
    expect(cards[0]).toHaveTextContent('Prenotazione simulata')
    expect(cards[0]).toHaveTextContent('10 mar 2027 – 12 mar 2027')
    expect(cards[0]).toHaveTextContent('7 dic 2026 · 12:00 (UTC+00:00)')
    expect(cards[0]).toHaveTextContent('2 viaggiatori')
    expect(screen.getByText(/25 prenotazioni nel tuo account/)).toHaveTextContent('Visualizzate 1–2')
    expect(state.list).toHaveBeenCalledTimes(1)
    const call = fetcher.mock.calls.find(([url]) => url.includes('/bookings?'))!
    expect(call[0]).toBe('/api/v1/bookings?limit=20&offset=0')
    expect(new Headers(call[1]!.headers).get('Authorization')).toBe('Bearer bookings-test-token')
    expect(call[1]!.signal).toBeInstanceOf(AbortSignal)
  })
  it('shows an empty state linked to chat', async () => {
    const { state } = setup('/bookings', [])
    expect(await screen.findByRole('heading', { name: 'Il prossimo viaggio comincia da qui.' })).toBeVisible()
    await userEvent.click(screen.getByRole('link', { name: 'Inizia una conversazione' }))
    expect(await screen.findByRole('heading', { name: /Ciao, Giulia/ })).toBeVisible()
    expect(state.detail).not.toHaveBeenCalled()
  })
  it('paginates using limit and offset, and returns to the original page from detail', async () => {
    const { state } = setup()
    state.list.mockImplementation(async offset => json({ items: [summary(offset ? 77 : 88)], total: 21, limit: 20, offset }))
    await screen.findByRole('article', { name: 'Prenotazione #88: Roma' })
    expect(screen.getByRole('button', { name: 'Precedenti' })).toBeDisabled()
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: 'Successive' }))
    expect(await screen.findByRole('article', { name: 'Prenotazione #77: Roma' })).toBeVisible()
    expect(screen.getByText('Pagina 2 di 2')).toBeVisible()
    expect(screen.getByRole('button', { name: 'Successive' })).toBeDisabled()
    expect(state.list.mock.calls.map(([offset]) => offset)).toEqual([0, 20])
    await user.click(screen.getByRole('link', { name: 'Visualizza prenotazione #77' }))
    expect(await screen.findByRole('heading', { name: 'Volo di andata' })).toBeVisible()
    await user.click(screen.getByRole('link', { name: 'Torna alle prenotazioni' }))
    expect(await screen.findByRole('article', { name: 'Prenotazione #77: Roma' })).toBeVisible()
    expect(state.list.mock.calls.map(([offset]) => offset)).toEqual([0, 20, 20])
    await user.click(screen.getByRole('button', { name: 'Precedenti' }))
    expect(await screen.findByRole('article', { name: 'Prenotazione #88: Roma' })).toBeVisible()
  })
  it('refreshes with a single GET, removes stale cards while loading and shows the latest list', async () => {
    const { state } = setup()
    await screen.findByRole('article')
    const result = deferred<Response>()
    state.list.mockReturnValueOnce(result.promise)
    const button = screen.getByRole('button', { name: 'Aggiorna prenotazioni' })
    fireEvent.click(button); fireEvent.click(button)
    expect(state.list).toHaveBeenCalledTimes(2)
    expect(screen.queryByRole('article')).not.toBeInTheDocument()
    await act(async () => result.resolve(json({ items: [summary(99, 'Torino')], total: 1, limit: 20, offset: 0 })))
    expect(screen.getByRole('article', { name: 'Prenotazione #99: Torino' })).toBeVisible()
  })
  it.each([404, 422, 503])('handles list HTTP %s safely and retries successfully', async status => {
    const { state } = setup()
    state.list.mockResolvedValueOnce(json({ detail: 'PRIVATE_SQL_CREDENTIALS' }, status))
    expect(await screen.findByRole('alert')).not.toHaveTextContent('PRIVATE_SQL_CREDENTIALS')
    expect(screen.queryByRole('article')).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Riprova prenotazioni' }))
    expect(await screen.findByRole('article')).toBeVisible()
    expect(state.list).toHaveBeenCalledTimes(2)
  })
  it('recovers list network errors without exposing raw exceptions', async () => {
    const { state } = setup()
    state.list.mockRejectedValueOnce(new TypeError('PRIVATE_URL'))
    expect(await screen.findByRole('alert')).toHaveTextContent('Connessione non riuscita')
    expect(screen.getByRole('alert')).not.toHaveTextContent('PRIVATE_URL')
  })
  it('renders the dedicated detail and shared TripDetails, then opens the associated booked conversation', async () => {
    const { state } = setup('/bookings/88')
    expect(await screen.findByRole('heading', { name: 'Volo di andata' })).toBeVisible()
    expect(screen.getByRole('heading', { name: 'Volo di ritorno' })).toBeVisible()
    expect(screen.getByRole('heading', { name: 'Programma giornaliero' })).toBeVisible()
    expect(screen.getByText('Un soggiorno nel centro storico.')).toBeVisible()
    expect(screen.getByText('Arte e storia.')).toBeVisible()
    expect(screen.getByRole('heading', { name: 'Riepilogo costi' })).toBeVisible()
    expect(screen.getByText('Totale ufficiale').nextElementSibling).toHaveTextContent('440,00')
    expect(screen.getByText('Prezzo complessivo confermato').nextElementSibling).toHaveTextContent('440,00')
    expect(screen.getByText(/Prezzi storici conservati; descrizioni e orari dal catalogo corrente/)).toBeVisible()
    expect(state.detail.mock.calls[0]![0]).toBe(88)
    expect(state.list).not.toHaveBeenCalled()
    expect(document.title).toBe('Dettaglio prenotazione · Travel AI Assistant')
    await userEvent.click(screen.getByRole('link', { name: 'Apri conversazione associata' }))
    expect(await screen.findByRole('heading', { name: 'Prenotazione simulata confermata' })).toBeVisible()
    expect(screen.getByRole('textbox')).toBeDisabled()
  })
  it('retrieves detail again after refresh without relying on chat memory', async () => {
    const { state, unmount } = setup('/bookings/88')
    await screen.findByRole('heading', { name: 'Volo di andata' })
    unmount()
    renderApp('/bookings/88')
    expect(await screen.findByRole('heading', { name: 'Volo di andata' })).toBeVisible()
    expect(state.detail).toHaveBeenCalledTimes(2)
    expect(state.list).not.toHaveBeenCalled()
  })
  it('recovers the requested dashboard offset after refresh', async () => {
    const { state } = setup('/bookings?offset=20')
    state.list.mockResolvedValueOnce(json({ items: [summary()], total: 21, limit: 20, offset: 20 }))
    expect(await screen.findByRole('article')).toBeVisible()
    expect(state.list.mock.calls[0]![0]).toBe(20)
    expect(screen.getByText('Pagina 2 di 2')).toBeVisible()
  })
  it('returns to the first page when a bookmarked offset is beyond the latest total', async () => {
    const { state } = setup('/bookings?offset=40')
    state.list.mockResolvedValueOnce(json({ items: [], total: 1, limit: 20, offset: 40 }))
    expect(await screen.findByRole('article')).toBeVisible()
    expect(state.list.mock.calls.map(([offset]) => offset)).toEqual([40, 0])
  })
  it.each(['0', '-1', 'abc', '1.5', '2147483648'])('rejects invalid ID %s before requesting booking data', async id => {
    const { state } = setup(`/bookings/${id}`)
    expect(await screen.findByRole('heading', { name: 'Prenotazione non valida' })).toBeVisible()
    expect(state.detail).not.toHaveBeenCalled()
    expect(screen.getByRole('link', { name: 'Torna alle prenotazioni' })).toHaveAttribute('href', '/bookings')
  })
  it.each([404, 422, 503])('handles missing, foreign or unavailable detail HTTP %s', async status => {
    const { state } = setup('/bookings/88')
    state.detail.mockResolvedValueOnce(json({ detail: 'PRIVATE_OTHER_USER' }, status))
    const alert = await screen.findByRole('alert')
    expect(alert).not.toHaveTextContent('PRIVATE_OTHER_USER')
    if (status === 404) expect(alert).toHaveTextContent('Prenotazione non trovata o non accessibile')
    expect(screen.queryByRole('heading', { name: 'Volo di andata' })).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('button', { name: 'Riprova dettaglio' }))
    expect(await screen.findByRole('heading', { name: 'Volo di andata' })).toBeVisible()
  })
  it.each(['/bookings', '/bookings/88'])('protects %s before making authenticated requests', async path => {
    const fetcher = vi.fn()
    vi.stubGlobal('fetch', fetcher)
    renderApp(path)
    expect(screen.getByRole('heading', { name: 'Bentornato, esploratore.' })).toBeVisible()
    expect(fetcher).not.toHaveBeenCalled()
  })
  it('returns to the protected booking detail after login', async () => {
    const { state, unmount } = setup('/bookings/88')
    unmount(); sessionStore.set(null, 'logout'); renderApp('/bookings/88')
    const user = userEvent.setup()
    await user.type(screen.getByLabelText('Email'), 'g@example.com')
    await user.type(screen.getByLabelText('Password'), 'test-password')
    await user.click(screen.getByRole('button', { name: 'Accedi' }))
    expect(await screen.findByRole('heading', { name: 'Volo di andata' })).toBeVisible()
    expect(state.detail).toHaveBeenCalledTimes(1)
  })
  it.each(['/bookings', '/bookings/88'])('expires the session on 401 for %s', async path => {
    const { state } = setup(path)
    state.list.mockResolvedValueOnce(json({}, 401))
    state.detail.mockResolvedValueOnce(json({}, 401))
    expect(await screen.findByRole('heading', { name: 'Bentornato, esploratore.' })).toBeVisible()
    expect(sessionStore.get()).toBeNull()
    expect(screen.queryByRole('heading', { name: 'Volo di andata' })).not.toBeInTheDocument()
  })
  it('aborts and ignores a late dashboard response after navigating to chat', async () => {
    const { state } = setup()
    await screen.findByRole('article')
    const late = deferred<Response>()
    state.list.mockReturnValueOnce(late.promise)
    await userEvent.click(screen.getByRole('button', { name: 'Aggiorna prenotazioni' }))
    await waitFor(() => expect(state.list).toHaveBeenCalledTimes(2))
    const signal = state.list.mock.calls[1]![1].signal!
    await userEvent.click(screen.getByRole('link', { name: 'Chat' }))
    await screen.findByRole('heading', { name: /Ciao, Giulia/ })
    expect(signal.aborted).toBe(true)
    await act(async () => late.resolve(json({ items: [summary(99, 'RISPOSTA_TARDIVA')], total: 1, limit: 20, offset: 0 })))
    expect(screen.queryByText('RISPOSTA_TARDIVA')).not.toBeInTheDocument()
  })
  it('ignores a late detail response after leaving its route', async () => {
    const { state } = setup('/bookings/88')
    const late = deferred<Response>()
    state.detail.mockReturnValueOnce(late.promise)
    await screen.findByText('Recupero dettaglio prenotazione…')
    const signal = state.detail.mock.calls[0]![1].signal!
    await userEvent.click(screen.getByRole('link', { name: 'Torna alle prenotazioni' }))
    await screen.findByRole('article')
    expect(signal.aborted).toBe(true)
    await act(async () => late.resolve(json(detail(88, 'DETTAGLIO_TARDIVO'))))
    expect(screen.queryByText('DETTAGLIO_TARDIVO')).not.toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Le mie prenotazioni.' })).toBeVisible()
  })
  it('does not expose late booking data from a previous session after logging into another account', async () => {
    const { state } = setup()
    const old = deferred<Response>()
    state.list.mockReturnValueOnce(old.promise)
    await screen.findByText('Recupero prenotazioni…')
    const signal = state.list.mock.calls[0]![1].signal!
    await userEvent.click(screen.getByRole('button', { name: 'Logout' }))
    expect(signal.aborted).toBe(true)
    state.profile = { ...state.profile, id: 8, name: 'Nuovo Utente', email: 'new@example.com' }
    state.items = [summary(99, 'Torino')]
    const user = userEvent.setup()
    await user.type(screen.getByLabelText('Email'), 'new@example.com')
    await user.type(screen.getByLabelText('Password'), 'test-password')
    await user.click(screen.getByRole('button', { name: 'Accedi' }))
    await screen.findByRole('article', { name: 'Prenotazione #99: Torino' })
    await act(async () => old.resolve(json({ items: [summary(88, 'PRIVATO_SESSIONE_PRECEDENTE')], total: 1, limit: 20, offset: 0 })))
    expect(screen.queryByText('PRIVATO_SESSIONE_PRECEDENTE')).not.toBeInTheDocument()
    expect(screen.getByRole('article', { name: 'Prenotazione #99: Torino' })).toBeVisible()
  })
  it('links a just-confirmed chat booking to detail and a freshly requested dashboard', async () => {
    const { state, fetcher } = setup('/chat/1', [])
    state.conversation = pending()
    const user = userEvent.setup()
    await waitFor(() => expect(screen.getByRole('button', { name: 'Conferma prenotazione' })).toBeEnabled())
    await user.click(screen.getByRole('button', { name: 'Conferma prenotazione' }))
    await user.click(await screen.findByRole('link', { name: 'Visualizza prenotazione #88' }))
    expect(await screen.findByRole('heading', { name: 'Volo di andata' })).toBeVisible()
    await user.click(screen.getByRole('link', { name: 'Torna alle prenotazioni' }))
    expect(await screen.findByRole('article', { name: 'Prenotazione #88: Roma' })).toBeVisible()
    expect(state.detail.mock.calls[0]![0]).toBe(88)
    expect(state.list).toHaveBeenCalledTimes(1)
    const confirmation = fetcher.mock.calls.find(([url]) => url.endsWith('/messages'))!
    expect(JSON.parse(confirmation[1]!.body as string)).toEqual({ message: pending().pending_booking!.confirmation_message })
  })
  it('closes the sidebar with Escape and keeps keyboard focus on its trigger', async () => {
    setup()
    await screen.findByRole('article')
    const user = userEvent.setup()
    const toggle = screen.getByRole('button', { name: 'Apri menu' })
    await user.click(toggle)
    expect(toggle).toHaveAttribute('aria-expanded', 'true')
    await user.keyboard('{Escape}')
    expect(toggle).toHaveAttribute('aria-expanded', 'false')
    expect(toggle).toHaveFocus()
    expect(within(screen.getByRole('main')).getByRole('heading', { name: 'Le mie prenotazioni.' })).toBeVisible()
  })
})
