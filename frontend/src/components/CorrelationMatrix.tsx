import { useState } from 'react'
import { formatNumber } from '../lib/format'
import type { CorrelationPair } from '../lib/types'
import { cx, ScrollRegion } from './ui'

/** Diverging scale: blue for positive, orange for negative, white at zero. */
function cellStyle(value: number | null) {
  if (value === null) return { background: 'var(--color-subtle)', color: 'var(--color-muted)' }
  const strength = Math.min(Math.abs(value), 1)
  const [r, g, b] = value >= 0 ? [11, 93, 140] : [176, 80, 12]
  const mix = (channel: number) => Math.round(255 + (channel - 255) * strength)
  return { background: `rgb(${mix(r)}, ${mix(g)}, ${mix(b)})`, color: strength > 0.55 ? '#fff' : '#172236' }
}

export function CorrelationMatrix({ columns, pairs }: { columns: string[]; pairs: CorrelationPair[] }) {
  const [method, setMethod] = useState<'pearson' | 'spearman'>('pearson')
  const lookup = (a: string, b: string) =>
    pairs.find((p) => (p.a === a && p.b === b) || (p.a === b && p.b === a))

  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center gap-2" role="group" aria-label="Correlation method">
        {(['pearson', 'spearman'] as const).map((m) => (
          <button key={m} type="button" aria-pressed={method === m} onClick={() => setMethod(m)}
            className={cx('btn btn-sm', method === m ? 'btn-primary' : 'btn-secondary')}>
            {m === 'pearson' ? 'Pearson r (linear)' : 'Spearman ρ (rank)'}
          </button>
        ))}
      </div>
      <ScrollRegion label="Correlation matrix table">
        <table className="border-separate border-spacing-0.5 text-sm">
          <caption className="sr-only">Correlation matrix ({method})</caption>
          <thead>
            <tr>
              <td />
              {columns.map((c) => <th key={c} scope="col" className="max-w-32 truncate px-2 py-1 text-xs font-medium" title={c}>{c}</th>)}
            </tr>
          </thead>
          <tbody>
            {columns.map((row) => (
              <tr key={row}>
                <th scope="row" className="max-w-40 truncate pr-2 text-right text-xs font-medium" title={row}>{row}</th>
                {columns.map((column) => {
                  const pair = row === column ? undefined : lookup(row, column)
                  const value = row === column ? null : (pair?.[method] ?? null)
                  return (
                    <td key={column} className="h-11 min-w-20 rounded px-2 text-center" style={cellStyle(value)}
                      title={row === column ? 'Same variable' : `${row} vs ${column}, n = ${pair?.n ?? 0}`}>
                      {row === column ? '·' : formatNumber(value, 3)}
                    </td>
                  )
                })}
              </tr>
            ))}
          </tbody>
        </table>
      </ScrollRegion>
      <p className="mt-3 text-xs text-muted">
        Range −1 to 1. A dash means it could not be computed (too few rows or a constant column).
        Correlation does not show that one variable causes another.
      </p>
    </div>
  )
}
