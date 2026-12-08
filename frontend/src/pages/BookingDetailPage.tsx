import { useEffect, useRef, useState } from 'react'
import { ArrowLeft, CheckCircle2, LoaderCircle, MessageSquare } from 'lucide-react'
import { Link, useLocation, useParams } from 'react-router'
import { bookingsApi } from '../api/bookings'
import { ApiError } from '../api/client'
import { TripDetails } from '../components/ItineraryDetails'
import { ModifyBookingButton } from '../components/ModifyBookingButton'
import type { BookingDetail } from '../types/travel'
import { bookingError, bookingId, bookingsOffset } from '../utils/bookings'
import { localTime, money } from '../utils/travel'

function BookingDetailView({ id, back }: { id: number | null; back: string }) {
  const [booking, setBooking] = useState<BookingDetail | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(id !== null)
  const [attempt, setAttempt] = useState(0)
  const heading = useRef<HTMLHeadingElement>(null)
  useEffect(() => {
    const controller = new AbortController()
    async function load() {
      if (id === null) return
      setLoading(true)
      setBooking(null)
      setError('')
      try {
        const data = await bookingsApi.get(id, controller.signal)
        if (controller.signal.aborted) return
        if (data.booking_id !== id) throw new ApiError(502)
        setBooking(data)
      } catch (failure) { if (!controller.signal.aborted) setError(bookingError(failure, true)) }
      finally { if (!controller.signal.aborted) setLoading(false) }
    }
    heading.current?.focus()
    void load()
    return () => controller.abort()
  }, [id, attempt])
  const conversationId = booking ? bookingId(String(booking.itinerary.conversation_id)) : null
  return <section className="bookings-page booking-detail-page" aria-labelledby="booking-detail-heading">
    <Link className="back-link" to={back}><ArrowLeft size={16} aria-hidden="true" />Torna alle prenotazioni</Link>
    <div className="eyebrow"><span /> IL VIAGGIO CHE HAI SCELTO</div>
    <h1 id="booking-detail-heading" ref={heading} tabIndex={-1}>{id === null ? 'Prenotazione non valida' : `Prenotazione #${id}`}</h1>
    {id === null && <p role="alert" className="notice error">L’identificativo deve essere un numero intero positivo valido. Torna alla dashboard per scegliere una prenotazione.</p>}
    {loading && <div role="status" className="bookings-loading"><LoaderCircle size={23} className="spin" aria-hidden="true" />Recupero dettaglio prenotazione…</div>}
    {error && <div role="alert" className="notice error">{error}<button className="text-button" onClick={() => setAttempt(value => value + 1)}>Riprova dettaglio</button></div>}
    {booking && <>
      <div className="booking-detail-summary"><div><span className="status-pill"><CheckCircle2 size={13} aria-hidden="true" />Confermata</span>
        <h2>{booking.itinerary.destination.name}</h2><p>Creata il {localTime(booking.created_at)}</p></div>
        <div className="booking-price"><span>Prezzo complessivo confermato</span><strong>{money(booking.itinerary.total_price)}</strong></div></div>
      <p className="notice">Prenotazione simulata. Nessun pagamento o acquisto reale. Prezzi storici conservati; descrizioni e orari dal catalogo corrente.</p>
      <div className="booking-trip"><TripDetails trip={booking.itinerary} /></div>
      <ModifyBookingButton booking={booking} />
      <div className="booking-detail-links"><Link className="button secondary" to={back}><ArrowLeft size={16} aria-hidden="true" />Torna alla dashboard</Link>
        {conversationId !== null && <Link className="button primary" to={`/chat/${conversationId}`}><MessageSquare size={16} aria-hidden="true" />Apri conversazione associata</Link>}</div>
    </>}
  </section>
}

export function BookingDetailPage() {
  const { bookingId: parameter } = useParams()
  const { state } = useLocation()
  const offset = bookingsOffset(state !== null && typeof state === 'object' && 'bookingsOffset' in state ? String(state.bookingsOffset) : null)
  return <BookingDetailView key={parameter} id={bookingId(parameter)} back={offset ? `/bookings?offset=${offset}` : '/bookings'} />
}
