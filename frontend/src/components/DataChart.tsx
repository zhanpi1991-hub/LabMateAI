import {
  Bar, BarChart, CartesianGrid, ComposedChart, Line, ResponsiveContainer, Scatter, Tooltip, XAxis, YAxis,
} from 'recharts'
import { formatNumber } from '../lib/format'
import { axisTitle } from '../lib/units'
import type { ChartData, Trend } from '../lib/types'

const AXIS = { stroke: 'var(--color-chart-axis)', tick: { fill: 'var(--color-chart-tick)', fontSize: 12 }, tickLine: false }
const GRID = 'var(--color-chart-grid)'
const DATA = 'var(--color-chart-data)'

const axisLabel = (value: string, vertical = false) => ({
  value,
  angle: vertical ? -90 : 0,
  position: vertical ? ('insideLeft' as const) : ('insideBottom' as const),
  offset: vertical ? 4 : -4,
  style: { fill: 'var(--color-text)', fontSize: 13, fontWeight: 600, textAnchor: 'middle' as const },
})

function PointTooltip({ active, payload, data, showFit }: {
  active?: boolean; payload?: { payload: Record<string, number | string> }[]; data: ChartData; showFit: boolean
}) {
  const point = payload?.[0]?.payload
  if (!active || !point) return null
  const show = (value: number | string) => (typeof value === 'number' ? formatNumber(value, 6) : value)
  return (
    <div className="rounded-md border border-line bg-surface px-3 py-2 text-xs shadow-md">
      <p><span className="text-muted">{data.x_label}:</span> {show(point.x)}</p>
      <p className="font-semibold"><span className="font-normal text-muted">{data.y_label}:</span> {show(point.y)}</p>
      {showFit && <p><span className="text-muted">Fitted line:</span> {formatNumber(Number(point.fit), 5)}</p>}
      {point.n !== undefined && <p className="text-muted">n = {point.n}</p>}
    </div>
  )
}

export function DataChart({ data, fit, width, height = 340 }: {
  data: ChartData; fit?: Trend | null; width?: number; height?: number
}) {
  const showFit = Boolean(
    fit?.available && fit.x === data.x && fit.y === data.y && (data.type === 'line' || data.type === 'scatter'),
  )
  const points = showFit
    ? data.points.map((p) => ({ ...p, fit: fit!.slope * Number(p.x) + fit!.intercept }))
    : data.points
  const margin = { top: 12, right: 16, bottom: 22, left: 12 }
  const tooltip = <Tooltip content={<PointTooltip data={data} showFit={showFit} />} isAnimationActive={false} />
  const categorical = data.type === 'bar' || data.type === 'histogram'

  const chart = categorical ? (
    <BarChart data={points} margin={margin} barCategoryGap={data.type === 'histogram' ? 1 : '20%'}>
      <CartesianGrid stroke={GRID} vertical={false} />
      <XAxis dataKey="x" {...AXIS} minTickGap={8} label={axisLabel(axisTitle(data.x_label))} height={44} />
      <YAxis {...AXIS} allowDecimals={data.type !== 'histogram'} width={68} tickFormatter={(v) => formatNumber(v)} label={axisLabel(data.type === 'histogram' ? data.y_label : axisTitle(data.y_label), true)} />
      {tooltip}
      <Bar dataKey="y" fill={DATA} isAnimationActive={false} />
    </BarChart>
  ) : (
    <ComposedChart data={points} margin={margin}>
      <CartesianGrid stroke={GRID} />
      <XAxis dataKey="x" type="number" domain={['dataMin', 'dataMax']} padding={{ left: 8, right: 8 }} {...AXIS}
        tickFormatter={(v) => formatNumber(v)} label={axisLabel(axisTitle(data.x_label))} height={44} />
      <YAxis type="number" dataKey="y" domain={['auto', 'auto']} {...AXIS} width={68}
        tickFormatter={(v) => formatNumber(v)} label={axisLabel(data.type === 'histogram' ? data.y_label : axisTitle(data.y_label), true)} />
      {tooltip}
      {data.type === 'line' ? (
        <Line dataKey="y" stroke={DATA} strokeWidth={2} isAnimationActive={false}
          dot={points.length <= 100 ? { r: 3, fill: DATA, stroke: DATA } : false} />
      ) : (
        <Scatter dataKey="y" fill={DATA} isAnimationActive={false} />
      )}
      {showFit && (
        <Line dataKey="fit" stroke="var(--color-chart-reference)" strokeWidth={1.5} strokeDasharray="6 4" dot={false} activeDot={false} isAnimationActive={false} />
      )}
    </ComposedChart>
  )

  const description = `${data.type} chart of ${data.y_label} against ${data.x_label}, ${data.points.length} points`

  return (
    // Until it has measured its container, a responsive chart is drawn at a placeholder width that can be
    // wider than a phone. Clipping keeps that first frame from widening the page. (Print uses a fixed width.)
    <figure aria-label={description} role="group" className={width ? undefined : 'min-w-0 overflow-x-clip'}>
      {width ? (
        <ResponsiveContainer width={width} height={height}>{chart}</ResponsiveContainer>
      ) : (
        <ResponsiveContainer width="100%" height={height} initialDimension={{ width: 640, height }}>{chart}</ResponsiveContainer>
      )}
      <figcaption className="mt-1 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
        <span>
          <span aria-hidden className={`mr-1.5 inline-block size-2 bg-chart-data ${categorical ? '' : 'rounded-full'}`} />
          {data.type === 'histogram' ? 'Count of uploaded values per bin' : data.type === 'bar' ? (data.notes.some((n) => n.includes('MEAN')) ? 'Mean of uploaded values' : 'Uploaded values') : 'Observed values (uploaded)'}
        </span>
        {showFit && <span><span aria-hidden className="mr-1.5 inline-block w-4 border-t-2 border-dashed border-chart-reference align-middle" />Calculated straight-line fit</span>}
      </figcaption>
    </figure>
  )
}
