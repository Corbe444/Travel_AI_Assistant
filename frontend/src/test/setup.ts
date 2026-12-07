import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach, beforeEach, vi } from 'vitest'
import { sessionStore } from '../utils/session'

beforeEach(() => {
  sessionStore.set(null, 'logout')
  sessionStorage.clear()
})
afterEach(() => {
  cleanup()
  sessionStore.set(null, 'logout')
  vi.useRealTimers()
})
