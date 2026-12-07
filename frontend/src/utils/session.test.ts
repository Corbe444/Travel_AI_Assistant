import { expect, it, vi } from 'vitest'
import { SESSION_KEY, sessionStore } from './session'

it('stores only token/expiry and ignores a 401 from an older session', () => {
  const session = { accessToken: 'new-token', expiresAt: Date.now() + 60_000 }
  sessionStore.set(session, 'login')
  expect(JSON.parse(sessionStorage.getItem(SESSION_KEY) ?? '')).toEqual(session)
  sessionStore.expireIfCurrent('old-token')
  expect(sessionStore.get()).toEqual(session)
  sessionStore.expireIfCurrent('new-token')
  expect(sessionStore.get()).toBeNull()
  expect(sessionStorage.getItem(SESSION_KEY)).toBeNull()
})

it('retains a memory session when storage is disabled', () => {
  vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => { throw new DOMException('Disabled') })
  const session = { accessToken: 'in-memory', expiresAt: Date.now() + 60_000 }
  sessionStore.set(session, 'login')
  expect(sessionStore.get()).toEqual(session)
})

it.each(['{invalid', '{"accessToken":4,"expiresAt":20}', '{"password":"not-a-session"}'])(
  'ignores corrupt persisted data: %s', async raw => {
    sessionStorage.setItem(SESSION_KEY, raw)
    vi.resetModules()
    const fresh = await import('./session')
    expect(fresh.sessionStore.get()).toBeNull()
  })

it('restores a persisted session from a fresh module, as after page refresh', async () => {
  const session = { accessToken: 'restored', expiresAt: Date.now() + 60_000 }
  sessionStorage.setItem(SESSION_KEY, JSON.stringify(session))
  vi.resetModules()
  const fresh = await import('./session')
  expect(fresh.sessionStore.get()).toEqual(session)
})
