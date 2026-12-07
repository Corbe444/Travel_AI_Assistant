import { ArrowUpRight, Compass, MessageSquare, Sparkles } from 'lucide-react'
import { Link } from 'react-router'
import { useAuth } from '../hooks/useAuth'

export function ChatPage() {
  const { user } = useAuth()
  return <section className="placeholder-page">
    <div className="eyebrow"><span /> IL VIAGGIO COMINCIA QUI</div>
    <h1>Ciao, {user?.name.split(' ')[0]}.<br />Dove ti porterà la curiosità?</h1>
    <p className="page-intro">Questo è il tuo spazio personale. Presto potrai raccontare le tue idee<br className="desktop-break" /> e costruire un viaggio che ti somiglia.</p>
    <div className="welcome-canvas"><div className="compass-orbit"><span /><Compass size={64} strokeWidth={1} aria-hidden="true" /></div>
      <div className="canvas-caption"><span className="coming-soon"><Sparkles size={13} aria-hidden="true" /> PROSSIMAMENTE</span>
        <h2>Una conversazione.<br />Infinite direzioni.</h2><p>La chat di viaggio sarà disponibile nella prossima fase.<br />Il tuo account è pronto, manca solo la prossima partenza.</p>
      </div><span className="canvas-coordinate" aria-hidden="true">N 45° 27′ &nbsp; E 09° 11′</span>
    </div>
    <div className="page-bottom-note"><MessageSquare size={17} aria-hidden="true" /><span>Le tue future conversazioni avranno un posto qui.</span>
      <Link to="/bookings">Le mie prenotazioni <ArrowUpRight size={15} aria-hidden="true" /></Link>
    </div>
  </section>
}
