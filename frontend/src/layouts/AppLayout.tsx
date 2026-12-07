import { useEffect, useRef, useState } from 'react'
import { NavLink, Outlet, useLocation } from 'react-router'
import { ArrowUpRight, Compass, LogOut, Menu, MessageSquare, Ticket, X } from 'lucide-react'
import { Brand } from '../components/Brand'
import { useAuth } from '../hooks/useAuth'
import { ConversationList } from '../components/ConversationList'
import { useConversations } from '../hooks/useConversations'

export function AppLayout() {
  const { user, logout } = useAuth()
  const { createError } = useConversations()
  const [open, setOpen] = useState(false)
  const location = useLocation()
  const main = useRef<HTMLElement>(null)
  const menu = useRef<HTMLButtonElement>(null)
  useEffect(() => {
    document.title = `${location.pathname.startsWith('/bookings/') ? 'Dettaglio prenotazione' : location.pathname === '/bookings' ? 'Le mie prenotazioni' : 'Chat'} · Travel AI Assistant`
  }, [location.pathname])
  useEffect(() => { setOpen(false); main.current?.focus() }, [location.key])
  return <div className="app-layout">
    <a className="skip-link" href="#main-content">Vai al contenuto</a>
    <aside className="sidebar" data-open={open} onKeyDown={event => { if (event.key === 'Escape' && open) { setOpen(false); menu.current?.focus() } }}>
      <div className="sidebar-heading"><Brand /><button ref={menu} className="icon-button mobile-menu" onClick={() => setOpen(value => !value)}
        aria-expanded={open} aria-controls="sidebar-content" aria-label={open ? 'Chiudi menu' : 'Apri menu'}>
        {open ? <X size={22} /> : <Menu size={22} />}
      </button></div>
      <div className="sidebar-content" id="sidebar-content">
        <nav className="main-nav" aria-label="Navigazione principale">
          <NavLink to="/chat" onClick={() => setOpen(false)}><MessageSquare size={19} aria-hidden="true" /> Chat <ArrowUpRight className="nav-arrow" size={15} aria-hidden="true" /></NavLink>
          <NavLink to="/bookings" onClick={() => setOpen(false)}><Ticket size={19} aria-hidden="true" /> Le mie prenotazioni</NavLink>
        </nav>
        <ConversationList onNavigate={() => setOpen(false)} />
        <div className="sidebar-bottom"><div className="local-badge"><span /> Il tuo spazio personale</div>
          <div className="profile"><span className="avatar" aria-hidden="true">{user?.name.slice(0, 1).toUpperCase()}</span>
            <div className="profile-text"><strong>{user?.name}</strong><span>{user?.email}</span></div>
            <button className="icon-button logout-button" onClick={logout} aria-label="Logout" title="Logout"><LogOut size={18} aria-hidden="true" /></button>
          </div>
        </div>
      </div>
    </aside>
    <div className="workspace">
      <header className="workspace-header"><span><Compass size={17} aria-hidden="true" /> Il tuo spazio di viaggio</span><span className="workspace-tag">TRAVEL AI ASSISTANT</span></header>
      <main ref={main} id="main-content" className="workspace-main" tabIndex={-1}>
        {createError && <p role="alert" className="notice error">{createError}</p>}
        <Outlet />
      </main>
      <footer className="workspace-footer"><span>Ogni viaggio, una nuova prospettiva.</span><span>Travel AI Assistant</span></footer>
    </div>
  </div>
}
