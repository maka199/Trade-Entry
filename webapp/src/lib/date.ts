export type CalSet = Set<string> // ISO yyyy-mm-dd strings

export function toISO(d: Date): string {
  return d.toISOString().slice(0, 10)
}

export function parseFlexibleDate(input: string, today = new Date()): Date | null {
  if (!input) return null
  const s = input.trim()
  // ISO yyyy-mm-dd
  if (/^\d{4}-\d{2}-\d{2}$/.test(s)) {
    const d = new Date(s + 'T00:00:00Z')
    return isNaN(d.getTime()) ? null : d
  }
  // yyyymmdd
  if (/^\d{8}$/.test(s)) {
    const y = Number(s.slice(0, 4))
    const m = Number(s.slice(4, 6)) - 1
    const d = Number(s.slice(6, 8))
    const dt = new Date(Date.UTC(y, m, d))
    return isNaN(dt.getTime()) ? null : dt
  }
  // yymmdd
  if (/^\d{6}$/.test(s)) {
    const y = Number(s.slice(0, 2)) + 2000
    const m = Number(s.slice(2, 4)) - 1
    const d = Number(s.slice(4, 6))
    const dt = new Date(Date.UTC(y, m, d))
    return isNaN(dt.getTime()) ? null : dt
  }
  // mmdd -> assume current year
  if (/^\d{4}$/.test(s)) {
    const y = today.getUTCFullYear()
    const m = Number(s.slice(0, 2)) - 1
    const d = Number(s.slice(2, 4))
    const dt = new Date(Date.UTC(y, m, d))
    return isNaN(dt.getTime()) ? null : dt
  }
  return null
}

export function isWeekend(d: Date): boolean {
  const day = d.getUTCDay()
  return day === 0 || day === 6
}

export function isBusinessDay(d: Date, cal?: CalSet): boolean {
  if (isWeekend(d)) return false
  if (cal && cal.has(toISO(d))) return false
  return true
}

export function following(d: Date, cal?: CalSet): Date {
  const dt = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate()))
  while (!isBusinessDay(dt, cal)) {
    dt.setUTCDate(dt.getUTCDate() + 1)
  }
  return dt
}

export function shiftBusinessDays(d: Date, n: number, cal?: CalSet): Date {
  const step = n >= 0 ? 1 : -1
  let remaining = Math.abs(n)
  const dt = new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate()))
  while (remaining > 0) {
    dt.setUTCDate(dt.getUTCDate() + step)
    if (isBusinessDay(dt, cal)) remaining -= 1
  }
  return dt
}
