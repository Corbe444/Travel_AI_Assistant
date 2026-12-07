import { ArrowLeft, Ticket } from 'lucide-react'
import { Link } from 'react-router'

export function BookingsPage() {
  return <section className="placeholder-page">
    <div className="eyebrow"><span /> I TUOI VIAGGI, IN UN SOLO POSTO</div>
    <h1>Le mie prenotazioni.</h1>
    <p className="page-intro">Uno spazio per ritrovare le tue prossime partenze.</p>
    <div className="bookings-placeholder"><div className="ticket-illustration"><Ticket size={55} strokeWidth={1.2} aria-hidden="true" /></div>
      <span className="coming-soon">PROSSIMAMENTE</span><h2>Il prossimo capitolo ti aspetta.</h2>
      <p>La visualizzazione delle prenotazioni sarà disponibile<br className="desktop-break" /> in una prossima fase. Per ora, accomodati nel tuo spazio.</p>
      <Link className="button secondary" to="/chat"><ArrowLeft size={17} aria-hidden="true" /> Torna alla chat</Link>
    </div>
    <p className="subtle-note">Questa anteprima non recupera o modifica prenotazioni.</p>
  </section>
}
