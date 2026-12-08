import { ArrowUpRight, CheckCircle2, MapPin, Users } from 'lucide-react'
import { Link } from 'react-router'
import type { BookingSummary } from '../types/travel'
import { countryName, dateOnly, localTime, money } from '../utils/travel'
import { ModifyBookingButton } from './ModifyBookingButton'

export function BookingCard({ booking, offset }: { booking: BookingSummary; offset: number }) {
  const trip = booking.itinerary
  return <article className="booking-card" aria-label={`Prenotazione #${booking.booking_id}: ${trip.destination.name}`}>
    <div className="card-top"><span>PRENOTAZIONE #{booking.booking_id}</span><span className="status-pill"><CheckCircle2 size={12} aria-hidden="true" /> Confermata</span></div>
    <h2><MapPin size={20} aria-hidden="true" />{trip.destination.name}</h2>
    <p className="booking-country">{countryName(trip.destination.country)}</p>
    <p>{dateOnly(trip.start_date)} – {dateOnly(trip.end_date)}</p>
    <p className="card-travelers"><Users size={15} aria-hidden="true" />{trip.travelers} viaggiatori</p>
    <div className="booking-price"><span>Prezzo complessivo confermato</span><strong>{money(trip.total_price)}</strong></div>
    <p className="booking-created">Creata il {localTime(booking.created_at)}</p>
    <span className="simulated-label">Prenotazione simulata · nessun pagamento reale</span>
    <Link className="button secondary" to={`/bookings/${booking.booking_id}`} state={{ bookingsOffset: offset }} aria-label={`Visualizza prenotazione #${booking.booking_id}`}>
      Visualizza dettagli <ArrowUpRight size={16} aria-hidden="true" />
    </Link>
    <ModifyBookingButton booking={booking} />
  </article>
}
