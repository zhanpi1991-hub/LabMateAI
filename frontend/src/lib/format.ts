export function formatNumber(value: number | null | undefined, digits = 4): string {
  if (value === null || value === undefined) return '—'
  if (value === 0) return '0'
  const abs = Math.abs(value)
  if (abs >= 1e15 || abs < 1e-4) return value.toExponential(digits - 1)
  // large values keep every integer digit (timestamps must stay distinguishable)
  const needed = abs >= 1000 ? Math.floor(Math.log10(abs)) + 3 : 0
  return String(Number(value.toPrecision(Math.min(Math.max(digits, needed), 15))))
}

// The interface is in English, so dates use an English locale regardless of browser language.
const LOCALE = 'en-GB'

// The API stores UTC timestamps without a zone suffix.
export const parseDate = (iso: string) => new Date(/Z|[+-]\d\d:\d\d$/.test(iso) ? iso : `${iso}Z`)

export const formatDate = (iso: string) =>
  parseDate(iso).toLocaleDateString(LOCALE, { year: 'numeric', month: 'short', day: 'numeric' })

export const formatDateTime = (iso: string) =>
  parseDate(iso).toLocaleString(LOCALE, { month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit' })
