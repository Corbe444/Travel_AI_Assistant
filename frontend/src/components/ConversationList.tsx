import { Plus, CheckCircle2 } from 'lucide-react'
import { NavLink } from 'react-router'
import { useConversations } from '../hooks/useConversations'
import { stateLabels } from '../utils/travel'

export function ConversationList({ onNavigate }: { onNavigate: () => void }) {
  const store = useConversations()
  return <section className="conversation-space" aria-label="Conversazioni">
    <div className="section-label">CONVERSAZIONI</div>
    <button className="button secondary new-conversation" disabled={store.creating} onClick={() => { void store.create(); onNavigate() }}>
      <Plus size={16} aria-hidden="true" />{store.creating ? 'Creazione…' : 'Nuova conversazione'}
    </button>
    {store.loading && <p role="status">Caricamento conversazioni…</p>}
    {store.listError ? <div role="alert"><p>{store.listError}</p><button className="text-button" onClick={store.refresh}>Aggiorna elenco</button></div>
      : <><nav aria-label="Elenco conversazioni" aria-busy={store.loading}>
        {[...store.items].sort((a, b) => Date.parse(b.updated_at) - Date.parse(a.updated_at) || b.id - a.id).map(item =>
          <NavLink key={item.id} to={`/chat/${item.id}`} onClick={onNavigate}>
            <span>Conversazione #{item.id}</span><small>{stateLabels[item.state]}
              {item.state === 'booked' && <CheckCircle2 size={12} aria-hidden="true" />}</small>
          </NavLink>)}
      </nav>
      {!store.loading && store.total === 0 && <p>Nessuna conversazione. Comincia un nuovo viaggio.</p>}
      {store.total > 20 && <div className="pagination" aria-label="Pagine conversazioni">
        <button className="icon-button" aria-label="Conversazioni precedenti" disabled={store.loading || store.offset === 0} onClick={() => store.page(Math.max(0, store.offset - 20))}>←</button>
        <span>{Math.floor(store.offset / 20) + 1} / {Math.ceil(store.total / 20)}</span>
        <button className="icon-button" aria-label="Conversazioni successive" disabled={store.loading || store.offset + 20 >= store.total} onClick={() => store.page(store.offset + 20)}>→</button>
      </div>}
      <button className="text-button" onClick={store.refresh} disabled={store.loading}>Aggiorna elenco</button></>}
  </section>
}
