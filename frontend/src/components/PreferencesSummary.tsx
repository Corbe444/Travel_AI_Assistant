import type { ConversationDetail } from '../types/travel'
import { countryName, fieldLabels, money } from '../utils/travel'

export function PreferencesSummary({ conversation }: { conversation: ConversationDetail }) {
  const p = conversation.preferences
  const month = p.month ? new Intl.DateTimeFormat('it-IT', { month: 'long', timeZone: 'UTC' }).format(new Date(Date.UTC(2024, p.month - 1, 1))) : 'Mese da definire'
  return <section className="preferences-summary" aria-label="Preferenze raccolte">
    <div className="section-label">IL TUO VIAGGIO <span>{conversation.state === 'booked' ? 'VIAGGIO CONFERMATO' : 'MODIFICA TRAMITE CHAT'}</span></div>
    <dl className="preferences-grid">
      <div><dt>Paese</dt><dd>{countryName(p.country)}</dd></div>
      <div><dt>Quando</dt><dd>{month} · {p.year ?? 'anno da definire'}{conversation.year_inferred && <small>Anno dedotto: puoi correggerlo in chat</small>}</dd></div>
      <div><dt>Partenza</dt><dd>{p.departure_airport ?? 'Da definire'}</dd></div>
      <div><dt>Durata</dt><dd>{p.duration_days ? `${p.duration_days} giorni` : 'Da definire'}</dd></div>
      <div><dt>Viaggiatori</dt><dd>{p.travelers ?? 'Da definire'}</dd></div>
      <div><dt>Budget</dt><dd>{p.budget_amount ? money(p.budget_amount) : 'Da definire'}
        {p.budget_amount && <small>{p.budget_unit === 'total' ? 'Complessivo' : p.budget_unit === 'per_person' ? 'Per persona' : 'Tipo da chiarire'}</small>}</dd></div>
      <div className="preferences-wide"><dt>Attività</dt><dd>{p.activity_preferences.length ? p.activity_preferences.join(', ') : conversation.activity_preferences_known ? 'Nessuna preferenza specifica' : 'Da definire'}</dd></div>
      {p.text_preferences.length > 0 && <div className="preferences-wide"><dt>Altre preferenze</dt><dd>{p.text_preferences.join(' · ')}</dd></div>}
    </dl>
    {conversation.missing_fields.length > 0 && <p className="subtle-note">Da raccogliere: {conversation.missing_fields.map(field => fieldLabels[field]).join(', ')}.</p>}
    {conversation.unresolved_fields.length > 0 && <p className="clarification">Da chiarire: {conversation.unresolved_fields.map(field => fieldLabels[field]).join(', ')}.</p>}
  </section>
}
