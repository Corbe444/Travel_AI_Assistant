import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { CheckCircle2, LoaderCircle, Send } from 'lucide-react'
import { Link } from 'react-router'
import { ApiError } from '../api/client'
import { conversationsApi, decodeChatError } from '../api/conversations'
import { ItineraryCard } from './ItineraryCard'
import { ItineraryDetails, TripDetails } from './ItineraryDetails'
import { PreferencesSummary } from './PreferencesSummary'
import { useConversations } from '../hooks/useConversations'
import type { ChatResponse, ConversationDetail } from '../types/travel'
import { bookingProblemText, chatErrorText, dateOnly, money, stateLabels } from '../utils/travel'

export function ConversationChat({ id }: { id: number }) {
  const { transcripts, append, refresh, create, creating } = useConversations()
  const messages = transcripts[id] ?? []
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
  const input = useRef<HTMLTextAreaElement>(null)
  const end = useRef<HTMLDivElement>(null)
  const detailsTrigger = useRef<HTMLButtonElement | null>(null)

  const recover = useCallback(async (signal: AbortSignal) => {
    setReady(false)
    setRecoveryError('')
    try {
      const current = await conversationsApi.get(id, signal)
      if (signal.aborted) return
      if (current.id !== id) throw new ApiError(502)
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
    return () => { controller.abort(); request.current?.abort() }
  }, [recover])
  useEffect(() => { end.current?.scrollIntoView?.({ behavior: 'smooth', block: 'nearest' }) }, [messages.length, busy, lastResponse])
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
    append(id, { role: 'assistant', text: response.message })
    if (response.error) setError(chatErrorText[response.error.code] ?? 'Servizio temporaneamente non disponibile.')
    refresh()
  }
  async function send(text: string, label = text) {
    if (request.current || !ready || !text.trim() || Array.from(text).length > 8000 || conversation?.state === 'booked') return
    const controller = new AbortController()
    request.current = controller
    setBusy(true)
    setError('')
    setLastResponse(null)
    setDetailId(null)
    setDraft('')
    append(id, { role: 'user', text: label })
    try {
      const response = await conversationsApi.send(id, text, controller.signal)
      if (controller.signal.aborted) return
      if (response.id !== id) throw new ApiError(502)
      applyResponse(response)
      // GET recovers cached proposals sometimes omitted from a message response.
      if (response.error || (response.state === 'itinerary_proposed' && !response.planning_result)) await recover(controller.signal)
    } catch (failure) {
      if (controller.signal.aborted) return
      const response = failure instanceof ApiError ? decodeChatError(failure.data) : undefined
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
  const booked = conversation?.state === 'booked'
  const locked = !ready || busy || loading || booked
  const canSelect = !locked && !conversation?.requires_regeneration
    && (conversation?.state === 'itinerary_proposed' || conversation?.state === 'booking_in_progress')
  const pending = conversation?.pending_booking
  const booking = conversation?.booking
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
      {!messages.length && <div className="notice context-notice">Stato recuperato dal server. Cronologia dei messaggi non salvata: qui vedi preferenze, proposte e selezione correnti.
        {conversation.previous_question && <p>{conversation.previous_question}</p>}</div>}
      <div className="message-log" role="log" aria-label="Messaggi della sessione" aria-relevant="additions" aria-live="polite">
        {messages.map((message, index) => <article key={index} className={`chat-message ${message.role}`}><span>{message.role === 'user' ? 'Tu' : 'Travel AI'}</span><p>{message.text}</p></article>)}
        {busy && <div role="status" className="processing"><LoaderCircle className="spin" size={17} aria-hidden="true" />L’assistente sta elaborando…</div>}<div ref={end} />
      </div>
      {error && <p role="alert" className="notice error">{error}</p>}
      {problem && <p role="alert" className="notice error">{bookingProblemText[problem.code] ?? 'Selezione da verificare.'}</p>}
      {lastResponse?.questions.length ? <div className="clarification"><strong>Da chiarire</strong><ul>{lastResponse.questions.map((question, index) => <li key={index}>{question}</li>)}</ul></div> : null}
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
          onClick={() => void send(pending.confirmation_message, 'Conferma prenotazione simulata')}>Conferma prenotazione</button>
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
        <small id="composer-hint">Enter per inviare · Shift+Enter per andare a capo · {Array.from(draft).length}/8000 caratteri. Messaggi conservati solo in memoria.</small>
      </form>
    </>}
  </section>
}
