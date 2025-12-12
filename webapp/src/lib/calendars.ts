export type CalendarCode = 'SE' | 'US' | 'EU' | 'GB' | 'TGT2'

const CAL_PATH: Record<CalendarCode, string> = {
  SE: '/holidays/swedish_holidays_2020_2050.txt',
  US: '/holidays/us_holidays_2020_2050.txt',
  EU: '/holidays/eu_holidays_2020_2050.txt',
  GB: '/holidays/uk_holidays_2020_2050.txt',
  TGT2: '/holidays/tgt2_holidays_2020_2050.txt',
}

export const CURRENCY_TO_CAL: Record<string, CalendarCode> = {
  SEK: 'SE',
  EUR: 'EU',
  USD: 'US',
  GBP: 'GB',
}

const cache = new Map<CalendarCode, Set<string>>()

export async function loadCalendar(code: CalendarCode): Promise<Set<string>> {
  if (cache.has(code)) return cache.get(code)!
  const path = CAL_PATH[code]
  const res = await fetch(path)
  if (!res.ok) throw new Error(`Failed to load calendar ${code}`)
  const text = await res.text()
  const set = new Set(
    text
      .split(/\r?\n/)
      .map((l) => l.trim())
      .filter(Boolean)
      .map((l) => l.split(/\s+/)[0]) // take first token (yyyy-mm-dd)
  )
  cache.set(code, set)
  return set
}

export function calendarCodeForCurrency(ccy: string): CalendarCode | undefined {
  return CURRENCY_TO_CAL[ccy.toUpperCase?.() ?? ccy]
}
