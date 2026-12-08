import { useCallback, useEffect, useLayoutEffect, useRef, useState, type FormEvent } from 'react'
import { CheckCircle2, LoaderCircle, Send } from 'lucide-react'
import { Link } from 'react-router'
import { ApiError } from '../api/client'
import { conversationsApi, decodeChatError } from '../api/conversations'
import { bookingsApi } from '../api/bookings'
import { ItineraryCard } from './ItineraryCard'
import { ItineraryDetails, TripDetails } from './ItineraryDetails'
import { PreferencesSummary } from './PreferencesSummary'
import { ImagePreferences } from './ImagePreferences'
import { useConversations } from '../hooks/useConversations'
import type { ChatResponse, ConversationDetail, PersistedMessage } from '../types/travel'
import { bookingProblemText, chatErrorText, dateOnly, money, stateLabels } from '../utils/travel'

function mergeMessages(current: PersistedMessage[], incoming: PersistedMessage[]) {
  const unique = new Map(current.map(message => [message.id, message]))
  incoming.forEach(message => unique.set(message.id, message))
  return [...unique.values()].sort((a, b) => {
    // PostgreSQL has microsecond precision, beyond Date.parse's milliseconds.
    const instant = (value: string) => BigInt(Date.parse(value)) * 1000n
      + BigInt((value.match(/\.(\d+)/)?.[1] ?? '').padEnd(6, '0').slice(3, 6))
    const difference = instant(a.created_at) - instant(b.created_at)
    return difference < 0n ? -1 : difference > 0n ? 1 : a.id - b.id
  })
}

function additionalQuestions(response: ChatResponse | null) {
  if (!response) return []
  const normalize = (text: string) => text.trim().replace(/\s+/g, ' ').toLocaleLowerCase('it')
  const message = normalize(response.message)
  const seen = new Set<string>()
  return response.questions.filter(question => {
    const text = normalize(question)
    if (!text || message.includes(text) || seen.has(text)) return false
    seen.add(text)
    return true
  })
}

export function ConversationChat({ id }: { id: number }) {
  const { refresh, create, creating } = useConversations()
  const [messages, setMessages] = useState<PersistedMessage[]>([])
  const [beforeId, setBeforeId] = useState<number | null>(null)
  const [olderLoading, setOlderLoading] = useState(false)
  const [historyError, setHistoryError] = useState('')
  const [conversation, setConversation] = useState<ConversationDetail | null>(null)
  const [lastResponse, setLastResponse] = useState<ChatResponse | null>(null)
  const [draft, setDraft] = useState('')
  const [ready, setReady] = useState(false)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [recoveryError, setRecoveryError] = useState('')
  const [detailId, setDetailId] = useState<number | null>(null)
  // Keep known obsolete IDs blocked across replies and recovery; new IDs are independent.
  const [obsoleteIds, setObsoleteIds] = useState<Set<number>>(() => new Set())
  const request = useRef<AbortController | null>(null)
  const olderRequest = useRef<AbortController | null>(null)
  const scrollAnchor = useRef<number | null>(null)
  const log = useRef<HTMLDivElement>(null)
  const input = useRef<HTMLTextAreaElement>(null)
  const end = useRef<HTMLDivElement>(null)
  const detailsTrigger = useRef<HTMLButtonElement | null>(null)
  const questions = additionalQuestions(lastResponse)

  const recover = useCallback(async (signal: AbortSignal) => {
    olderRequest.current?.abort()
    olderRequest.current = null
    setOlderLoading(false)
    setHistoryError('')
    setReady(false)
    setRecoveryError('')
    try {
      const [current, history] = await Promise.all([conversationsApi.get(id, signal), conversationsApi.history(id, signal)])
      if (signal.aborted) return
      if (current.id !== id) throw new ApiError(502)
      if (history.items.some(message => message.conversation_id !== id)) throw new ApiError(502)
      setMessages(mergeMessages([], history.items))
      setBeforeId(history.next_before_id)
      setConversation(current)
      setReady(true)
      refresh()
    } catch (failure) {
      if (signal.aborted) return
      if (failure instanceof ApiError && (failure.status === 404 || failure.status === 422)) {
        setConversation(null)
        setRecoveryError('Conversazione non disponibile, non accessibile o non valida. Selezionane un’altra o creane una nuova.')
      } else setRecoveryError('Impossibile verificare lo stato aggiornato. Invio e conferma bloccati: recupera lo stato prima di riprovare.')
    }
  }, [id, refresh])
  useEffect(() => {
    const controller = new AbortController()
    request.current = controller
    async function load() {
      await recover(controller.signal)
      if (!controller.signal.aborted) { request.current = null; setLoading(false); input.current?.focus() }
    }
    void load()
    return () => { controller.abort(); request.current?.abort(); olderRequest.current?.abort() }
  }, [recover])
  useLayoutEffect(() => {
    if (scrollAnchor.current !== null) {
      log.current?.querySelector(`[data-message-id="${scrollAnchor.current}"]`)?.scrollIntoView?.({ block: 'start' })
      scrollAnchor.current = null
    } else end.current?.scrollIntoView?.({ behavior: 'smooth', block: 'nearest' })
  }, [messages, busy])
  async function loadOlder() {
    if (beforeId === null || olderRequest.current || request.current) return
    const controller = new AbortController()
    olderRequest.current = controller
    setOlderLoading(true)
    setHistoryError('')
    try {
      const page = await conversationsApi.history(id, controller.signal, beforeId)
      if (controller.signal.aborted) return
      if (page.items.some(message => message.conversation_id !== id)) throw new ApiError(502)
      scrollAnchor.current = messages[0]?.id ?? null
      setMessages(current => mergeMessages(current, page.items))
      setBeforeId(page.next_before_id)
    } catch {
      if (!controller.signal.aborted) setHistoryError('Impossibile caricare i messaggi precedenti. Riprova.')
    } finally {
      if (!controller.signal.aborted) { olderRequest.current = null; setOlderLoading(false) }
    }
  }
  const markObsolete = useCallback((itineraryId: number) => {
    setObsoleteIds(previous => new Set(previous).add(itineraryId))
  }, [])
  async function recoverManually() {
    if (request.current) return
    const controller = new AbortController()
    request.current = controller
    setLoading(true)
    await recover(controller.signal)
    if (!controller.signal.aborted) { request.current = null; setLoading(false) }
  }
  function applyResponse(response: ChatResponse) {
    setConversation(response)
    setLastResponse(response)
    setMessages(current => mergeMessages(current, response.messages ?? []))
    if (response.error) setError(chatErrorText[response.error.code] ?? 'Servizio temporaneamente non disponibile.')
    refresh()
  }
  async function send(text: string) {
    if (request.current || !ready || !text.trim() || Array.from(text).length > 8000 || conversation?.state === 'booked') return
    const controller = new AbortController()
    request.current = controller
    setBusy(true)
    setError('')
    setLastResponse(null)
    setDetailId(null)
    setDraft('')
    try {
      const response = await conversationsApi.send(id, text, controller.signal)
      if (controller.signal.aborted) return
      if (response.id !== id) throw new ApiError(502)
      applyResponse(response)
      // GET recovers cached proposals sometimes omitted from a message response.
      if (!response.messages?.length || response.error || (response.state === 'itinerary_proposed' && !response.planning_result)) await recover(controller.signal)
    } catch (failure) {
      if (controller.signal.aborted) return
      const response = failure instanceof ApiError ? decodeChatError(failure.data) : undefined
      if (failure instanceof ApiError && failure.status === 409 && response?.id === id
        && conversation?.modification && pending?.confirmation_message === text
        && response.modification?.modification_id === conversation.modification.modification_id
        && response.booking_problem && ['price_changed', 'resources_unavailable', 'proposal_changed', 'departure_passed'].includes(response.booking_problem.code)) {
        // Keep this failed batch blocked even if recovery briefly returns an old
        // snapshot. Fresh proposal IDs remain independent and selectable.
        const rejectedIds = [pending.itinerary_id, ...(conversation.planning_result?.itineraries.map(proposal => proposal.itinerary_id) ?? [])]
        setObsoleteIds(previous => new Set([...previous, ...rejectedIds]))
      }
      if (response?.id === id) applyResponse(response)
      setError(failure instanceof ApiError && failure.status === 409
        ? 'Lo stato è cambiato. Nessun messaggio reinviato: recupero della conversazione.'
        : failure instanceof ApiError && failure.status === 422 ? 'Messaggio non valido: usa da 1 a 8000 caratteri.'
        : failure instanceof ApiError && failure.status === 404 ? 'Conversazione non disponibile o non accessibile.'
        : failure instanceof ApiError && failure.status === 401 ? 'Sessione scaduta. Accedi di nuovo.'
        : 'Risposta non ricevuta o servizio non disponibile. L’operazione potrebbe essere stata completata: verifico lo stato prima di consentire un nuovo invio.')
      if (!(failure instanceof ApiError && failure.status === 401)) await recover(controller.signal)
    } finally {
      if (!controller.signal.aborted) { request.current = null; setBusy(false); input.current?.focus() }
    }
  }
  function submit(event: FormEvent) { event.preventDefault(); void send(draft) }
  async function cancelModification() {
    const change = conversation?.modification
    if (!change || request.current || !ready) return
    const controller = new AbortController()
    request.current = controller
    setBusy(true)
    setError('')
    setLastResponse(null)
    setDetailId(null)
    try {
      const context = await bookingsApi.cancelModification(change.booking_id, change.modification_id, controller.signal)
      if (controller.signal.aborted) return
      if (context.id !== id) throw new ApiError(502)
      setConversation(context)
      await recover(controller.signal)
    } catch (failure) {
      if (controller.signal.aborted) return
      setError(failure instanceof ApiError && failure.status === 409
        ? 'Modifica cambiata: recupero lo stato aggiornato.'
        : 'Esito annullamento non verificato: recupero lo stato. La prenotazione resta valida.')
      if (!(failure instanceof ApiError && failure.status === 401)) await recover(controller.signal)
    } finally {
      if (!controller.signal.aborted) { request.current = null; setBusy(false) }
    }
  }
  const booked = conversation?.state === 'booked'
  const locked = !ready || busy || loading || booked
  const canSelect = !locked && !conversation?.requires_regeneration
    && (conversation?.state === 'itinerary_proposed' || conversation?.state === 'booking_in_progress')
  const pending = conversation?.pending_booking
  const booking = conversation?.booking
  const modification = conversation?.modification
  const proposals = !conversation?.requires_regeneration && !booked ? conversation?.planning_result?.itineraries ?? [] : []
  const obsolete = proposals.some(proposal => obsoleteIds.has(proposal.itinerary_id))
    || Boolean(pending && obsoleteIds.has(pending.itinerary_id))
  const problem = lastResponse?.booking_problem
  return <section className="chat-page" aria-labelledby="chat-heading">
    <header className="chat-heading"><div><div className="eyebrow"><span /> UNA NUOVA DIREZIONE</div><h1 id="chat-heading">Conversazione #{id}</h1></div>
      {conversation && <span className="status-pill">{stateLabels[conversation.state]}</span>}</header>
    {loading && <p role="status">Recupero stato conversazione…</p>}
    {recoveryError && <div role="alert" className="notice error">{recoveryError}<button className="text-button" onClick={() => void recoverManually()} disabled={loading || busy}>Recupera stato</button></div>}
    {conversation && <>
      <PreferencesSummary conversation={conversation} />
      {modification && <section className="booking-modification" aria-labelledby="modification-title">
        <span className="eyebrow">MODIFICA IN CORSO · PRENOTAZIONE #{modification.booking_id}</span>
        <h2 id="modification-title">Il viaggio originale resta valido</h2>
        <p>Modifica le preferenze in chat, genera alternative e conferma esplicitamente la sostituzione. Nessun pagamento reale.</p>
        <details><summary>Confronta il viaggio originale: {modification.original_itinerary.destination.name}</summary>
          <TripDetails trip={modification.original_itinerary} /></details>
        <dl className="modification-prices"><div><dt>Prezzo originale</dt><dd>{money(modification.original_total)}</dd></div>
          {modification.proposed_total !== null && <div><dt>Nuovo prezzo</dt><dd>{money(modification.proposed_total)}</dd></div>}
          {modification.price_difference !== null && <div><dt>Differenza</dt><dd>{money(modification.price_difference)}</dd></div>}</dl>
        <button className="button secondary" disabled={Boolean(locked)} onClick={() => void cancelModification()}>Annulla modifica</button>
        <p className="subtle-note">Annullare la modifica ripristina le preferenze precedenti e conserva la prenotazione originale.</p>
      </section>}
      {!messages.length && <div className="notice context-notice">Nessun messaggio salvato per questa conversazione. Preferenze, proposte e selezione correnti sono recuperate dal server.
        {conversation.previous_question && <p>{conversation.previous_question}</p>}</div>}
      {beforeId !== null && <button className="button secondary" disabled={olderLoading || busy || loading} onClick={() => void loadOlder()}>{olderLoading ? 'Caricamento messaggi precedenti…' : 'Carica messaggi precedenti'}</button>}
      {historyError && <p role="alert" className="notice error">{historyError}</p>}
      <div ref={log} className="message-log" role="log" aria-label="Storico messaggi" aria-relevant="additions" aria-live="polite">
        {messages.map(message => <article key={message.id} data-message-id={message.id} className={`chat-message ${message.role}`}><span>{message.role === 'user' ? 'Tu' : 'Travel AI'}</span><p>{message.content}</p></article>)}
        {busy && <div role="status" className="processing"><LoaderCircle className="spin" size={17} aria-hidden="true" />L’assistente sta elaborando…</div>}<div ref={end} />
      </div>
      {error && <p role="alert" className="notice error">{error}</p>}
      {problem && <p role="alert" className="notice error">{bookingProblemText[problem.code] ?? 'Selezione da verificare.'}</p>}
      {questions.length ? <div className="clarification"><strong>Da chiarire</strong><ul>{questions.map((question, index) => <li key={index}>{question}</li>)}</ul></div> : null}
      {lastResponse?.reused_result && <p className="subtle-note">Proposte esistenti riutilizzate dal backend.</p>}
      {lastResponse?.presentation_fallback && <p className="subtle-note">Riepilogo essenziale disponibile. I dati strutturati restano la fonte ufficiale.</p>}
      {conversation.requires_regeneration && <p className="notice">Le proposte precedenti non sono utilizzabili. Chiedi in chat di generare nuovi itinerari.</p>}
      {conversation.planning_result?.issues.length ? <div className="notice"><ul>{conversation.planning_result.issues.map((issue, index) => <li key={index}>{issue.message}</li>)}</ul></div> : null}
      {obsolete && <div role="alert" className="notice error">L’itinerario non è più una proposta valida. Selezione e conferma disabilitate per le proposte obsolete.<button className="text-button" disabled={busy || loading} onClick={() => void recoverManually()}>Recupera stato</button></div>}
      {proposals.length > 0 && <section className="proposals-section" aria-label="Proposte di viaggio"><div className="proposal-heading"><h2>Le tue possibili partenze</h2><span>CATALOGO SINTETICO</span></div>
        <div className="itinerary-grid">{proposals.map((proposal, index) => <ItineraryCard key={proposal.itinerary_id} proposal={proposal} position={index + 1} selectable={Boolean(canSelect && !obsoleteIds.has(proposal.itinerary_id))}
          onDetails={() => { detailsTrigger.current = document.activeElement instanceof HTMLButtonElement ? document.activeElement : null; setDetailId(proposal.itinerary_id) }}
          onSelect={() => void send(`Vorrei prenotare l'itinerario ${proposal.itinerary_id}.`)} />)}</div>
        <p className="subtle-note">Prezzi della proposta originale. Selezionare non riserva risorse e non conferma alcuna prenotazione.</p>
      </section>}
      {detailId !== null && <ItineraryDetails key={detailId} id={detailId} conversationId={id} onObsolete={markObsolete} onClose={() => { setDetailId(null); detailsTrigger.current?.focus() }} />}
      {pending && !booked && <section className="pending-booking" aria-labelledby="pending-title">
        <span className="eyebrow">PRENOTAZIONE SIMULATA · DA CONFERMARE</span><h2 id="pending-title">Confermi il viaggio a {pending.proposal.destination.name}?</h2>
        <p>Itinerario #{pending.itinerary_id} · {dateOnly(pending.proposal.start_date)} – {dateOnly(pending.proposal.end_date)} · {pending.proposal.travelers} viaggiatori</p>
        <strong className="pending-price">{money(pending.proposal.costs.total)}</strong><p>Totale ufficiale. Nessun pagamento reale. Le disponibilità saranno verificate alla conferma.</p>
        <div className="booking-actions"><button className="button primary" disabled={Boolean(locked || obsoleteIds.has(pending.itinerary_id) || conversation.requires_regeneration || conversation.state !== 'booking_in_progress')}
          onClick={() => void send(pending.confirmation_message)}>{modification ? 'Conferma modifica' : 'Conferma prenotazione'}</button>
          <button className="button secondary" disabled={Boolean(locked)} onClick={() => void send('Annulla la selezione')}>Annulla selezione</button></div>
      </section>}
      {booking?.status === 'confirmed' && booked && <section className="booking-success" aria-labelledby="booking-title">
        <CheckCircle2 size={26} aria-hidden="true" /><h2 id="booking-title">Prenotazione simulata confermata</h2><p>Identificativo prenotazione: <strong>#{booking.booking_id}</strong></p>
        <h3>{booking.itinerary.destination.name}</h3><TripDetails trip={booking.itinerary} />
        <p className="notice">Prezzi salvati. Descrizioni e orari dal catalogo corrente. Nessun acquisto o pagamento reale.</p>
        <Link className="button secondary" to={`/bookings/${booking.booking_id}`}>Visualizza prenotazione #{booking.booking_id}</Link>
        <button className="button primary" disabled={creating} onClick={() => void create()}>Inizia un altro viaggio</button>
      </section>}
      <form className="chat-composer" onSubmit={submit} aria-label="Invia un messaggio">
        <label htmlFor="chat-message">{booked ? 'Viaggio confermato. Crea una nuova conversazione per continuare.' : 'Racconta il tuo prossimo viaggio'}</label>
        <div><textarea id="chat-message" ref={input} value={draft} disabled={Boolean(locked)} rows={3} maxLength={16000}
          aria-describedby="composer-hint" placeholder="Destinazione, date, budget… cominciamo da quello che sai."
          onChange={event => setDraft(event.target.value)} onKeyDown={event => { if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); void send(draft) } }} />
          <button className="button primary" type="submit" disabled={Boolean(locked || !draft.trim() || Array.from(draft).length > 8000)} aria-label="Invia messaggio"><Send size={18} aria-hidden="true" /></button></div>
        <small id="composer-hint">Enter per inviare · Shift+Enter per andare a capo · {Array.from(draft).length}/8000 caratteri. Messaggi dei turni completati salvati nella conversazione.</small>
      </form>
      <ImagePreferences key={`${id}:${conversation.updated_at}:${Boolean(locked || pending)}`} id={id}
        version={conversation.updated_at} disabled={Boolean(locked || pending)} onConfirm={send} onStale={recoverManually} />
    </>}
  </section>
}
