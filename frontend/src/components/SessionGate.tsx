import { LoaderCircle, WifiOff } from 'lucide-react'
import { useAuth } from '../hooks/useAuth'
import { Brand } from './Brand'

export function SessionGate() {
  const { status, retry, logout } = useAuth()
  return <main className="session-gate">
    <Brand to="/login" />
    {status === 'unavailable' ? <div className="gate-content">
      <WifiOff size={32} aria-hidden="true" />
      <h1>Riprendiamo tra un momento.</h1>
      <p role="alert">Non riusciamo a verificare la sessione. Controlla la connessione o riprova tra poco.</p>
      <button className="button primary" onClick={retry}>Riprova</button>
      <button className="text-button" onClick={logout}>Torna al login</button>
    </div> : <div className="gate-content" role="status">
      <LoaderCircle className="spin" size={30} aria-hidden="true" /><p>Recupero della sessione…</p>
    </div>}
  </main>
}
