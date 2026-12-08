import { useEffect, useRef, useState } from 'react'
import { LoaderCircle, Pencil } from 'lucide-react'
import { useNavigate } from 'react-router'
import { bookingsApi } from '../api/bookings'
import { ApiError } from '../api/client'
import type { BookingSummary } from '../types/travel'

export function ModifyBookingButton({ booking }: { booking: BookingSummary }) {
  const navigate = useNavigate()
  const request = useRef<AbortController | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  useEffect(() => () => request.current?.abort(), [])
  async function modify() {
    if (request.current) return
    const controller = new AbortController()
    request.current = controller
    setBusy(true)
    setError('')
    try {
      const context = await bookingsApi.modify(booking.booking_id, booking.itinerary.itinerary_id, controller.signal)
      if (controller.signal.aborted) return
      if (context.id !== booking.itinerary.conversation_id || context.modification?.booking_id !== booking.booking_id) throw new ApiError(502)
      navigate(`/chat/${context.id}`)
    } catch (failure) {
      if (!controller.signal.aborted) setError(failure instanceof ApiError && failure.status === 409
        ? 'Modifica non disponibile: il viaggio è iniziato oppure la prenotazione è cambiata. Aggiorna i dettagli.'
        : 'Avvio non verificato. Apri la conversazione associata per recuperare lo stato oppure riprova. La prenotazione resta valida.')
    } finally {
      if (!controller.signal.aborted) { request.current = null; setBusy(false) }
    }
  }
  return <div className="modify-booking-action"><button className="button secondary" disabled={busy}
    aria-label={`Modifica prenotazione #${booking.booking_id}`} onClick={() => void modify()}>
    {busy ? <LoaderCircle size={16} className="spin" aria-hidden="true" /> : <Pencil size={16} aria-hidden="true" />}
    {busy ? 'Avvio modifica…' : 'Modifica prenotazione'}</button>
    {error && <p className="notice error" role="alert">{error}</p>}</div>
}
