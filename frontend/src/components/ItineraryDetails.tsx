import { useEffect, useRef, useState } from 'react'
import { conversationsApi } from '../api/conversations'
import { ApiError } from '../api/client'
import type { Flight, PersistedItinerary, Trip } from '../types/travel'
import { dateOnly, itineraryLabels, localTime, money } from '../utils/travel'

function FlightDetails({ flight, title }: { flight: Flight; title: string }) {
  return <section className="detail-block"><h3>{title}</h3>
    <p><strong>{flight.departure_airport.code} → {flight.arrival_airport.code}</strong></p>
    <p>{flight.departure_airport.name}: {localTime(flight.departure_at)}<br />{flight.arrival_airport.name}: {localTime(flight.arrival_at)}</p>
    <p>{flight.passengers} passeggeri · {money(flight.price_per_passenger)} per passeggero · <strong>{money(flight.total_price)}</strong> totale</p>
  </section>
}
export function TripDetails({ trip }: { trip: Trip }) {
  return <div className="trip-details">
    <p>{dateOnly(trip.start_date)} – {dateOnly(trip.end_date)} · {trip.travelers} viaggiatori</p>
    <div className="flights-grid"><FlightDetails title="Volo di andata" flight={trip.outbound_flight} /><FlightDetails title="Volo di ritorno" flight={trip.return_flight} /></div>
    <section className="detail-block"><h3>{trip.hotel.name} · {trip.hotel.stars} stelle</h3><p>{trip.hotel.description}</p>
      <p>{trip.hotel.rooms} camere · {trip.hotel.nights.length} notti · capienza camera: {trip.hotel.room_capacity}</p>
      <ul className="night-list">{trip.hotel.nights.map(night => <li key={night.availability_id}>
        {dateOnly(night.date)} · {night.rooms} camere × {money(night.price_per_room)} · <strong>{money(night.total_price)}</strong>
      </li>)}</ul>
    </section>
    <section className="detail-block"><h3>Programma giornaliero</h3><ol className="day-list">{trip.days.map(day => <li key={day.date}>
      <span>{dateOnly(day.date)}</span><h4>{day.activity.name}</h4><p>{day.activity.description}</p>
      <p>{day.activity.category} · {day.activity.target_audience}</p><p>{localTime(day.activity.start_at)} → {localTime(day.activity.end_at)}</p>
      <p>{day.activity.participants} partecipanti · {money(day.activity.price_per_participant)} a persona · <strong>{money(day.activity.total_price)}</strong> totale</p>
    </li>)}</ol></section>
    <section className="detail-block"><h3>Riepilogo costi</h3><dl className="cost-list">
      <div><dt>Voli</dt><dd>{money(trip.costs.flights)}</dd></div><div><dt>Albergo</dt><dd>{money(trip.costs.hotels)}</dd></div>
      <div><dt>Attività</dt><dd>{money(trip.costs.activities)}</dd></div><div className="cost-total"><dt>Totale ufficiale</dt><dd>{money(trip.costs.total)}</dd></div>
    </dl></section>
    <p className="subtle-note">Orari locali con offset UTC ricevuti dal backend. Catalogo sintetico; prezzi e totali forniti dal backend.</p>
  </div>
}
export function ItineraryDetails({ id, conversationId, onClose, onObsolete }: {
  id: number; conversationId: number; onClose: () => void; onObsolete: (itineraryId: number) => void
}) {
  const [detail, setDetail] = useState<PersistedItinerary | null>(null)
  const [error, setError] = useState('')
  const [attempt, setAttempt] = useState(0)
  const heading = useRef<HTMLHeadingElement>(null)
  useEffect(() => {
    const controller = new AbortController()
    async function load() {
      setError('')
      try {
        const data = await conversationsApi.itinerary(id, controller.signal)
        if (controller.signal.aborted) return
        if (data.conversation_id !== conversationId) { setError('Dettaglio non disponibile per questa conversazione.'); return }
        setDetail(data)
        if (data.status !== 'proposed') onObsolete(id)
      } catch (failure) {
        if (!controller.signal.aborted) setError(failure instanceof ApiError && failure.status === 404 ? 'Itinerario non disponibile o non accessibile.' : 'Dettagli temporaneamente non disponibili.')
      }
    }
    heading.current?.focus()
    void load()
    return () => controller.abort()
  }, [id, conversationId, onObsolete, attempt])
  return <section className="itinerary-detail-panel" aria-labelledby="itinerary-detail-title">
    <div className="detail-heading"><h2 id="itinerary-detail-title" ref={heading} tabIndex={-1}>Dettaglio itinerario #{id}</h2><button className="text-button" onClick={onClose}>Chiudi dettagli</button></div>
    {error ? <div role="alert" className="notice error">{error}<button onClick={() => setAttempt(value => value + 1)}>Riprova dettagli</button></div> : !detail ? <p role="status">Caricamento dettagli…</p> : <>
      <h3>{detail.destination.name} · {itineraryLabels[detail.status]}</h3>
      <p className="notice">Prezzi salvati alla generazione. Descrizioni e orari dal catalogo corrente: possono differire dalla proposta originale.</p>
      <TripDetails trip={detail} />
    </>}
  </section>
}
