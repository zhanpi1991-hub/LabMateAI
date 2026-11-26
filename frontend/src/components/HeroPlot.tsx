/**
 * The landing page figure: the bundled SIMULATED cooling dataset
 * (backend/app/sample_data/temperature_change_simulated.csv). Switching the model redraws the
 * residuals, which is the idea LabMate wants a first-time visitor to take away.
 */
import { useState } from 'react'
import { cx } from './ui'

export const SAMPLE_TEMPS = [79.8, 76.3, 72.3, 69.8, 66.6, 63.5, 60.8, 58.4, 56.0, 53.8, 52.0, 50.0, 48.0, 46.4, 44.8, 43.2, 41.9, 40.8, 39.4, 38.0, 37.2]

export function leastSquares(xs: number[], ys: number[]) {
  const mx = xs.reduce((a, b) => a + b, 0) / xs.length
  const my = ys.reduce((a, b) => a + b, 0) / ys.length
  const sxy = xs.reduce((sum, x, i) => sum + (x - mx) * (ys[i] - my), 0)
  const sxx = xs.reduce((sum, x) => sum + (x - mx) ** 2, 0)
  const slope = sxy / sxx
  const intercept = my - slope * mx
  const ssRes = ys.reduce((sum, y, i) => sum + (y - (slope * xs[i] + intercept)) ** 2, 0)
  const ssTot = ys.reduce((sum, y) => sum + (y - my) ** 2, 0)
  return { slope, intercept, r2: 1 - ssRes / ssTot }
}

/** Fitted by the backend (model_service) on this dataset; a test checks these against its real output. */
export const EXPONENTIAL = { C: 20.91497, A: 58.91624, k: 0.001075002 }

export const TIMES = SAMPLE_TEMPS.map((_, i) => i * 60)
const line = leastSquares(TIMES, SAMPLE_TEMPS)

export const MODELS = {
  linear: { label: 'Straight line', predict: (t: number) => line.intercept + line.slope * t, color: 'var(--color-chart-reference)', dash: '7 5' },
  exponential: { label: 'Exponential decay', predict: (t: number) => EXPONENTIAL.C + EXPONENTIAL.A * Math.exp(-EXPONENTIAL.k * t), color: 'var(--color-chart-model)', dash: undefined },
} as const
export type HeroModel = keyof typeof MODELS

export const residualsOf = (model: HeroModel) => SAMPLE_TEMPS.map((c, i) => c - MODELS[model].predict(TIMES[i]))
export const rmseOf = (model: HeroModel) => Math.sqrt(residualsOf(model).reduce((s, r) => s + r * r, 0) / SAMPLE_TEMPS.length)

const X = (t: number) => 46 + (t / 1200) * 478
const Y = (c: number) => 14 + ((85 - c) / 55) * 196
const R = (r: number) => 276 - (r / 6) * 36 // residual strip, shared scale of ±6 °C for both models

export function HeroPlot() {
  const [model, setModel] = useState<HeroModel>('linear')
  const chosen = MODELS[model]
  const residuals = residualsOf(model)
  const curve = Array.from({ length: 61 }, (_, i) => i * 20).map((t, i) => `${i ? 'L' : 'M'}${X(t).toFixed(1)} ${Y(chosen.predict(t)).toFixed(1)}`).join('')
  const rmse = rmseOf(model)

  return (
    <figure className="panel p-4 shadow-raised sm:p-5">
      <figcaption className="flex flex-wrap items-center justify-between gap-2">
        <span className="font-display font-semibold text-heading">Temperature change over time</span>
        <span className="rounded border border-warn/30 bg-warn-soft px-1.5 py-0.5 text-xs font-medium text-warn">Simulated sample data</span>
      </figcaption>
      <div className="mt-3 inline-flex rounded-md border border-line bg-subtle p-0.5" role="group" aria-label="Model shown">
        {(Object.keys(MODELS) as HeroModel[]).map((key) => (
          <button key={key} type="button" aria-pressed={model === key} onClick={() => setModel(key)}
            className={cx('rounded px-3 py-1.5 text-sm font-medium', model === key ? 'bg-surface text-heading shadow-card' : 'text-muted hover:text-text')}>
            {MODELS[key].label}
          </button>
        ))}
      </div>

      <svg viewBox="0 0 540 340" className="mt-2 w-full" role="img"
        aria-label={`Simulated temperatures falling from 79.8 to 37.2 degrees Celsius, with the ${chosen.label.toLowerCase()} fit and its residuals. Typical error ${rmse.toFixed(2)} degrees.`}>
        {[30, 50, 70].map((c) => (
          <g key={c}>
            <line x1="46" x2="524" y1={Y(c)} y2={Y(c)} stroke="var(--color-chart-grid)" />
            <text x="38" y={Y(c) + 4} textAnchor="end" fontSize="12" fill="var(--color-chart-tick)">{c}°</text>
          </g>
        ))}
        <path d={curve} fill="none" stroke={chosen.color} strokeWidth="2.2" strokeDasharray={chosen.dash} />
        {SAMPLE_TEMPS.map((c, i) => <circle key={i} cx={X(TIMES[i])} cy={Y(c)} r="3.8" fill="var(--color-chart-data)" />)}

        <text x="46" y="232" fontSize="12.5" fontWeight="600" fill="var(--color-text)">Residuals: what the model misses (°C)</text>
        {[-6, 0, 6].map((r) => (
          <g key={r}>
            <line x1="46" x2="524" y1={R(r)} y2={R(r)} stroke={r === 0 ? 'var(--color-chart-axis)' : 'var(--color-chart-grid)'} />
            <text x="38" y={R(r) + 4} textAnchor="end" fontSize="12" fill="var(--color-chart-tick)">{r > 0 ? `+${r}` : r}</text>
          </g>
        ))}
        {residuals.map((r, i) => (
          <g key={i}>
            <line x1={X(TIMES[i])} x2={X(TIMES[i])} y1={R(0)} y2={R(r)} stroke={chosen.color} strokeWidth="1.5" />
            <circle cx={X(TIMES[i])} cy={R(r)} r="3.2" fill={chosen.color} />
          </g>
        ))}
        {[0, 600, 1200].map((t) => <text key={t} x={X(t)} y="330" textAnchor={t === 0 ? 'start' : t === 1200 ? 'end' : 'middle'} fontSize="12" fill="var(--color-chart-tick)">{t} s</text>)}
      </svg>

      <p aria-live="polite" className="mt-2 border-t border-line pt-3 text-sm text-muted">
        {model === 'linear' ? (
          <><strong className="text-heading">R² is {line.r2.toFixed(3)}, yet the errors form a U shape.</strong> A high score can hide a systematic miss. Typical error: {rmse.toFixed(2)} °C.</>
        ) : (
          <><strong className="text-heading">The errors now scatter close to zero.</strong> Typical error: {rmse.toFixed(2)} °C. That describes these rows; it does not prove the model true.</>
        )}
      </p>
    </figure>
  )
}
