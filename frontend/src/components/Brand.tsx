import { Compass } from 'lucide-react'
import { Link } from 'react-router'

export function Brand({ to = '/chat' }: { to?: string }) {
  return <Link className="brand" to={to} aria-label="Travel AI Assistant, pagina iniziale">
    <span className="brand-icon"><Compass size={25} strokeWidth={1.6} aria-hidden="true" /></span>
    <span>Travel<span className="brand-caption">AI ASSISTANT</span></span>
  </Link>
}
