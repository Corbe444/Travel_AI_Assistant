import { Outlet } from 'react-router'
import { ArrowUpRight, Sparkles } from 'lucide-react'
import { Brand } from '../components/Brand'
import { TravelArtwork } from '../components/TravelArtwork'

export function AuthLayout() {
  return <div className="auth-layout">
    <a className="skip-link" href="#auth-main">Vai al contenuto</a>
    <div className="auth-left">
      <header className="auth-header"><Brand to="/login" /><span className="edition-label">UN MONDO DI POSSIBILITÀ</span></header>
      <main id="auth-main" className="auth-main"><Outlet /></main>
      <footer className="auth-footer"><span>Travel AI Assistant</span><span>Il viaggio è solo l’inizio <ArrowUpRight size={13} aria-hidden="true" /></span></footer>
    </div>
    <aside className="auth-story" aria-label="Ispirazione di viaggio">
      <div className="story-top"><span><Sparkles size={15} aria-hidden="true" /> UNA NUOVA PROSPETTIVA</span><span>01 — ∞</span></div>
      <TravelArtwork />
      <div className="story-caption"><span className="story-rule" /><h2>Meno confini.<br />Più possibilità.</h2>
        <p>Un’idea, una curiosità, una nuova direzione.<br />Ogni grande viaggio comincia così.</p>
      </div>
      <span className="story-footer">PENSATO PER CHI HA VOGLIA DI PARTIRE</span>
    </aside>
  </div>
}
