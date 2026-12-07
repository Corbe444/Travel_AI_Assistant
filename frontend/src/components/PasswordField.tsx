import { useState } from 'react'
import { Eye, EyeOff } from 'lucide-react'

interface Props {
  value: string; onChange: (value: string) => void; error?: string; registering?: boolean; disabled?: boolean
}
export function PasswordField({ value, onChange, error, registering = false, disabled }: Props) {
  const [visible, setVisible] = useState(false)
  return <div className="field">
    <label htmlFor="password">Password</label>
    <div className="password-input">
      <input id="password" name="password" type={visible ? 'text' : 'password'} required
        minLength={registering ? 12 : 1} maxLength={128} value={value}
        onChange={event => onChange(event.target.value)} disabled={disabled}
        autoComplete={registering ? 'new-password' : 'current-password'}
        aria-invalid={Boolean(error)} aria-describedby={error ? 'password-error' : registering ? 'password-hint' : undefined} />
      <button type="button" className="password-toggle" disabled={disabled}
        aria-label={visible ? 'Nascondi password' : 'Mostra password'} aria-pressed={visible}
        onClick={() => setVisible(value => !value)}>
        {visible ? <EyeOff size={19} aria-hidden="true" /> : <Eye size={19} aria-hidden="true" />}
      </button>
    </div>
    {error ? <span id="password-error" className="field-error">{error}</span>
      : registering && <span id="password-hint" className="field-hint">Da 12 a 128 caratteri. Scegli una password unica.</span>}
  </div>
}
