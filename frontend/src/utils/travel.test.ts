import { describe, expect, it } from 'vitest'
import { dateOnly, localTime, money } from './travel'

describe('Italian travel presentation', () => {
  it('preserves date-only values instead of shifting them into the browser time zone', () => {
    expect(dateOnly('2027-01-01')).toBe('1 gen 2027')
    expect(dateOnly('2027-12-31')).toBe('31 dic 2027')
  })
  it('preserves each airport wall clock across midnight, DST and different UTC offsets', () => {
    expect(localTime('2027-03-28T00:15:00-10:00')).toBe('28 mar 2027 · 00:15 (UTC-10:00)')
    expect(localTime('2027-03-29T23:45:00+14:00')).toBe('29 mar 2027 · 23:45 (UTC+14:00)')
    expect(localTime('2027-03-29T23:45:00.123Z')).toBe('29 mar 2027 · 23:45 (UTC+00:00)')
  })
  it('formats official decimal amounts to cents without computing trip costs', () => {
    expect(money('9999999999.99')).toMatch(/9\.999\.999\.999,99\s€/)
    expect(money('0.01')).toMatch(/0,01\s€/)
    expect(money('440.00')).toMatch(/440,00\s€/)
  })
})
