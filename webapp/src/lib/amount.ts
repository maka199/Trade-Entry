export type AmountParseResult = {
  value: number | null
  normalized: string
}

function normalizeSeparators(input: string): string {
  let s = input.trim().toLowerCase()
  // remove spaces
  s = s.replace(/\s+/g, '')
  // if both , and . exist, assume . is decimal and remove commas
  if (s.includes('.') && s.includes(',')) {
    s = s.replace(/,/g, '')
  } else if (s.includes(',') && !s.includes('.')) {
    // single comma used as decimal
    s = s.replace(/,/g, '.')
  }
  return s
}

export function parseAmountFlex(input: string): AmountParseResult {
  if (!input || !input.trim()) return { value: null, normalized: '' }
  let s = input.trim().toLowerCase()

  let mult = 1
  if (s.endsWith('mm')) {
    mult = 1_000_000
    s = s.slice(0, -2)
  } else if (s.endsWith('m')) {
    mult = 1_000
    s = s.slice(0, -1)
  }

  s = normalizeSeparators(s)

  // keep only digits, one leading minus, and decimal point
  const cleaned = s.match(/^-?[0-9]*\.?[0-9]*$/) ? s : s.replace(/[^0-9.-]/g, '')
  const parsed = Number(cleaned)
  if (!isFinite(parsed)) {
    return { value: null, normalized: input.trim() }
  }
  const value = parsed * mult

  // normalized as plain number with group separators for readability
  const absVal = Math.abs(value)
  const fractionDigits = absVal % 1 === 0 ? 0 : Math.min(6, (cleaned.split('.')[1]?.length ?? 0))
  const normalized = value.toLocaleString('en-US', {
    minimumFractionDigits: fractionDigits,
    maximumFractionDigits: fractionDigits,
  })
  return { value, normalized }
}
