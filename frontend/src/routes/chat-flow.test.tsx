import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { MemoryRouter } from 'react-router'
import { describe, expect, it, vi } from 'vitest'
import { AuthProvider } from '../context/AuthProvider'
import { AppRoutes } from './AppRoutes'
import { sessionStore } from '../utils/session'
import { CHAT_TIMEOUT_MS } from '../api/conversations'
import { booked, conversation, pending, persisted, proposal, proposed, reply, modifying } from '../test/travel-fixtures'
import type { ChatResponse, ConversationDetail, PersistedMessage } from '../types/travel'

const json = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status })
function deferred<T>() { let resolve!: (value: T) => void; const promise = new Promise<T>(done => { resolve = done }); return { promise, resolve } }
function setup(initial: ConversationDetail = conversation(), path = '/chat/1') {
  const histories = new Map<number, PersistedMessage[]>()
  let nextMessageId = 1
  const state = { current: initial, send: vi.fn<(text: string, init: RequestInit) => Promise<Response>>(async (): Promise<Response> => json(reply(state.current))),
    profile: { id: 7, name: 'Giulia Rossi', email: 'g@example.com', created_at: '2026-12-07T10:00:00Z' },
    get: vi.fn<(id: number) => Promise<Response>>(async (id): Promise<Response> => json(id === 1 ? state.current : conversation(id))),
    list: vi.fn<(offset: number) => Promise<Response>>(async (offset): Promise<Response> => json({ items: [state.current, conversation(2)], total: 2, limit: 20, offset })),
    history: vi.fn(async (id: number, beforeId: number | null, init: RequestInit): Promise<Response> => {
      void init
      const all = (histories.get(id) ?? []).filter(message => beforeId === null || message.id < beforeId)
      return json({ items: all.slice(-50), limit: 50, next_before_id: all.length > 50 ? all.at(-50)!.id : null })
    }), histories,
    image: vi.fn<(init: RequestInit) => Promise<Response>>(async (): Promise<Response> => json({ conversation_id: state.current.id,
      conversation_updated_at: state.current.updated_at, description: 'Un giardino.', activity_categories: ['nature'],
      qualitative_preferences: ['giardini tranquilli'], uncertainties: [], travel_relevant: true })),
    detail: vi.fn(async () => json(persisted)) }
  const fetcher = vi.fn(async (url: string, init: RequestInit = {}) => {
    if (url.endsWith('/auth/me')) return json(state.profile)
    if (url.endsWith('/auth/login')) return json({ access_token: 'different-user-token', expires_in: 3600, token_type: 'bearer' })
    if (url.endsWith('/images/analyze')) return state.image(init)
    if (url.includes('/conversations?')) return state.list(Number(new URL(url, 'http://localhost').searchParams.get('offset')))
    if (url.endsWith('/conversations') && init.method === 'POST') return json(state.current, 201)
    if (/\/conversations\/\d+\/messages\?/.test(url)) {
      const parsed = new URL(url, 'http://localhost')
      return state.history(Number(parsed.pathname.split('/').at(-2)), parsed.searchParams.has('before_id') ? Number(parsed.searchParams.get('before_id')) : null, init)
    }
    if (url.endsWith('/messages')) {
      const text = (JSON.parse(init.body as string) as { message: string }).message
      const response = await state.send(text, init)
      if (response.status !== 200) return response
      const body = await response.json() as ChatResponse
      nextMessageId = Math.max(nextMessageId, ...[...histories.values()].flat().map(message => message.id + 1))
      const items = body.messages.length ? body.messages : (['user', 'assistant'] as const).map(role => ({
        id: nextMessageId++, conversation_id: body.id, role, content: role === 'user' ? text : body.message, created_at: '2026-12-07T10:00:00Z',
      }))
      histories.set(body.id, [...(histories.get(body.id) ?? []), ...items])
      return json({ ...body, messages: items })
    }
    if (/\/conversations\/\d+$/.test(url)) return state.get(Number(url.split('/').at(-1)))
    if (/\/itineraries\/\d+$/.test(url)) return state.detail()
    throw new Error('Unexpected mocked route')
  })
  vi.stubGlobal('fetch', fetcher)
  sessionStore.set({ accessToken: 'mock-chat-token', expiresAt: Date.now() + 3_600_000 }, 'login')
  const rendered = render(<MemoryRouter initialEntries={[path]}><AuthProvider><AppRoutes /></AuthProvider></MemoryRouter>)
  return { state, fetcher, ...rendered }
}
async function ready() { await waitFor(() => expect(screen.getByRole('textbox')).toBeEnabled()) }
async function send(text: string) {
  const user = userEvent.setup()
  await user.type(screen.getByRole('textbox'), text)
  await user.click(screen.getByRole('button', { name: 'Invia messaggio' }))
  return user
}
function stored(id: number, content = `Messaggio salvato ${id}`, conversationId = 1, role: PersistedMessage['role'] = 'user'): PersistedMessage {
  return { id, conversation_id: conversationId, role, content, created_at: '2026-12-07T10:00:00Z' }
}

describe('conversations and travel chat', () => {
  it('does not duplicate questions already present in the assistant message', async () => {
    const { state } = setup()
    await ready()
    const question = 'Da quale aeroporto ti sarebbe più comodo partire?'
    state.send.mockResolvedValueOnce(json(reply(state.current, {
      message: `Partiamo dai tuoi interessi. ${question}`,
      questions: [question, `  ${question}  `],
    })))
    await send('Ci piacciono i musei')
    await ready()
    expect(within(screen.getByRole('log')).getByText(`Partiamo dai tuoi interessi. ${question}`)).toBeVisible()
    expect(screen.queryByText('Da chiarire')).not.toBeInTheDocument()
  })

  it('shows additional clarification questions only once when absent from the message', async () => {
    const { state } = setup()
    await ready()
    const question = 'Il budget è complessivo o per persona?'
    state.send.mockResolvedValueOnce(json(reply(state.current, {
      message: 'Mi manca un dettaglio sul budget.', questions: [question, question],
    })))
    await send('Abbiamo un budget')
    await ready()
    expect(screen.getAllByText(question)).toHaveLength(1)
    expect(screen.getByText('Da chiarire')).toBeVisible()
  })

  it('cancels the modification through a normal chat message and restores the original booked view', async () => {
    const { state } = setup(modifying(true))
    await ready()
    expect(screen.getByRole('button', { name: 'Annulla modifica' })).toBeEnabled()
    state.send.mockImplementationOnce(async text => {
      expect(text).toBe('Preferisco il viaggio originale.')
      state.current = booked()
      return json(reply(state.current, { message: 'Modifica annullata. Prenotazione originale mantenuta.' }))
    })
    await send('Preferisco il viaggio originale.')
    await screen.findByRole('heading', { name: 'Prenotazione simulata confermata' })
    expect(screen.getByRole('heading', { name: 'Roma' })).toBeVisible()
    expect(screen.getByRole('textbox')).toBeDisabled()
    expect(screen.queryByRole('button', { name: 'Conferma modifica' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Annulla modifica' })).not.toBeInTheDocument()
    expect(within(screen.getByRole('log')).getByText('Preferisco il viaggio originale.')).toBeVisible()
    expect(state.send).toHaveBeenCalledTimes(1)
  })
  it('asks the cancellation scope, preserves the pending proposal and can cancel only its selection', async () => {
    const { state } = setup(modifying(true))
    await ready()
    const question = "Vuoi annullare l'intera modifica oppure solo la selezione dell'itinerario?"
    state.send.mockResolvedValueOnce(json(reply(state.current, { message: 'Precisa cosa vuoi annullare.', questions: [question] })))
    await send('Annulla')
    await ready()
    expect(screen.getByText(question)).toBeVisible()
    expect(screen.getByRole('button', { name: 'Conferma modifica' })).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Annulla modifica' })).toBeEnabled()
    state.send.mockImplementationOnce(async text => {
      expect(text).toBe('Annulla solo la selezione')
      state.current = modifying()
      return json(reply(state.current, { message: 'Selezione annullata. Modifica ancora attiva.' }))
    })
    await send('Annulla solo la selezione')
    await ready()
    expect(screen.queryByRole('button', { name: 'Conferma modifica' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Annulla modifica' })).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Seleziona itinerario 2006' })).toBeEnabled()
    expect(screen.getByRole('heading', { name: 'Il viaggio originale resta valido' })).toBeVisible()
    expect(state.send).toHaveBeenCalledTimes(2)
  })
  it.each(['price_changed', 'resources_unavailable', 'proposal_changed'] as const)('keeps failed modification %s invalid after recovery and remount', async code => {
    const initial = modifying(true)
    const invalidated: ConversationDetail = { ...initial, state: 'collecting_requirements',
      updated_at: '2026-12-08T10:00:00Z', pending_booking: null, planning_result: null, requires_regeneration: true,
      modification: { ...initial.modification!, proposed_total: null, price_difference: null } }
    const { state, unmount } = setup(initial)
    await ready()
    state.send.mockImplementationOnce(async text => {
      expect(text).toBe(initial.pending_booking!.confirmation_message)
      state.current = invalidated
      return json(reply(invalidated, { booking_problem: { code, message: 'Genera nuove proposte.' } }), 409)
    })
    await userEvent.click(screen.getByRole('button', { name: 'Conferma modifica' }))
    await ready()
    expect(screen.queryByRole('button', { name: 'Conferma modifica' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Seleziona itinerario 2006' })).not.toBeInTheDocument()
    expect(screen.getByText(/Le proposte precedenti non sono utilizzabili/)).toBeVisible()
    expect(screen.getByRole('heading', { name: 'Il viaggio originale resta valido' })).toBeVisible()
    expect(state.send).toHaveBeenCalledTimes(1)
    unmount()
    const fresh = setup(invalidated)
    await ready()
    expect(screen.queryByRole('button', { name: 'Conferma modifica' })).not.toBeInTheDocument()
    expect(fresh.state.send).not.toHaveBeenCalled()
  })
  it('blocks a rejected modification batch even on stale recovery, then enables only new proposal IDs and challenge', async () => {
    const initial = modifying(true)
    const { state } = setup(initial)
    await ready()
    state.send.mockResolvedValueOnce(json(reply({ ...initial, state: 'collecting_requirements',
      pending_booking: null, planning_result: null, requires_regeneration: true,
      modification: { ...initial.modification!, proposed_total: null, price_difference: null } },
      { booking_problem: { code: 'price_changed', message: 'Prezzi cambiati.' } }), 409))
    // Deliberately stale GET: the failed code must not become clickable again.
    await userEvent.click(screen.getByRole('button', { name: 'Conferma modifica' }))
    await ready()
    expect(screen.getByRole('button', { name: 'Conferma modifica' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Seleziona itinerario 2006' })).toBeDisabled()
    const generated = modifying()
    generated.planning_result = { ...generated.planning_result!, itineraries: [
      { ...generated.planning_result!.itineraries[0]!, itinerary_id: 3007 } ] }
    state.send.mockImplementationOnce(async () => { state.current = generated; return json(reply(generated)) })
    await send('Genera nuove proposte')
    await ready()
    expect(screen.queryByRole('button', { name: 'Conferma modifica' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Seleziona itinerario 3007' })).toBeEnabled()
    const pending = { ...generated, state: 'booking_in_progress' as const,
      pending_booking: { ...initial.pending_booking!, itinerary_id: 3007,
        proposal: generated.planning_result.itineraries[0]!, confirmation_message: 'Confermo la modifica con nuovo codice 112233aabbcc.' } }
    state.send.mockImplementationOnce(async () => { state.current = pending; return json(reply(pending)) })
    await userEvent.click(screen.getByRole('button', { name: 'Seleziona itinerario 3007' }))
    await waitFor(() => expect(screen.getByRole('button', { name: 'Conferma modifica' })).toBeEnabled())
    expect(state.current.pending_booking!.confirmation_message).not.toBe(initial.pending_booking!.confirmation_message)
    expect(state.send).toHaveBeenCalledTimes(3)
  })
  it('selects a modification alternative through chat, preserves original and confirms the server challenge', async () => {
    const { state } = setup(modifying())
    await ready()
    state.send.mockImplementationOnce(async text => {
      expect(text).toBe("Vorrei prenotare l'itinerario 2006.")
      state.current = modifying(true)
      return json(reply(state.current))
    })
    await userEvent.click(screen.getByRole('button', { name: 'Seleziona itinerario 2006' }))
    await waitFor(() => expect(screen.getByRole('button', { name: 'Conferma modifica' })).toBeEnabled())
    expect(screen.getByRole('heading', { name: 'Il viaggio originale resta valido' })).toBeVisible()
    expect(screen.getByText('Differenza').nextSibling).toHaveTextContent('60,00')
    const phrase = state.current.pending_booking!.confirmation_message
    state.send.mockImplementationOnce(async text => {
      expect(text).toBe(phrase)
      state.current = booked()
      return json(reply(state.current))
    })
    await userEvent.click(screen.getByRole('button', { name: 'Conferma modifica' }))
    await screen.findByRole('heading', { name: 'Prenotazione simulata confermata' })
    expect(state.send).toHaveBeenCalledTimes(2)
    expect(within(screen.getByRole('log')).getAllByRole('article')).toHaveLength(4)
  })
  it('recovers persisted modification and transcript on remount and allows image review', async () => {
    const first = setup(modifying())
    await ready()
    await send('Vorrei aggiungere natura')
    await ready()
    const history = first.state.histories.get(1)!
    first.unmount()
    const second = setup(modifying())
    second.state.histories.set(1, history)
    await ready()
    expect(screen.getByRole('heading', { name: 'Il viaggio originale resta valido' })).toBeVisible()
    expect(screen.getByLabelText('Allega un’immagine')).toBeEnabled()
    expect(within(screen.getByRole('log')).getAllByRole('article')).toHaveLength(2)
    expect(second.state.send).not.toHaveBeenCalled()
    await userEvent.click(screen.getByRole('link', { name: /Conversazione #2/ }))
    await ready()
    expect(screen.queryByRole('button', { name: 'Annulla modifica' })).not.toBeInTheDocument()
    expect(within(screen.getByRole('log')).queryAllByRole('article')).toHaveLength(0)
  })
  it('confirms reviewed image preferences through normal chat and persists exactly one text pair', async () => {
    URL.createObjectURL = vi.fn(() => 'blob:chat-image')
    URL.revokeObjectURL = vi.fn()
    const { state, unmount } = setup()
    await ready()
    await userEvent.upload(screen.getByLabelText('Allega un’immagine'), new File(['pixels'], 'travel.png', { type: 'image/png' }))
    await userEvent.click(screen.getByRole('button', { name: 'Analizza immagine' }))
    await screen.findByRole('button', { name: 'Conferma preferenze' })
    expect(state.send).not.toHaveBeenCalled()
    expect(within(screen.getByRole('log')).queryAllByRole('article')).toHaveLength(0)
    fireEvent.change(screen.getByLabelText('Modifica le preferenze suggerite prima di confermare'), { target: { value: 'laboratori di cucina' } })
    await userEvent.click(screen.getByRole('button', { name: 'Conferma preferenze' }))
    await ready()
    expect(state.send).toHaveBeenCalledTimes(1)
    expect(state.send.mock.calls[0]![0]).toContain('laboratori di cucina')
    expect(state.send.mock.calls[0]![0]).not.toMatch(/base64|travel.png|Un giardino/)
    expect(within(screen.getByRole('log')).getAllByRole('article')).toHaveLength(2)
    expect(state.histories.get(1)).toHaveLength(2)
    expect(URL.revokeObjectURL).toHaveBeenCalled()
    const saved = state.histories.get(1)!
    unmount()
    const fresh = setup()
    fresh.state.histories.set(1, saved)
    await ready()
    expect(within(screen.getByRole('log')).getAllByRole('article')).toHaveLength(2)
    expect(screen.queryByRole('img', { name: 'Anteprima locale dell’immagine allegata' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Conferma preferenze' })).not.toBeInTheDocument()
  })
  it.each(['conversation', 'logout', 'text'] as const)('aborts image analysis on %s and ignores its late result', async action => {
    URL.createObjectURL = vi.fn(() => 'blob:chat-image')
    URL.revokeObjectURL = vi.fn()
    const { state } = setup()
    const late = deferred<Response>()
    state.image.mockReturnValue(late.promise)
    await ready()
    await userEvent.upload(screen.getByLabelText('Allega un’immagine'), new File(['pixels'], 'travel.png', { type: 'image/png' }))
    await userEvent.click(screen.getByRole('button', { name: 'Analizza immagine' }))
    const signal = state.image.mock.calls[0]![0].signal!
    if (action === 'conversation') {
      await userEvent.click(screen.getByRole('link', { name: /Conversazione #2/ }))
      await ready()
    } else if (action === 'logout') {
      await userEvent.click(screen.getByRole('button', { name: 'Logout' }))
      await screen.findByRole('heading', { name: 'Bentornato, esploratore.' })
    } else { await send('Messaggio testuale normale'); await ready() }
    expect(signal.aborted).toBe(true)
    expect(URL.revokeObjectURL).toHaveBeenCalled()
    await act(async () => late.resolve(json({ conversation_id: 1, conversation_updated_at: conversation().updated_at,
      description: 'RISPOSTA_IMMAGINE_TARDIVA', activity_categories: ['nature'], qualitative_preferences: ['passeggiate'], uncertainties: [], travel_relevant: true })))
    expect(screen.queryByText('RISPOSTA_IMMAGINE_TARDIVA')).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Conferma preferenze' })).not.toBeInTheDocument()
    expect(state.send).toHaveBeenCalledTimes(action === 'text' ? 1 : 0)
  })
  it.each([pending(), booked()])('disables image upload during booking state $state', async current => {
    setup(current)
    await screen.findByRole('region', { name: 'Preferenze raccolte' })
    expect(screen.getByLabelText('Allega un’immagine')).toBeDisabled()
  })
  it('recovers current booking state after an image analysis conflict without sending preferences', async () => {
    URL.createObjectURL = vi.fn(() => 'blob:chat-image')
    URL.revokeObjectURL = vi.fn()
    const { state } = setup()
    state.image.mockImplementation(async () => {
      state.current = pending()
      return json({ detail: { code: 'booking_in_progress', message: 'PRIVATE_DIAGNOSTIC' } }, 409)
    })
    await ready()
    await userEvent.upload(screen.getByLabelText('Allega un’immagine'), new File(['pixels'], 'travel.png', { type: 'image/png' }))
    await userEvent.click(screen.getByRole('button', { name: 'Analizza immagine' }))
    await screen.findByRole('button', { name: 'Conferma prenotazione' })
    await ready()
    expect(screen.getByLabelText('Allega un’immagine')).toBeDisabled()
    expect(state.send).not.toHaveBeenCalled()
    expect(screen.queryByText('PRIVATE_DIAGNOSTIC')).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Conferma preferenze' })).not.toBeInTheDocument()
  })
  it('loads persistent history in chronological order, distinguishes roles and escapes text', async () => {
    const { state } = setup()
    state.history.mockResolvedValue(json({ items: [stored(3, 'Dopo'), stored(2, '<script>privato()</script>', 1, 'assistant'), stored(1, 'Prima')], limit: 50, next_before_id: null }))
    await ready()
    const articles = within(screen.getByRole('log')).getAllByRole('article')
    expect(articles.map(article => article.getAttribute('data-message-id'))).toEqual(['1', '2', '3'])
    expect(articles[0]).toHaveClass('user')
    expect(articles[1]).toHaveClass('assistant')
    expect(articles[1]).toHaveTextContent('<script>privato()</script>')
    expect(screen.getByRole('log').querySelector('script')).toBeNull()
    expect(screen.queryByText(/Nessun messaggio salvato/)).not.toBeInTheDocument()
    expect(state.send).not.toHaveBeenCalled()
  })
  it('restores a committed transcript after a full chat remount', async () => {
    const first = setup()
    await ready(); await send('Voglio andare in Italia'); await ready()
    const committed = first.state.histories.get(1)!
    expect(committed).toHaveLength(2)
    first.unmount()
    const second = setup()
    second.state.histories.set(1, committed)
    await ready()
    expect(screen.getByText('Voglio andare in Italia')).toBeVisible()
    expect(within(screen.getByRole('log')).getAllByRole('article')).toHaveLength(2)
    expect(second.state.send).not.toHaveBeenCalled()
  })
  it('loads older messages without duplicates and anchors the previous first message', async () => {
    const scroll = vi.fn()
    const previous = Element.prototype.scrollIntoView
    Element.prototype.scrollIntoView = scroll
    try {
      const { state } = setup()
      state.histories.set(1, Array.from({ length: 54 }, (_, index) => stored(index + 1)))
      await ready()
      expect(within(screen.getByRole('log')).getAllByRole('article')).toHaveLength(50)
      expect(screen.queryByText('Messaggio salvato 1')).not.toBeInTheDocument()
      scroll.mockClear()
      await userEvent.click(screen.getByRole('button', { name: 'Carica messaggi precedenti' }))
      await screen.findByText('Messaggio salvato 1')
      expect(within(screen.getByRole('log')).getAllByRole('article').map(article => Number(article.getAttribute('data-message-id'))))
        .toEqual(Array.from({ length: 54 }, (_, index) => index + 1))
      expect(scroll).toHaveBeenLastCalledWith({ block: 'start' })
      expect(state.history.mock.calls[1]![1]).toBe(5)
      expect(screen.queryByRole('button', { name: 'Carica messaggi precedenti' })).not.toBeInTheDocument()
    } finally { Element.prototype.scrollIntoView = previous }
  })
  it('orders submillisecond timestamps before using IDs to break exact ties', async () => {
    const { state } = setup()
    state.history.mockResolvedValue(json({ items: [
      { ...stored(2, 'Microsecondo successivo'), created_at: '2026-12-07T10:00:00.123999Z' },
      { ...stored(3, 'Microsecondo precedente'), created_at: '2026-12-07T10:00:00.123001Z' },
    ], limit: 50, next_before_id: null }))
    await ready()
    expect(within(screen.getByRole('log')).getAllByRole('article').map(article => article.getAttribute('data-message-id'))).toEqual(['3', '2'])
  })
  it('deduplicates persisted IDs across a successful send and recovery GET', async () => {
    const { state } = setup(proposed())
    state.send.mockResolvedValue(json(reply(proposed({ planning_result: null }), { message: 'Il costo ufficiale è 440 euro.' })))
    await ready(); await send('Quanto costa?'); await ready()
    expect(state.history).toHaveBeenCalledTimes(2)
    expect(screen.getAllByText('Quanto costa?')).toHaveLength(1)
    expect(screen.getAllByText('Il costo ufficiale è 440 euro.')).toHaveLength(1)
    expect(within(screen.getByRole('log')).getAllByRole('article')).toHaveLength(2)
    expect(screen.getByRole('button', { name: 'Seleziona itinerario 1005' })).toBeEnabled()
  })
  it('merges a new turn with an older page that finishes concurrently', async () => {
    const { state } = setup()
    state.histories.set(1, Array.from({ length: 52 }, (_, index) => stored(index + 1)))
    await ready()
    const older = deferred<Response>()
    state.history.mockReturnValueOnce(older.promise)
    await userEvent.click(screen.getByRole('button', { name: 'Carica messaggi precedenti' }))
    await send('Nuovo messaggio'); await ready()
    await act(async () => older.resolve(json({ items: [stored(1), stored(2), stored(3)], limit: 50, next_before_id: null })))
    expect(within(screen.getByRole('log')).getAllByRole('article')).toHaveLength(54)
    expect(screen.getAllByText('Nuovo messaggio')).toHaveLength(1)
    expect(screen.getAllByText('Messaggio salvato 3')).toHaveLength(1)
  })
  it('recovers committed messages after a lost POST response without resending', async () => {
    const { state } = setup()
    state.send.mockImplementation(async text => {
      state.histories.set(1, [stored(1, text), stored(2, 'Turno completato.', 1, 'assistant')])
      throw new TypeError('PRIVATE_URL')
    })
    await ready(); await send('Messaggio completato'); await ready()
    expect(screen.getAllByText('Messaggio completato')).toHaveLength(1)
    expect(screen.getAllByText('Turno completato.')).toHaveLength(1)
    expect(state.send).toHaveBeenCalledTimes(1)
  })
  it('does not present a failed user turn as saved history', async () => {
    const { state } = setup()
    state.send.mockResolvedValue(json(reply(conversation(), { message: 'Errore pubblico', error: { code: 'timeout', message: 'Errore pubblico' } }), 504))
    await ready(); await send('Turno fallito'); await ready()
    expect(within(screen.getByRole('log')).queryAllByRole('article')).toHaveLength(0)
    expect(screen.queryByText('Turno fallito')).not.toBeInTheDocument()
    expect(screen.getByText(/Nessun messaggio salvato/)).toBeVisible()
  })
  it('blocks sending until history loading succeeds and offers a safe retry', async () => {
    const { state } = setup()
    state.history.mockResolvedValueOnce(json({ detail: 'PRIVATE_DATABASE' }, 503))
    await screen.findByRole('button', { name: 'Recupera stato' })
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument()
    expect(screen.queryByText(/PRIVATE_DATABASE/)).not.toBeInTheDocument()
    state.histories.set(1, [stored(1, 'Ripristinato dal server')])
    await userEvent.click(screen.getByRole('button', { name: 'Recupera stato' }))
    await ready()
    expect(screen.getByText('Ripristinato dal server')).toBeVisible()
    expect(state.send).not.toHaveBeenCalled()
  })
  it('preserves visible history when loading older messages fails, then retries', async () => {
    const { state } = setup()
    state.histories.set(1, Array.from({ length: 52 }, (_, index) => stored(index + 1)))
    await ready()
    state.history.mockRejectedValueOnce(new TypeError('PRIVATE_DATABASE'))
    await userEvent.click(screen.getByRole('button', { name: 'Carica messaggi precedenti' }))
    expect(await screen.findByText(/Impossibile caricare i messaggi precedenti/)).toBeVisible()
    expect(within(screen.getByRole('log')).getAllByRole('article')).toHaveLength(50)
    expect(screen.getByRole('textbox')).toBeEnabled()
    await userEvent.click(screen.getByRole('button', { name: 'Carica messaggi precedenti' }))
    await screen.findByText('Messaggio salvato 1')
    expect(within(screen.getByRole('log')).getAllByRole('article')).toHaveLength(52)
    expect(screen.queryByText(/Impossibile caricare i messaggi precedenti/)).not.toBeInTheDocument()
  })
  it('ignores history from a conversation left while its request was pending', async () => {
    const { state } = setup()
    const late = deferred<Response>()
    state.history.mockReturnValueOnce(late.promise)
    state.histories.set(2, [stored(20, 'Seconda conversazione', 2)])
    await userEvent.click(await screen.findByRole('link', { name: /Conversazione #2/ }))
    await ready()
    expect(state.history.mock.calls[0]![2].signal!.aborted).toBe(true)
    await act(async () => late.resolve(json({ items: [stored(1, 'PRIVATO_PRIMA_CHAT')], limit: 50, next_before_id: null })))
    expect(screen.getByText('Seconda conversazione')).toBeVisible()
    expect(screen.queryByText('PRIVATO_PRIMA_CHAT')).not.toBeInTheDocument()
  })
  it('clears loaded history on logout and ignores a late page after another login', async () => {
    const { state } = setup()
    state.histories.set(1, Array.from({ length: 52 }, (_, index) => stored(index + 1, `PRIVATO_VECCHIO_${index}`)))
    await ready()
    const late = deferred<Response>()
    state.history.mockReturnValueOnce(late.promise)
    await userEvent.click(screen.getByRole('button', { name: 'Carica messaggi precedenti' }))
    const signal = state.history.mock.calls[1]![2].signal!
    await userEvent.click(screen.getByRole('button', { name: 'Logout' }))
    expect(signal.aborted).toBe(true)
    state.profile = { ...state.profile, id: 8, name: 'Nuovo Utente', email: 'new@example.com' }
    state.histories.set(1, [stored(90, 'Messaggio nuovo account')])
    const user = userEvent.setup()
    await user.type(screen.getByLabelText('Email'), 'new@example.com')
    await user.type(screen.getByLabelText('Password'), 'test-password')
    await user.click(screen.getByRole('button', { name: 'Accedi' }))
    await ready()
    await act(async () => late.resolve(json({ items: [stored(1, 'PRIVATO_VECCHIO_TARDIVO')], limit: 50, next_before_id: null })))
    expect(screen.getByText('Messaggio nuovo account')).toBeVisible()
    expect(screen.queryByText(/PRIVATO_VECCHIO/)).not.toBeInTheDocument()
  })
  it('keeps a booked conversation and its persisted transcript read-only', async () => {
    const { state } = setup(booked())
    state.histories.set(1, [stored(1, 'La mia richiesta'), stored(2, 'Prenotazione confermata.', 1, 'assistant')])
    await screen.findByText('Prenotazione confermata.')
    expect(screen.getByRole('textbox')).toBeDisabled()
    expect(screen.getByText('La mia richiesta')).toBeVisible()
    expect(screen.getByRole('heading', { name: 'Prenotazione simulata confermata' })).toBeVisible()
    expect(state.send).not.toHaveBeenCalled()
  })
  it('keeps historical proposal text separate from the current selectable proposals', async () => {
    const current = { ...proposal, itinerary_id: 1006 }
    const { state } = setup(proposed({ planning_result: { itineraries: [current], issues: [], synthetic_catalog: true } }))
    state.histories.set(1, [stored(1, 'Vecchia proposta itinerario 1005', 1, 'assistant')])
    await ready()
    expect(screen.getByText('Vecchia proposta itinerario 1005')).toBeVisible()
    expect(screen.queryByRole('button', { name: 'Seleziona itinerario 1005' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Seleziona itinerario 1006' })).toBeEnabled()
  })
  it('creates a conversation through the existing endpoint and recovers its URL context', async () => {
    const { fetcher } = setup(conversation(), '/chat')
    await screen.findByRole('heading', { name: /Ciao, Giulia/ })
    await userEvent.click(screen.getByRole('button', { name: 'Inizia una conversazione' }))
    await ready()
    expect(fetcher.mock.calls.filter(([url, init]) => url.endsWith('/conversations') && init?.method === 'POST')).toHaveLength(1)
    expect(screen.getByRole('heading', { name: 'Conversazione #1' })).toBeVisible()
    expect(screen.getByText(/Nessun messaggio salvato/)).toBeVisible()
    expect(screen.getByRole('log')).toHaveTextContent('')
  })
  it('recovers preferences, missing fields and clarifications without inventing chat history', async () => {
    const current = conversation()
    current.preferences = { ...current.preferences, country: 'IT', month: 3, year: 2027, departure_airport: 'MXP',
      duration_days: 3, travelers: 2, budget_amount: '1000.00', budget_unit: 'per_person', activity_preferences: ['culture'] }
    current.unresolved_fields = ['budget_unit']
    setup(current)
    await ready()
    const summary = screen.getByRole('region', { name: 'Preferenze raccolte' })
    expect(summary).toHaveTextContent('Italia')
    expect(summary).toHaveTextContent('marzo · 2027')
    expect(summary).toHaveTextContent('Per persona')
    expect(summary).toHaveTextContent('Da chiarire: Tipo di budget')
    expect(screen.getByText('Dove vuoi andare?')).toBeVisible()
  })
  it('sends text, updates preferences and renders untrusted assistant text safely', async () => {
    const { state, fetcher } = setup()
    state.send.mockImplementation(async text => {
      expect(text).toBe('Italia')
      const current = conversation()
      current.preferences.country = 'IT'
      return json(reply(current, { message: '<img src=x onerror=alert(1)>', questions: ['Quale budget?'] }))
    })
    await ready(); await send('Italia')
    expect(await screen.findByText('<img src=x onerror=alert(1)>')).toBeVisible()
    expect(screen.getByRole('log').querySelector('img')).toBeNull()
    expect(screen.getByRole('region', { name: 'Preferenze raccolte' })).toHaveTextContent('Italia')
    expect(screen.getByText('Quale budget?')).toBeVisible()
    const post = fetcher.mock.calls.find(([url]) => url.endsWith('/messages'))!
    expect(JSON.parse(post[1]!.body as string)).toEqual({ message: 'Italia' })
    expect(new Headers(post[1]!.headers).get('Authorization')).toBe('Bearer mock-chat-token')
  })
  it('supports Shift+Enter, Enter submission and prevents duplicate in-flight messages', async () => {
    const { state } = setup()
    const response = deferred<Response>()
    state.send.mockReturnValue(response.promise)
    await ready()
    const user = userEvent.setup()
    await user.type(screen.getByRole('textbox'), 'Italia{Shift>}{Enter}{/Shift}cultura')
    expect(screen.getByRole('textbox')).toHaveValue('Italia\ncultura')
    await user.keyboard('{Enter}')
    fireEvent.submit(screen.getByRole('form', { name: 'Invia un messaggio' }))
    fireEvent.keyDown(screen.getByRole('textbox'), { key: 'Enter' })
    expect(state.send).toHaveBeenCalledTimes(1)
    expect(screen.getByText('L’assistente sta elaborando…')).toBeVisible()
    expect(screen.getByRole('textbox')).toBeDisabled()
    await act(async () => response.resolve(json(reply(conversation()))))
    await ready()
  })
  it('keeps planner order, official costs and opens a reusable current-catalog detail panel', async () => {
    const second = { ...proposal, itinerary_id: 999, destination: { ...proposal.destination, name: 'Firenze' } }
    const { state } = setup(proposed({ planning_result: { itineraries: [second, proposal], issues: [], synthetic_catalog: true } }))
    await ready()
    const cards = within(screen.getByRole('region', { name: 'Proposte di viaggio' })).getAllByRole('article')
    expect(cards[0]).toHaveAccessibleName('Proposta 1: Firenze')
    expect(cards[1]).toHaveAccessibleName('Proposta 2: Roma')
    expect(cards[1]).toHaveTextContent('440,00')
    expect(cards[1]).toHaveTextContent('560,00')
    const user = userEvent.setup()
    const trigger = screen.getByRole('button', { name: 'Visualizza dettagli proposta 2' })
    await user.click(trigger)
    expect(await screen.findByRole('heading', { name: 'Volo di andata' })).toBeVisible()
    expect(state.detail).toHaveBeenCalledTimes(1)
    expect(screen.getByText(/Descrizioni e orari dal catalogo corrente/)).toBeVisible()
    expect(screen.getByText(/09:00 \(UTC\+01:00\)/)).toBeVisible()
    expect(screen.getByRole('heading', { name: 'Programma giornaliero' })).toBeVisible()
    await user.click(screen.getByRole('button', { name: 'Chiudi dettagli' }))
    expect(trigger).toHaveFocus()
  })
  it('selects by chat, never auto-confirms, then sends the exact server confirmation', async () => {
    const { state } = setup(proposed())
    state.send.mockImplementation(async text => {
      if (text.startsWith('Vorrei')) { state.current = pending(); return json(reply(state.current)) }
      state.current = booked(); return json(reply(state.current))
    })
    await ready()
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: 'Seleziona itinerario 1005' }))
    const confirm = await screen.findByRole('button', { name: 'Conferma prenotazione' })
    expect(state.send).toHaveBeenCalledTimes(1)
    expect(state.send.mock.calls[0]![0]).toBe("Vorrei prenotare l'itinerario 1005.")
    await user.click(confirm)
    expect(state.send.mock.calls[1]![0]).toBe(pending().pending_booking!.confirmation_message)
    expect(await screen.findByRole('heading', { name: 'Prenotazione simulata confermata' })).toBeVisible()
    expect(screen.getByText('#88')).toBeVisible()
    expect(screen.getByRole('textbox')).toBeDisabled()
    expect(screen.queryByRole('button', { name: 'Conferma prenotazione' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Inizia un altro viaggio' })).toBeEnabled()
  })
  it('recovers pending selection on refresh without any POST and cancels through chat', async () => {
    const { state } = setup(pending())
    state.send.mockResolvedValue(json(reply(proposed())))
    await ready()
    expect(screen.getByRole('button', { name: 'Conferma prenotazione' })).toBeEnabled()
    expect(state.send).not.toHaveBeenCalled()
    await userEvent.click(screen.getByRole('button', { name: 'Annulla selezione' }))
    await waitFor(() => expect(state.send).toHaveBeenCalledTimes(1))
    expect(state.send.mock.calls[0]![0]).toBe('Annulla la selezione')
    expect(screen.queryByRole('button', { name: 'Conferma prenotazione' })).not.toBeInTheDocument()
  })
  it('does not infer booking success from assistant prose', async () => {
    const { state } = setup()
    state.send.mockResolvedValue(json(reply(conversation(), { message: 'Prenotazione confermata!' })))
    await ready(); await send('Ciao')
    expect(await screen.findByText('Prenotazione confermata!')).toBeVisible()
    expect(screen.queryByRole('heading', { name: 'Prenotazione simulata confermata' })).not.toBeInTheDocument()
  })
  it('hides proposals invalidated by preference changes', async () => {
    const { state } = setup(proposed())
    state.send.mockResolvedValue(json(reply(proposed({ requires_regeneration: true }))))
    await ready(); await send('Cambia paese')
    expect(await screen.findByText(/Le proposte precedenti non sono utilizzabili/)).toBeVisible()
    expect(screen.queryByRole('button', { name: 'Seleziona itinerario 1005' })).not.toBeInTheDocument()
  })
  it('disables selection if a detail reveals a superseded itinerary', async () => {
    const { state } = setup(proposed())
    state.detail.mockResolvedValue(json({ ...persisted, status: 'superseded' }))
    await ready(); await userEvent.click(screen.getByRole('button', { name: 'Visualizza dettagli proposta 1' }))
    expect(await screen.findByText(/L’itinerario non è più una proposta valida/)).toBeVisible()
    expect(screen.getByRole('button', { name: 'Seleziona itinerario 1005' })).toBeDisabled()
  })
  it('enables regenerated proposal IDs and their confirmation without re-enabling obsolete IDs', async () => {
    const { state } = setup(pending())
    state.detail.mockResolvedValue(json({ ...persisted, status: 'superseded' }))
    const fresh = { ...proposal, itinerary_id: 1006 }
    const regenerated = proposed({ planning_result: { itineraries: [fresh], issues: [], synthetic_catalog: true } })
    const selected = { ...regenerated, state: 'booking_in_progress' as const,
      // Even if an obsolete ID reappears in a later response, it stays blocked.
      planning_result: { itineraries: [proposal, fresh], issues: [], synthetic_catalog: true },
      pending_booking: { ...pending().pending_booking!, itinerary_id: 1006,
        confirmation_message: "Confermo la prenotazione dell'itinerario 1006, codice fedcba654321." } }
    state.send.mockResolvedValueOnce(json(reply(regenerated))).mockResolvedValueOnce(json(reply(selected)))
    await ready()
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: 'Visualizza dettagli proposta 1' }))
    await screen.findByText(/L’itinerario non è più una proposta valida/)
    expect(screen.getByRole('button', { name: 'Seleziona itinerario 1005' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Conferma prenotazione' })).toBeDisabled()
    await send('Rigenera gli itinerari')
    await ready()
    expect(screen.getByRole('button', { name: 'Seleziona itinerario 1006' })).toBeEnabled()
    expect(screen.queryByText(/L’itinerario non è più una proposta valida/)).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Seleziona itinerario 1006' }))
    await ready()
    expect(state.send.mock.calls[1]![0]).toBe("Vorrei prenotare l'itinerario 1006.")
    expect(screen.getByRole('button', { name: 'Seleziona itinerario 1005' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Seleziona itinerario 1006' })).toBeEnabled()
    expect(screen.getByRole('button', { name: 'Conferma prenotazione' })).toBeEnabled()
  })
  it('keeps known obsolete IDs blocked when recovery returns the same proposals and pending selection', async () => {
    const { state } = setup(pending())
    state.detail.mockResolvedValue(json({ ...persisted, status: 'unavailable' }))
    await ready()
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: 'Visualizza dettagli proposta 1' }))
    await screen.findByText(/L’itinerario non è più una proposta valida/)
    await user.click(screen.getByRole('button', { name: 'Recupera stato' }))
    await ready()
    expect(state.get).toHaveBeenCalledTimes(2)
    expect(screen.getByRole('button', { name: 'Seleziona itinerario 1005' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Conferma prenotazione' })).toBeDisabled()
    expect(state.send).not.toHaveBeenCalled()
  })
  it.each(['price_changed', 'resources_unavailable'] as const)('handles structured 409 %s and removes invalid booking actions', async code => {
    const { state } = setup(pending())
    state.send.mockImplementation(async () => {
      state.current = conversation(1, { requires_regeneration: true, missing_fields: [] })
      return json(reply(state.current, { booking_problem: { code, message: 'Public problem' } }), 409)
    })
    await ready(); await userEvent.click(screen.getByRole('button', { name: 'Conferma prenotazione' }))
    expect(await screen.findByText(code === 'price_changed' ? /Il prezzo è cambiato/ : /Una risorsa non è più disponibile/)).toBeVisible()
    await waitFor(() => expect(state.get).toHaveBeenCalledTimes(2))
    expect(screen.queryByRole('button', { name: 'Conferma prenotazione' })).not.toBeInTheDocument()
    expect(state.send).toHaveBeenCalledTimes(1)
  })
  it('recovers a version conflict without retrying the POST', async () => {
    const { state } = setup(pending())
    state.send.mockImplementation(async () => { state.current = conversation(); return json({ detail: { code: 'concurrent_update', message: 'PRIVATE_SQL' } }, 409) })
    await ready(); await send('Ciao')
    expect(await screen.findByText(/Lo stato è cambiato/)).toBeVisible()
    await ready()
    expect(state.get).toHaveBeenCalledTimes(2)
    expect(state.send).toHaveBeenCalledTimes(1)
    expect(screen.queryByText(/PRIVATE_SQL/)).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Conferma prenotazione' })).not.toBeInTheDocument()
  })
  it('recovers a committed booking after confirmation timeout, without a second POST', async () => {
    const { state } = setup(pending())
    state.send.mockImplementation(async (_text, init) => new Promise((_resolve, reject) => {
      init.signal!.addEventListener('abort', () => { state.current = booked(); reject(new DOMException('Aborted', 'AbortError')) })
    }))
    await ready()
    vi.useFakeTimers()
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Conferma prenotazione' })) })
    expect(screen.getByRole('button', { name: 'Conferma prenotazione' })).toBeDisabled()
    await act(async () => { await vi.advanceTimersByTimeAsync(CHAT_TIMEOUT_MS + 1) })
    expect(screen.getByRole('heading', { name: 'Prenotazione simulata confermata' })).toBeVisible()
    expect(state.get).toHaveBeenCalledTimes(2)
    expect(state.send).toHaveBeenCalledTimes(1)
    expect(screen.queryByRole('button', { name: 'Conferma prenotazione' })).not.toBeInTheDocument()
  })
  it('blocks another confirmation when recovery fails and unlocks only after a successful GET', async () => {
    const { state } = setup(pending())
    await ready()
    state.send.mockRejectedValue(new TypeError('PRIVATE_URL'))
    state.get.mockResolvedValueOnce(json({}, 503))
    await userEvent.click(screen.getByRole('button', { name: 'Conferma prenotazione' }))
    expect(await screen.findByText(/Impossibile verificare lo stato aggiornato/)).toBeVisible()
    expect(screen.getByRole('button', { name: 'Conferma prenotazione' })).toBeDisabled()
    expect(screen.getByRole('textbox')).toBeDisabled()
    state.current = booked()
    await userEvent.click(screen.getByRole('button', { name: 'Recupera stato' }))
    expect(await screen.findByRole('heading', { name: 'Prenotazione simulata confermata' })).toBeVisible()
    expect(state.send).toHaveBeenCalledTimes(1)
  })
  it.each([422, 502, 503, 504])('handles HTTP %s, keeps safe messages and recovers authoritative preferences', async status => {
    const { state } = setup()
    state.send.mockImplementation(async () => {
      state.current = conversation()
      state.current.preferences.country = 'ES'
      return json(status === 422 ? { detail: [{ loc: ['body', 'message'], input: 'PRIVATE_INPUT' }] }
        : reply(state.current, { error: { code: 'timeout', message: 'PRIVATE_PROVIDER' }, message: 'Riprova tra poco.' }), status)
    })
    await ready(); await send('Spagna'); await ready()
    expect(state.get).toHaveBeenCalledTimes(2)
    expect(state.send).toHaveBeenCalledTimes(1)
    expect(screen.getByRole('region', { name: 'Preferenze raccolte' })).toHaveTextContent('Spagna')
    expect(screen.queryByText(/PRIVATE_/)).not.toBeInTheDocument()
    expect(screen.getAllByRole('alert').length).toBeGreaterThan(0)
  })
  it('recovers cached proposals after an informational response omits planning_result', async () => {
    const { state } = setup(proposed())
    state.send.mockResolvedValue(json(reply(proposed({ planning_result: null }), { reused_result: true, presentation_fallback: true })))
    await ready(); await send('Quanto costa?'); await ready()
    expect(state.get).toHaveBeenCalledTimes(2)
    expect(screen.getByRole('button', { name: 'Seleziona itinerario 1005' })).toBeEnabled()
    expect(screen.getByText(/Proposte esistenti riutilizzate/)).toBeVisible()
    expect(screen.getByText(/Riepilogo essenziale disponibile/)).toBeVisible()
  })
  it('shows no-results planning issues while allowing a new chat message', async () => {
    setup(conversation(1, { planning_result: { itineraries: [], synthetic_catalog: true, issues: [{ code: 'budget_insufficient', message: 'Budget insufficiente per questo viaggio.' }] } }))
    await ready()
    expect(screen.getByText('Budget insufficiente per questo viaggio.')).toBeVisible()
    expect(screen.queryByRole('region', { name: 'Proposte di viaggio' })).not.toBeInTheDocument()
  })
  it('navigates conversations, aborts the previous request and ignores its late response', async () => {
    const { state } = setup()
    const late = deferred<Response>()
    state.send.mockReturnValue(late.promise)
    await ready(); await send('Messaggio primo viaggio')
    const signal = state.send.mock.calls[0]![1].signal!
    await userEvent.click(screen.getByRole('link', { name: /Conversazione #2/ }))
    await ready()
    expect(signal.aborted).toBe(true)
    await act(async () => late.resolve(json(reply(proposed(), { message: 'RISPOSTA_TARDIVA' }))))
    expect(screen.getByRole('heading', { name: 'Conversazione #2' })).toBeVisible()
    expect(screen.queryByText('RISPOSTA_TARDIVA')).not.toBeInTheDocument()
    expect(screen.queryByText('Messaggio primo viaggio')).not.toBeInTheDocument()
    await userEvent.click(screen.getByRole('link', { name: /Conversazione #1/ }))
    await ready()
    expect(screen.getByText('Messaggio primo viaggio')).toBeVisible()
    expect(state.get.mock.calls.map(([id]) => id)).toEqual([1, 2, 1])
  })
  it('paginates and orders summaries by update time, marking confirmed conversations', async () => {
    const { state } = setup(conversation(), '/chat')
    state.list.mockImplementation(async offset => json({ items: offset ? [conversation(22)] : [conversation(1), conversation(9, { state: 'booked', updated_at: '2026-12-08T10:00:00Z' })], total: 21, limit: 20, offset }))
    await userEvent.click(await screen.findByRole('button', { name: 'Aggiorna elenco' }))
    const next = await screen.findByRole('button', { name: 'Conversazioni successive' })
    const links = within(screen.getByRole('navigation', { name: 'Elenco conversazioni' })).getAllByRole('link')
    expect(links[0]).toHaveTextContent('Conversazione #9')
    expect(links[0]).toHaveTextContent('Prenotazione confermata')
    await userEvent.click(next)
    expect(await screen.findByRole('link', { name: /Conversazione #22/ })).toBeVisible()
    expect(state.list).toHaveBeenLastCalledWith(20)
  })
  it('redirects an expired chat session to login', async () => {
    const { state } = setup()
    await ready()
    state.send.mockResolvedValue(json({}, 401))
    await send('Ciao')
    expect(await screen.findByRole('heading', { name: 'Bentornato, esploratore.' })).toBeVisible()
    expect(sessionStore.get()).toBeNull()
  })
  it('prevents duplicate confirmations even before React renders the disabled button', async () => {
    const { state } = setup(pending())
    const result = deferred<Response>()
    state.send.mockReturnValue(result.promise)
    await ready()
    const button = screen.getByRole('button', { name: 'Conferma prenotazione' })
    fireEvent.click(button); fireEvent.click(button)
    expect(state.send).toHaveBeenCalledTimes(1)
    await act(async () => result.resolve(json(reply(booked()))))
    expect(screen.getByRole('heading', { name: 'Prenotazione simulata confermata' })).toBeVisible()
  })
  it('ignores a late GET after changing the selected conversation', async () => {
    const { state } = setup()
    const late = deferred<Response>()
    state.get.mockReturnValueOnce(late.promise)
    await userEvent.click(await screen.findByRole('link', { name: /Conversazione #2/ }))
    await ready()
    await act(async () => late.resolve(json(pending())))
    expect(screen.getByRole('heading', { name: 'Conversazione #2' })).toBeVisible()
    expect(screen.queryByRole('button', { name: 'Conferma prenotazione' })).not.toBeInTheDocument()
  })
  it('does not navigate away when creation completes after another conversation was selected', async () => {
    const { fetcher } = setup(conversation(), '/chat')
    await screen.findByRole('link', { name: /Conversazione #2/ })
    const creation = deferred<Response>()
    fetcher.mockImplementationOnce(async () => creation.promise)
    const user = userEvent.setup()
    await user.click(screen.getByRole('button', { name: 'Nuova conversazione' }))
    await user.click(screen.getByRole('link', { name: /Conversazione #2/ }))
    await ready()
    await act(async () => creation.resolve(json(conversation(3), 201)))
    expect(screen.getByRole('heading', { name: 'Conversazione #2' })).toBeVisible()
  })
  it('rejects blank and over-limit text without a POST', async () => {
    const { state } = setup()
    await ready()
    fireEvent.change(screen.getByRole('textbox'), { target: { value: '   ' } })
    fireEvent.submit(screen.getByRole('form', { name: 'Invia un messaggio' }))
    fireEvent.change(screen.getByRole('textbox'), { target: { value: 'x'.repeat(8001) } })
    fireEvent.keyDown(screen.getByRole('textbox'), { key: 'Enter' })
    expect(state.send).not.toHaveBeenCalled()
    expect(screen.getByRole('button', { name: 'Invia messaggio' })).toBeDisabled()
  })
  it('shows uncertain creation in the main content even when the sidebar is collapsed', async () => {
    const { fetcher } = setup(conversation(), '/chat')
    await screen.findByRole('link', { name: /Conversazione #2/ })
    fetcher.mockRejectedValueOnce(new TypeError('PRIVATE_URL'))
    await userEvent.click(screen.getByRole('button', { name: 'Inizia una conversazione' }))
    const alert = await screen.findByRole('alert')
    expect(alert).toHaveTextContent('Creazione non confermata')
    expect(alert.closest('main')).toBeInTheDocument()
    expect(alert).not.toHaveTextContent('PRIVATE_URL')
    expect(fetcher.mock.calls.filter(([url, init]) => url.endsWith('/conversations') && init?.method === 'POST')).toHaveLength(1)
  })
  it.each([404, 422, 503])('handles a non-resumable conversation HTTP %s without offering send', async status => {
    const { state } = setup()
    state.get.mockResolvedValue(json({ detail: 'PRIVATE_INTERNAL' }, status))
    expect(await screen.findByRole('button', { name: 'Recupera stato' })).toBeVisible()
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument()
    expect(screen.queryByText(/PRIVATE_INTERNAL/)).not.toBeInTheDocument()
  })
})
