import type { InputHTMLAttributes } from 'react'

interface Props extends InputHTMLAttributes<HTMLInputElement> { label: string; error?: string; hint?: string }
export function FormField({ id, label, error, hint, ...input }: Props) {
  return <div className="field">
    <label htmlFor={id}>{label}</label>
    <input {...input} id={id} aria-invalid={Boolean(error)}
      aria-describedby={error ? `${id}-error` : hint ? `${id}-hint` : undefined} />
    {error ? <span id={`${id}-error`} className="field-error">{error}</span>
      : hint && <span id={`${id}-hint`} className="field-hint">{hint}</span>}
  </div>
}
