import { ArrowUpRight, Compass, MessageSquare, Sparkles } from 'lucide-react'
import { Link, useParams } from 'react-router'
import { useAuth } from '../hooks/useAuth'
import { useConversations } from '../hooks/useConversations'
import { ConversationChat } from '../components/ConversationChat'

export function ChatPage() {
  const { user } = useAuth()
  const { conversationId } = useParams()
  const { create, creating } = useConversations()
  if (conversationId !== undefined) {
    const id = Number(conversationId)
    return /^[1-9]\d*$/.test(conversationId) && id <= 2_147_483_647
      ? <ConversationChat key={id} id={id} />
      : <section><h1>Conversazione non valida</h1><p>Seleziona una conversazione dalla sidebar o creane una nuova.</p></section>
  }
  return <section className="placeholder-page">
    <div className="eyebrow"><span /> IL VIAGGIO COMINCIA QUI</div>
    <h1>Ciao, {user?.name.split(' ')[0]}.<br />Dove ti porterà la curiosità?</h1>
    <p className="page-intro">Racconta le tue idee. Costruiamo insieme un viaggio che ti somiglia.</p>
    <div className="welcome-canvas"><div className="compass-orbit"><span /><Compass size={64} strokeWidth={1} aria-hidden="true" /></div>
      <div className="canvas-caption"><span className="coming-soon"><Sparkles size={13} aria-hidden="true" /> IL TUO PROSSIMO VIAGGIO</span>
        <h2>Una conversazione.<br />Infinite direzioni.</h2><p>Preferenze, proposte e una prenotazione simulata.<br />Si parte dalle tue parole.</p>
        <button className="button primary" disabled={creating} onClick={() => void create()}>Inizia una conversazione</button>
      </div><span className="canvas-coordinate" aria-hidden="true">N 45° 27′ &nbsp; E 09° 11′</span>
    </div>
    <div className="starter-suggestions"><h2>Qualche idea da raccontare</h2><p>“Vorrei un viaggio culturale in Italia.”</p><p>“Cerco una vacanza tra natura e gastronomia.”</p></div>
    <div className="page-bottom-note"><MessageSquare size={17} aria-hidden="true" /><span>Catalogo sintetico. Stato salvato; messaggi solo in memoria.</span>
      <Link to="/bookings">Le mie prenotazioni <ArrowUpRight size={15} aria-hidden="true" /></Link>
    </div>
  </section>
}
