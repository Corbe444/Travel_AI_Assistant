import { ArrowUpRight, MapPin, Star, Users } from 'lucide-react'
import type { SavedProposal } from '../types/travel'
import { dateOnly, itineraryLabels, money } from '../utils/travel'

export function ItineraryCard({ proposal, position, selectable, onDetails, onSelect }: {
  proposal: SavedProposal; position: number; selectable: boolean
  onDetails: () => void; onSelect: () => void
}) {
  return <article className="itinerary-card" aria-label={`Proposta ${position}: ${proposal.destination.name}`}>
    <div className="card-top"><span>PROPOSTA {String(position).padStart(2, '0')}</span><span className="status-pill">{itineraryLabels[proposal.status]}</span></div>
    <h3><MapPin size={20} aria-hidden="true" />{proposal.destination.name}</h3>
    <p>{dateOnly(proposal.start_date)} – {dateOnly(proposal.end_date)}</p>
    <p className="card-travelers"><Users size={15} aria-hidden="true" />{proposal.travelers} viaggiatori · {proposal.days.length} attività</p>
    <div className="card-hotel"><strong>{proposal.hotel.name}</strong><span aria-label={`${proposal.hotel.stars} stelle`}><Star size={12} aria-hidden="true" /> {proposal.hotel.stars}</span></div>
    <div className="card-price"><strong>{money(proposal.costs.total)}</strong><small>totale ufficiale · residuo {money(proposal.costs.remaining_budget)}</small></div>
    <button className="text-button" aria-label={`Visualizza dettagli proposta ${position}`} onClick={onDetails}>Visualizza dettagli <ArrowUpRight size={14} aria-hidden="true" /></button>
    <button className="button primary" disabled={!selectable} onClick={onSelect} aria-label={`Seleziona itinerario ${proposal.itinerary_id}`}>Seleziona itinerario</button>
  </article>
}
