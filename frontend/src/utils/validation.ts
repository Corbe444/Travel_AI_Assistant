import { ApiError } from '../api/client'

export interface AuthFields { name: string; email: string; password: string }
export type FormErrors = Partial<Record<keyof AuthFields, string>>
export function validateAuth(fields: AuthFields, registering: boolean): FormErrors {
  const errors: FormErrors = {}
  if (registering) {
    if (!fields.name.trim()) errors.name = 'Inserisci il tuo nome.'
    else if (Array.from(fields.name).length > 255) errors.name = 'Usa al massimo 255 caratteri.'
    else if (Array.from(fields.name).some(char => char !== ' ' && /[\p{C}\p{Z}]/u.test(char))) {
      errors.name = 'Il nome contiene caratteri non validi.'
    }
  }
  if (!fields.email.trim()) errors.email = 'Inserisci la tua email.'
  else if (fields.email.trim().length > 320 || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/u.test(fields.email.trim())) {
    errors.email = 'Inserisci un indirizzo email valido.'
  }
  const length = Array.from(fields.password).length
  if (!length) errors.password = 'Inserisci la password.'
  else if (length > 128) errors.password = 'Usa al massimo 128 caratteri.'
  else if (registering && length < 12) errors.password = 'La password deve contenere almeno 12 caratteri.'
  return errors
}

export function authError(error: unknown, registering: boolean): { message: string; fields: FormErrors } {
  if (!(error instanceof ApiError)) return { message: 'Si è verificato un problema. Riprova tra poco.', fields: {} }
  const fields: FormErrors = {}
  for (const issue of error.issues) {
    if (issue.field === 'name' || issue.field === 'email' || issue.field === 'password') fields[issue.field] = issue.message
  }
  return { fields, message: error.status === 401 ? 'Email o password non corrette. Riprova.'
    : registering && error.status === 409 ? 'Questa email è già registrata. Accedi al tuo account.' : error.message }
}
