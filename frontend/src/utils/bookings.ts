import { ApiError } from '../api/client'
import { BOOKINGS_PAGE_SIZE } from '../api/bookings'

export function bookingId(value: string | undefined): number | null {
  return value && /^[1-9]\d*$/.test(value) && Number(value) <= 2_147_483_647 ? Number(value) : null
}
export function bookingsOffset(value: string | null): number {
  const offset = Number(value)
  return Number.isInteger(offset) && offset >= 0 && offset <= 1_000_000 && offset % BOOKINGS_PAGE_SIZE === 0 ? offset : 0
}
export function bookingError(error: unknown, detail = false): string {
  if (error instanceof ApiError) {
    if (error.status === 401) return 'La sessione è scaduta. Accedi di nuovo.'
    if (error.status === 404) return detail ? 'Prenotazione non trovata o non accessibile.' : 'Elenco prenotazioni non disponibile.'
    if (error.status === 422) return 'Richiesta non valida. Controlla l’indirizzo o torna alla dashboard.'
    if (error.timedOut) return 'Il recupero delle prenotazioni ha impiegato troppo tempo. Riprova.'
    if (error.status === 0) return 'Connessione non riuscita. Controlla la rete e riprova.'
  }
  return 'Prenotazioni temporaneamente non disponibili. Riprova tra poco.'
}
