import type { BookingProblem, ChatError, ConversationStatus, ItineraryStatus, PreferenceField } from '../types/travel'

export const fieldLabels: Record<PreferenceField, string> = {
  country: 'Paese', month: 'Mese', year: 'Anno', departure_airport: 'Aeroporto', duration_days: 'Durata',
  travelers: 'Viaggiatori', budget_amount: 'Budget', budget_unit: 'Tipo di budget',
  activity_preferences: 'Attività', text_preferences: 'Altre preferenze',
}
export const stateLabels: Record<ConversationStatus, string> = {
  collecting_requirements: 'Preferenze in raccolta', generating_itinerary: 'Generazione in corso',
  itinerary_proposed: 'Proposte disponibili', booking_in_progress: 'Conferma da completare', booked: 'Prenotazione confermata',
}
export const itineraryLabels: Record<ItineraryStatus, string> = {
  proposed: 'Proposta', superseded: 'Superato', unavailable: 'Non disponibile', booked: 'Prenotato',
}
export function money(value: string) {
  return new Intl.NumberFormat('it-IT', { style: 'currency', currency: 'EUR' }).format(Number(value))
}
export function dateOnly(value: string) {
  return new Intl.DateTimeFormat('it-IT', { day: 'numeric', month: 'short', year: 'numeric', timeZone: 'UTC' }).format(new Date(`${value}T12:00:00Z`))
}
// Preserve the local wall clock and offset supplied by the backend, including flights
// whose airports belong to different zones. Never reinterpret them in the browser zone.
export function localTime(value: string) {
  const match = /^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2})(?::[\d.]+)?(Z|[+-]\d{2}:\d{2})$/.exec(value)
  return match ? `${dateOnly(match[1]!)} · ${match[2]} (UTC${match[3] === 'Z' ? '+00:00' : match[3]})` : 'Orario non disponibile'
}
export function countryName(code: string | null) {
  if (!code) return 'Da definire'
  try { return new Intl.DisplayNames(['it'], { type: 'region' }).of(code) ?? code } catch { return code }
}
export const bookingProblemText: Record<BookingProblem['code'], string> = {
  price_changed: 'Il prezzo è cambiato. Servono nuove proposte prima di prenotare.',
  resources_unavailable: 'Una risorsa non è più disponibile. Richiedi nuovi itinerari.',
  departure_passed: 'La partenza è già trascorsa. Modifica le date e genera nuove proposte.',
  proposal_changed: 'La proposta è cambiata. Richiedi nuovi itinerari.',
  selection_required: 'Seleziona prima un itinerario valido.', confirmation_required: 'Controlla il riepilogo e conferma esplicitamente.',
  already_booked: 'Questa conversazione ha già una prenotazione. Crea una nuova conversazione per un altro viaggio.',
}
export const chatErrorText: Record<ChatError['code'], string> = {
  not_configured: 'Assistente temporaneamente non disponibile.', timeout: 'L’assistente non ha risposto in tempo.',
  rate_limit: 'Assistente occupato. Riprova tra poco.', provider_error: 'Il servizio conversazionale non è disponibile.',
  invalid_response: 'Risposta dell’assistente non valida. Riprova tra poco.', planning_error: 'Generazione non disponibile. Riprova tra poco.',
  invalid_message: 'Controlla il messaggio e riprova.',
}
