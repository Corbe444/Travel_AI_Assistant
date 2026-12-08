import type { ChatResponse, ConversationDetail, PersistedItinerary, SavedProposal } from '../types/travel'

export const proposal: SavedProposal = {
  itinerary_id: 1005, status: 'proposed', destination: { city_id: 1, name: 'Roma', country: 'IT', timezone: 'Europe/Rome' },
  start_date: '2027-03-10', end_date: '2027-03-12', travelers: 2, total_budget: '1000.00',
  outbound_flight: { flight_id: 1, departure_airport: { airport_id: 1, city_id: 2, name: 'Milano Malpensa', code: 'MXP' },
    arrival_airport: { airport_id: 2, city_id: 1, name: 'Roma Fiumicino', code: 'FCO' },
    departure_at: '2027-03-10T09:00:00+01:00', arrival_at: '2027-03-10T10:00:00+01:00', passengers: 2, price_per_passenger: '50.00', total_price: '100.00' },
  return_flight: { flight_id: 2, departure_airport: { airport_id: 2, city_id: 1, name: 'Roma Fiumicino', code: 'FCO' },
    arrival_airport: { airport_id: 1, city_id: 2, name: 'Milano Malpensa', code: 'MXP' },
    departure_at: '2027-03-12T18:00:00+01:00', arrival_at: '2027-03-12T19:00:00+01:00', passengers: 2, price_per_passenger: '50.00', total_price: '100.00' },
  hotel: { hotel_id: 1, name: 'Hotel Centro', description: 'Un soggiorno nel centro storico.', stars: 4, room_capacity: 2, rooms: 1,
    nights: [{ availability_id: 1, date: '2027-03-10', price_per_room: '100.00', rooms: 1, total_price: '100.00' },
      { availability_id: 2, date: '2027-03-11', price_per_room: '100.00', rooms: 1, total_price: '100.00' }] },
  days: [{ date: '2027-03-11', activity: { availability_id: 3, activity_id: 1, name: 'Visita al museo', description: 'Arte e storia.',
    category: 'culture', target_audience: 'Tutti', start_at: '2027-03-11T11:00:00+01:00', end_at: '2027-03-11T13:00:00+01:00',
    participants: 2, price_per_participant: '20.00', total_price: '40.00' } }],
  costs: { flights: '200.00', hotels: '200.00', activities: '40.00', total: '440.00', remaining_budget: '560.00' },
  relevant_activity_days: 1, activity_variety: 1, relevance_score: '0', repetition_penalty: '0',
}
export const persisted: PersistedItinerary = { ...proposal, conversation_id: 1, total_price: '440.00', prices_are_snapshots: true, catalog_information_is_current: true }
export function conversation(id = 1, changes: Partial<ConversationDetail> = {}): ConversationDetail {
  return { id, state: 'collecting_requirements', created_at: '2026-12-07T10:00:00Z', updated_at: '2026-12-07T10:00:00Z',
    preferences: { country: null, month: null, year: null, departure_airport: null, duration_days: null, travelers: null,
      budget_amount: null, budget_unit: null, activity_preferences: [], text_preferences: [] }, activity_preferences_known: false,
    year_inferred: false, missing_fields: ['country', 'month'], unresolved_fields: [], previous_question: 'Dove vuoi andare?',
    planning_result: null, requires_regeneration: false, pending_booking: null, booking: null, ...changes }
}
export function proposed(changes: Partial<ConversationDetail> = {}): ConversationDetail {
  return conversation(1, { state: 'itinerary_proposed', missing_fields: [], previous_question: null,
    planning_result: { itineraries: [proposal], issues: [], synthetic_catalog: true }, ...changes })
}
export function pending(): ConversationDetail {
  return proposed({ state: 'booking_in_progress', pending_booking: { itinerary_id: 1005, proposal, simulated: true,
    confirmation_message: "Confermo la prenotazione dell'itinerario 1005, codice abcdef123456." } })
}
export function booked(): ConversationDetail {
  return conversation(1, { state: 'booked', missing_fields: [], booking: { booking_id: 88, status: 'confirmed',
    created_at: '2026-12-07T12:00:00Z', itinerary: { ...persisted, status: 'booked' }, simulated: true } })
}
export function modifying(selected = false): ConversationDetail {
  const original = booked().booking!
  const alternative = { ...proposal, itinerary_id: 2006, destination: { ...proposal.destination, name: 'Firenze' },
    costs: { ...proposal.costs, total: '500.00', remaining_budget: '500.00' } }
  return proposed({ state: selected ? 'booking_in_progress' : 'itinerary_proposed', booking: original,
    planning_result: { itineraries: [alternative], issues: [], synthetic_catalog: true },
    modification: { modification_id: 'aabbcc112233', booking_id: 88, original_itinerary: original.itinerary,
      original_total: '440.00', proposed_total: selected ? '500.00' : null, price_difference: selected ? '60.00' : null },
    pending_booking: selected ? { itinerary_id: 2006, proposal: alternative, simulated: true,
      confirmation_message: 'Confermo la modifica aabbcc112233 della prenotazione 88, da itinerario 1005 a 2006, codice 123456abcdef.' } : null })
}
export function reply(context: ConversationDetail, changes: Partial<ChatResponse> = {}): ChatResponse {
  return { ...context, message: 'Ecco il tuo viaggio.', questions: [], reused_result: false, presentation_fallback: false,
    error: null, booking_problem: null, messages: [], ...changes }
}
