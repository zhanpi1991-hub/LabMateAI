/** Charts for model fits, residuals and interval rates. All values come from the API. */
import {
  CartesianGrid, ComposedChart, Line, ReferenceLine, ResponsiveContainer, Scatter, Tooltip, XAxis, YAxis,
} from 'recharts'
import { formatNumber } from '../lib/format'
import type { ModelName, ModelPoint, Models } from '../lib/types'

const AXIS = { stroke: 'var(--color-chart-axis)', tick: { fill: 'var(--color-chart-tick)', fontSize: 12 }, tickLine: false }
const GRID = 'var(--color-chart-grid)'
export const MODEL_STYLE = {
  linear: { label: 'Linear', color: 'var(--color-chart-reference)', dash: '6 4' },
  exponential: { label: 'Exponential', color: 'var(--color-chart-model)', dash: undefined },
} as const

const axisLabel = (value: string, vertical = false) => ({
  value,
  angle: vertical ? -90 : 0,
  position: vertical ? ('insideLeft' as const) : ('insideBottom' as const),
  offset: vertical ? 4 : -4,
  style: { fill: 'var(--color-text)', fontSize: 12.5, fontWeight: 600, textAnchor: 'middle' as const },
})

const MARGIN = { top: 10, right: 16, bottom: 22, left: 10 }

function Box({ height, label, children }: { height: number; label: string; children: React.ReactElement }) {
  return (
    // clip the unmeasured first frame so it cannot widen a narrow page (see DataChart)
    <figure role="group" aria-label={label} className="min-w-0 overflow-x-clip">
      <ResponsiveContainer width="100%" height={height} initialDimension={{ width: 560, height }}>{children}</ResponsiveContainer>
    </figure>
  )
}

function Tip({ active, payload, rows }: {
  active?: boolean; payload?: { payload: Record<string, number> }[]; rows: [string, string][]
}) {
  const point = payload?.[0]?.payload
  if (!active || !point) return null
  return (
    <div className="rounded-md border border-line bg-surface px-3 py-2 text-xs shadow-md">
      {rows.map(([key, label]) => point[key] !== undefined && (
        <p key={key}><span className="text-muted">{label}:</span> {formatNumber(point[key], 5)}</p>
      ))}
    </div>
  )
}

export function FitChart({ models, visible }: { models: Models; visible: Record<ModelName, boolean> }) {
  const shown = (Object.keys(MODEL_STYLE) as ModelName[]).filter((m) => visible[m] && models[m].available)
  return (
    <Box height={320} label={`Observed ${models.y} with ${shown.map((m) => `${m} fit`).join(' and ') || 'no fit shown'}`}>
      <ComposedChart data={models.points} margin={MARGIN}>
        <CartesianGrid stroke={GRID} />
        <XAxis dataKey="x" type="number" domain={['dataMin', 'dataMax']} padding={{ left: 8, right: 8 }} {...AXIS}
          tickFormatter={(v) => formatNumber(v)} label={axisLabel((models.titles?.x ?? models.x))} height={44} />
        <YAxis type="number" domain={['auto', 'auto']} {...AXIS} width={68} tickFormatter={(v) => formatNumber(v)} label={axisLabel((models.titles?.y ?? models.y), true)} />
        <Tooltip isAnimationActive={false} content={<Tip rows={[['row', 'Row'], ['x', models.x], ['actual', 'Actual'], ['linear_predicted', 'Linear'], ['exponential_predicted', 'Exponential']]} />} />
        <Scatter dataKey="actual" fill="var(--color-chart-data)" isAnimationActive={false} />
        {shown.map((m) => (
          <Line key={m} dataKey={`${m}_predicted`} stroke={MODEL_STYLE[m].color} strokeDasharray={MODEL_STYLE[m].dash}
            strokeWidth={2} dot={false} activeDot={false} isAnimationActive={false} />
        ))}
      </ComposedChart>
    </Box>
  )
}

export interface ResidualRow { row: number; x: number; actual: number; predicted: number; residual: number }

export const residualRows = (points: ModelPoint[], model: ModelName): ResidualRow[] =>
  points.map((p) => {
    const predicted = p[`${model}_predicted`] as number
    return { row: p.row, x: p.x, actual: p.actual, predicted, residual: p.actual - predicted }
  })

/** Smallest "round" number at or above the value, for a symmetric axis with a tick at zero. */
export function niceLimit(value: number): number {
  if (!(value > 0) || !Number.isFinite(value)) return 1
  const power = 10 ** Math.floor(Math.log10(value))
  const step = [1, 2, 3, 4, 5, 6, 8, 10].find((s) => s * power >= value * (1 - 1e-12)) ?? 10
  return Number((step * power).toPrecision(12))
}

function Diamond({ cx, cy }: { cx?: number; cy?: number }) {
  if (cx === undefined || cy === undefined) return null
  return <path className="residual-flagged" d={`M${cx} ${cy - 6}L${cx + 6} ${cy}L${cx} ${cy + 6}L${cx - 6} ${cy}Z`} fill="var(--color-chart-flag)" />
}

/** Residual (actual − predicted). `limit` is shared between models so their sizes can be compared by eye. */
export function ResidualChart({ models, model, against, limit, highlight }: {
  models: Models; model: ModelName; against: 'x' | 'predicted'; limit: number; highlight: Set<number>
}) {
  const rows = residualRows(models.points, model).sort((a, b) => a[against] - b[against])
  const flagged = rows.filter((r) => highlight.has(r.row))
  const normal = rows.filter((r) => !highlight.has(r.row))
  const xLabel = against === 'x' ? (models.titles?.x ?? models.x) : `Predicted ${(models.titles?.y ?? models.y)}`
  return (
    <Box height={260} label={`${MODEL_STYLE[model].label} residuals against ${against === 'x' ? models.x : 'predicted values'}, ${flagged.length} highlighted`}>
      <ComposedChart margin={MARGIN}>
        <CartesianGrid stroke={GRID} />
        <XAxis dataKey={against} type="number" domain={['dataMin', 'dataMax']} padding={{ left: 8, right: 8 }} {...AXIS}
          tickFormatter={(v) => formatNumber(v, 3)} label={axisLabel(xLabel)} height={44} />
        <YAxis dataKey="residual" type="number" domain={[-limit, limit]} ticks={[-limit, -limit / 2, 0, limit / 2, limit]} {...AXIS} width={62}
          tickFormatter={(v) => formatNumber(v, 2)} label={axisLabel('Residual', true)} />
        <ReferenceLine y={0} stroke="var(--color-chart-reference)" strokeWidth={1.2} />
        <Tooltip isAnimationActive={false} content={<Tip rows={[['row', 'Row'], ['x', models.x], ['actual', 'Actual'], ['predicted', 'Predicted'], ['residual', 'Residual']]} />} />
        <Scatter data={normal} fill={MODEL_STYLE[model].color} isAnimationActive={false} />
        <Scatter data={flagged} shape={<Diamond />} isAnimationActive={false} />
      </ComposedChart>
    </Box>
  )
}

export function ActualVsPredictedChart({ models, model }: { models: Models; model: ModelName }) {
  const rows = residualRows(models.points, model).sort((a, b) => a.predicted - b.predicted)
  const all = rows.flatMap((r) => [r.actual, r.predicted])
  const low = Math.min(...all)
  const high = Math.max(...all)
  return (
    <Box height={260} label={`${MODEL_STYLE[model].label} model: actual against predicted values`}>
      <ComposedChart margin={MARGIN}>
        <CartesianGrid stroke={GRID} />
        <XAxis dataKey="predicted" type="number" domain={[low, high]} {...AXIS} tickFormatter={(v) => formatNumber(v, 3)}
          label={axisLabel('Predicted')} height={44} />
        <YAxis dataKey="actual" type="number" domain={[low, high]} {...AXIS} width={62} tickFormatter={(v) => formatNumber(v, 3)}
          label={axisLabel('Actual', true)} />
        <ReferenceLine segment={[{ x: low, y: low }, { x: high, y: high }]} stroke="var(--color-chart-axis)" strokeDasharray="4 4" />
        <Tooltip isAnimationActive={false} content={<Tip rows={[['row', 'Row'], ['actual', 'Actual'], ['predicted', 'Predicted']]} />} />
        <Scatter data={rows} fill={MODEL_STYLE[model].color} isAnimationActive={false} />
      </ComposedChart>
    </Box>
  )
}

export function RateChart({ models }: { models: Models }) {
  const { early, late, split } = models.rates
  const segment = (interval: typeof early) =>
    interval && interval.intercept !== null && interval.rate !== null
      ? [interval.x_start!, interval.x_end!].map((x) => ({ x, y: interval.intercept! + interval.rate! * x }))
      : null
  const lines = [{ data: segment(early), color: 'var(--color-chart-early)' }, { data: segment(late), color: 'var(--color-chart-late)' }]
  return (
    <Box height={280} label={`Early and late fitted lines, split at ${formatNumber(split, 6)}`}>
      <ComposedChart margin={MARGIN}>
        <CartesianGrid stroke={GRID} />
        <XAxis dataKey="x" type="number" domain={[models.x_min, models.x_max]} padding={{ left: 8, right: 8 }} {...AXIS}
          tickFormatter={(v) => formatNumber(v)} label={axisLabel((models.titles?.x ?? models.x))} height={44} />
        <YAxis dataKey="y" type="number" domain={['auto', 'auto']} {...AXIS} width={68} tickFormatter={(v) => formatNumber(v)} label={axisLabel((models.titles?.y ?? models.y), true)} />
        <ReferenceLine x={split} stroke="var(--color-chart-axis)" strokeDasharray="3 3" />
        <Scatter data={models.points.map((p) => ({ x: p.x, y: p.actual }))} fill="var(--color-chart-data)" isAnimationActive={false} />
        {lines.map((l) => l.data && (
          <Line key={l.color} data={l.data} dataKey="y" stroke={l.color} strokeWidth={2.5} dot={false} activeDot={false} isAnimationActive={false} />
        ))}
      </ComposedChart>
    </Box>
  )
}
