// Public contracts from schemas/{chat,conversation,itinerary,persisted_itinerary,booking}.py.
// Decimal values stay strings; the browser never computes official totals.
export type Decimal = string
export type ConversationStatus = 'collecting_requirements' | 'generating_itinerary' | 'itinerary_proposed' | 'booking_in_progress' | 'booked'
export type ItineraryStatus = 'proposed' | 'superseded' | 'unavailable' | 'booked'
export interface Preferences {
  country: string | null; month: number | null; year: number | null
  departure_airport: string | null; duration_days: number | null; travelers: number | null
  budget_amount: Decimal | null; budget_unit: 'total' | 'per_person' | null
  activity_preferences: string[]; text_preferences: string[]
}
export type PreferenceField = keyof Preferences
export interface Destination { city_id: number; name: string; country: string; timezone: string }
export interface Airport { airport_id: number; city_id: number; name: string; code: string }
export interface Flight {
  flight_id: number; departure_airport: Airport; arrival_airport: Airport
  departure_at: string; arrival_at: string; passengers: number
  price_per_passenger: Decimal; total_price: Decimal
}
export interface Night { availability_id: number; date: string; price_per_room: Decimal; rooms: number; total_price: Decimal }
export interface Hotel { hotel_id: number; name: string; description: string; stars: number; room_capacity: number; rooms: number; nights: Night[] }
export interface Activity {
  availability_id: number; activity_id: number; name: string; description: string; category: string
  target_audience: string; start_at: string; end_at: string; participants: number
  price_per_participant: Decimal; total_price: Decimal
}
export interface Day { date: string; activity: Activity }
export interface Costs { flights: Decimal; hotels: Decimal; activities: Decimal; total: Decimal }
export interface Trip {
  destination: Destination; start_date: string; end_date: string; travelers: number
  outbound_flight: Flight; return_flight: Flight; hotel: Hotel; days: Day[]; costs: Costs
}
export interface Proposal extends Trip {
  total_budget: Decimal; costs: Costs & { remaining_budget: Decimal }
  relevant_activity_days: number; activity_variety: number; relevance_score: Decimal; repetition_penalty: Decimal
}
export interface SavedProposal extends Proposal { itinerary_id: number; status: 'proposed' }
export interface ItinerarySummary {
  itinerary_id: number; conversation_id: number; status: ItineraryStatus; total_price: Decimal
  destination: Destination; start_date: string; end_date: string; travelers: number
}
export interface PersistedItinerary extends Trip, ItinerarySummary {
  prices_are_snapshots: true; catalog_information_is_current: true
}
export interface PlanningIssue {
  code: 'unknown_country' | 'unknown_airport' | 'invalid_categories' | 'timezone_unavailable' | 'no_destinations'
    | 'flights_unavailable' | 'hotels_unavailable' | 'activities_unavailable' | 'budget_insufficient' | 'search_limit_reached'
  message: string
}
export interface PlanningResult { itineraries: SavedProposal[]; issues: PlanningIssue[]; synthetic_catalog: boolean }
export interface BookingPreview { itinerary_id: number; proposal: Proposal; confirmation_message: string; simulated: true }
export interface BookingSummary { booking_id: number; status: 'confirmed'; created_at: string; itinerary: ItinerarySummary; simulated: true }
export interface BookingDetail extends BookingSummary { itinerary: PersistedItinerary }
export interface BookingModification {
  modification_id: string; booking_id: number; original_itinerary: PersistedItinerary
  original_total: Decimal; proposed_total: Decimal | null; price_difference: Decimal | null
}
export interface BookingPage { items: BookingSummary[]; total: number; limit: number; offset: number }
export interface BookingProblem {
  code: 'selection_required' | 'confirmation_required' | 'proposal_changed' | 'price_changed' | 'resources_unavailable' | 'departure_passed' | 'already_booked'
  message: string
}
export interface ChatError {
  code: 'not_configured' | 'timeout' | 'rate_limit' | 'provider_error' | 'invalid_response' | 'planning_error' | 'invalid_message'
  message: string
}
export interface ConversationSummary { id: number; state: ConversationStatus; created_at: string; updated_at: string }
export interface ConversationDetail extends ConversationSummary {
  preferences: Preferences; activity_preferences_known: boolean; year_inferred: boolean
  missing_fields: PreferenceField[]; unresolved_fields: PreferenceField[]; previous_question: string | null
  planning_result: PlanningResult | null; requires_regeneration: boolean
  pending_booking: BookingPreview | null; booking: BookingDetail | null
  modification?: BookingModification | null
}
export interface ChatResponse extends ConversationDetail {
  messages: PersistedMessage[]
  message: string; questions: string[]; reused_result: boolean; presentation_fallback: boolean
  error: ChatError | null; booking_problem: BookingProblem | null
}
export interface ConversationPage { items: ConversationSummary[]; total: number; limit: number; offset: number }
export interface PersistedMessage { id: number; conversation_id: number; role: 'user' | 'assistant'; content: string; created_at: string }
export interface MessagePage { items: PersistedMessage[]; limit: number; next_before_id: number | null }
export interface ImageAnalysis {
  conversation_id: number; conversation_updated_at: string; description: string
  activity_categories: string[]; qualitative_preferences: string[]; uncertainties: string[]; travel_relevant: boolean
}
