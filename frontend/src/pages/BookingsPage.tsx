import { useEffect, useRef, useState } from 'react'
import { ArrowLeft, ArrowRight, LoaderCircle, RefreshCw, Ticket } from 'lucide-react'
import { Link, useSearchParams } from 'react-router'
import { bookingsApi, BOOKINGS_PAGE_SIZE } from '../api/bookings'
import { BookingCard } from '../components/BookingCard'
import type { BookingPage } from '../types/travel'
import { bookingError, bookingsOffset } from '../utils/bookings'

function BookingsList({ offset }: { offset: number }) {
  const [, setSearchParams] = useSearchParams()
  const [data, setData] = useState<BookingPage | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [attempt, setAttempt] = useState(0)
  const heading = useRef<HTMLHeadingElement>(null)
  useEffect(() => {
    const controller = new AbortController()
    async function load() {
      setLoading(true)
      setData(null)
      setError('')
      try {
        const page = await bookingsApi.list(offset, controller.signal)
        if (controller.signal.aborted) return
        if (offset > 0 && !page.items.length && offset >= page.total) {
          setSearchParams({}, { replace: true }); return
        }
        setData(page)
      } catch (failure) { if (!controller.signal.aborted) setError(bookingError(failure)) }
      finally { if (!controller.signal.aborted) setLoading(false) }
    }
    heading.current?.focus()
    void load()
    return () => controller.abort()
  }, [offset, attempt, setSearchParams])
  function page(next: number) { setSearchParams(next ? { offset: String(next) } : {}) }
  return <section className="bookings-page" aria-labelledby="bookings-heading">
    <div className="eyebrow"><span /> I TUOI VIAGGI, IN UN SOLO POSTO</div>
    <header className="bookings-heading"><div><h1 id="bookings-heading" ref={heading} tabIndex={-1}>Le mie prenotazioni.</h1>
      <p className="page-intro">Le partenze che hai confermato, pronte da ritrovare.</p></div>
      <button className="button secondary" disabled={loading} onClick={() => setAttempt(value => value + 1)}><RefreshCw size={16} aria-hidden="true" /> Aggiorna prenotazioni</button>
    </header>
    <p className="notice">Tutte le prenotazioni sono simulate. Nessun pagamento o acquisto reale.</p>
    {loading && <div role="status" className="bookings-loading"><LoaderCircle size={23} className="spin" aria-hidden="true" />Recupero prenotazioni…</div>}
    {error && <div role="alert" className="notice error">{error}<button className="text-button" onClick={() => setAttempt(value => value + 1)}>Riprova prenotazioni</button></div>}
    {data && <>
      <p className="bookings-count">{data.total} prenotazioni nel tuo account{data.total > 0 && <span> · Visualizzate {data.offset + 1}–{data.offset + data.items.length}</span>}</p>
      {data.total === 0 ? <div className="bookings-empty"><div className="ticket-illustration"><Ticket size={48} strokeWidth={1.2} aria-hidden="true" /></div>
        <h2>Il prossimo viaggio comincia da qui.</h2><p>Non hai ancora prenotazioni. Racconta all’assistente dove vorresti andare.</p>
        <Link className="button primary" to="/chat">Inizia una conversazione</Link>
      </div> : <div className="booking-grid" aria-label="Prenotazioni confermate">{data.items.map(booking => <BookingCard key={booking.booking_id} booking={booking} offset={data.offset} />)}</div>}
      {data.total > data.limit && <nav className="booking-pagination" aria-label="Pagine prenotazioni">
        <button className="button secondary" disabled={offset === 0} onClick={() => page(Math.max(0, offset - BOOKINGS_PAGE_SIZE))}><ArrowLeft size={16} aria-hidden="true" />Precedenti</button>
        <span>Pagina {Math.floor(data.offset / data.limit) + 1} di {Math.ceil(data.total / data.limit)}</span>
        <button className="button secondary" disabled={offset + data.limit >= data.total || offset + data.limit > 1_000_000} onClick={() => page(offset + data.limit)}>Successive<ArrowRight size={16} aria-hidden="true" /></button>
      </nav>}
    </>}
    <div className="page-bottom-note"><Link to="/chat"><ArrowLeft size={15} aria-hidden="true" /> Torna alla chat</Link></div>
  </section>
}

export function BookingsPage() {
  const [params] = useSearchParams()
  const offset = bookingsOffset(params.get('offset'))
  return <BookingsList key={offset} offset={offset} />
}
