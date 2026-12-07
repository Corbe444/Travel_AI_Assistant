import { useEffect, useRef, useState } from 'react'
import type { FormEvent } from 'react'
import { Link, useLocation, useNavigate } from 'react-router'
import { ArrowRight, Check, LoaderCircle, LockKeyhole } from 'lucide-react'
import { useAuth } from '../hooks/useAuth'
import { FormField } from '../components/FormField'
import { PasswordField } from '../components/PasswordField'
import { authError, validateAuth } from '../utils/validation'
import type { AuthFields, FormErrors } from '../utils/validation'

export function AuthPage({ registering = false }: { registering?: boolean }) {
  const auth = useAuth()
  const location = useLocation()
  const navigate = useNavigate()
  const routeState: unknown = location.state
  const registered = !registering && routeState !== null && typeof routeState === 'object'
    && 'registered' in routeState && routeState.registered === true
  const initialEmail = registered && 'email' in routeState && typeof routeState.email === 'string' ? routeState.email : ''
  const [fields, setFields] = useState<AuthFields>({ name: '', email: initialEmail, password: '' })
  const [errors, setErrors] = useState<FormErrors>({})
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const inFlight = useRef(false)
  useEffect(() => { document.title = `${registering ? 'Registrati' : 'Accedi'} · Travel AI Assistant` }, [registering])

  function change(field: keyof AuthFields, value: string) {
    setFields(old => ({ ...old, [field]: value }))
    setErrors(old => ({ ...old, [field]: undefined }))
    setError('')
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (inFlight.current) return
    const invalid = validateAuth(fields, registering)
    setErrors(invalid)
    if (Object.keys(invalid).length) {
      document.getElementById(Object.keys(invalid)[0] ?? '')?.focus()
      return
    }
    inFlight.current = true
    setBusy(true)
    setError('')
    const credentials = { email: fields.email.trim().toLowerCase(), password: fields.password }
    try {
      if (registering) {
        await auth.register({ ...credentials, name: fields.name.trim().replace(/ +/g, ' ') })
        navigate('/login', { replace: true, state: { registered: true, email: credentials.email } })
      } else {
        await auth.login(credentials)
      }
    } catch (failure) {
      const result = authError(failure, registering)
      setError(result.message)
      setErrors(result.fields)
    } finally {
      // Password lives only in this form, never storage or router state.
      setFields(old => ({ ...old, password: '' }))
      setBusy(false)
      inFlight.current = false
    }
  }

  return <section className="auth-form-section" aria-labelledby="auth-title">
    <div className="eyebrow"><span /> IL TUO SPAZIO DI VIAGGIO</div>
    <h1 id="auth-title">{registering ? 'Ogni viaggio parte da te.' : 'Bentornato, esploratore.'}</h1>
    <p className="auth-intro">{registering ? 'Crea il tuo account. Le prossime possibilità ti aspettano.'
      : 'Accedi e ritrova il tuo spazio, pronto per la prossima partenza.'}</p>
    {registered && <p className="notice success" role="status"><Check size={18} aria-hidden="true" /> Account creato. Ora accedi con le tue credenziali.</p>}
    {auth.notice && <p className="notice" role="status">{auth.notice}</p>}
    <form onSubmit={event => { void submit(event) }} noValidate aria-busy={busy}>
      {registering && <FormField id="name" name="name" label="Nome" autoComplete="name" required maxLength={255}
        value={fields.name} onChange={event => change('name', event.target.value)} error={errors.name} disabled={busy} />}
      <FormField id="email" name="email" label="Email" type="email" autoComplete="email" inputMode="email" required maxLength={320}
        placeholder="tu@esempio.it" value={fields.email} onChange={event => change('email', event.target.value)} error={errors.email} disabled={busy} />
      <PasswordField value={fields.password} onChange={value => change('password', value)}
        registering={registering} error={errors.password} disabled={busy} />
      {error && <p className="notice error" role="alert">{error}</p>}
      <button className="button primary submit-button" type="submit" disabled={busy}>
        {busy ? <><span>{registering ? 'Creazione account…' : 'Accesso in corso…'}</span><LoaderCircle className="spin" size={19} aria-hidden="true" /></>
          : <><span>{registering ? 'Crea il tuo account' : 'Accedi'}</span><ArrowRight size={19} aria-hidden="true" /></>}
      </button>
    </form>
    <p className="auth-switch">{registering ? 'Hai già un account?' : 'Non hai ancora un account?'}{' '}
      <Link to={registering ? '/login' : '/register'}>{registering ? 'Accedi' : 'Registrati'}</Link>
    </p>
    <div className="auth-reassurance"><LockKeyhole size={15} aria-hidden="true" /><span>Il tuo account, il tuo spazio personale.</span></div>
  </section>
}
