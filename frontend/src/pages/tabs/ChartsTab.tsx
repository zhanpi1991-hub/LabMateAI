import { useQuery } from '@tanstack/react-query'
import { Download } from 'lucide-react'
import { useRef, useState } from 'react'
import { CorrelationMatrix } from '../../components/CorrelationMatrix'
import { DataChart } from '../../components/DataChart'
import { DatasetPicker, WithDataset } from '../../components/DatasetPicker'
import { OriginTag } from '../../components/provenance'
import { Button, cx, EmptyState, ErrorState, SampleBadge, Spinner, useToast } from '../../components/ui'
import { AIAction } from '../../components/AIAction'
import { api } from '../../lib/api'
import { downloadBlob, downloadChartPng, safeFilename, toCsv } from '../../lib/export'
import { useAnalyses, useDatasets } from '../../lib/hooks'
import type { ChartType, Dataset, Project, Trend } from '../../lib/types'

type View = ChartType | 'correlation'
const VIEWS: { id: View; label: string }[] = [
  { id: 'line', label: 'Line' }, { id: 'scatter', label: 'Scatter' }, { id: 'bar', label: 'Bar' },
  { id: 'histogram', label: 'Histogram' }, { id: 'correlation', label: 'Correlation' },
]

export default function ChartsTab({ project }: { project: Project }) {
  const state = useDatasets(project.id)
  return (
    <WithDataset projectId={project.id} state={state}>
      {(dataset) => (
        <div className="space-y-4">
          <DatasetPicker state={state} />
          <ChartBuilder key={dataset.id} dataset={dataset} />
        </div>
      )}
    </WithDataset>
  )
}

function ChartBuilder({ dataset }: { dataset: Dataset }) {
  const all = dataset.meta.columns.filter((c) => c.type !== 'empty').map((c) => c.name)
  const numeric = dataset.meta.columns.filter((c) => c.type === 'numeric').map((c) => c.name)
  const [view, setView] = useState<View>('line')
  const [pickedX, setX] = useState('')
  const [pickedY, setY] = useState('')
  const [title, setTitle] = useState('')
  const [bins, setBins] = useState('')
  const [showFit, setShowFit] = useState(true)
  const container = useRef<HTMLDivElement>(null)
  const toast = useToast()
  const analysis = useAnalyses(dataset.id).data?.[0]
  const placeholders = analysis?.results.quality?.issues.filter((i) => i.startsWith('Possible placeholder')) ?? []

  if (!numeric.length) return <EmptyState title="Nothing to plot">Charts need at least one numeric column.</EmptyState>

  const xOptions = view === 'bar' ? all : numeric
  const x = xOptions.includes(pickedX) ? pickedX : view === 'histogram' ? (numeric[1] ?? numeric[0]) : xOptions[0]
  const yOptions = numeric.filter((c) => c !== x)
  const y = yOptions.includes(pickedY) ? pickedY : yOptions[0]
  const needsY = view !== 'histogram'

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-1.5" role="group" aria-label="Chart type">
        {VIEWS.map((v) => (
          <button key={v.id} type="button" aria-pressed={view === v.id} onClick={() => setView(v.id)}
            className={cx('btn btn-sm', view === v.id ? 'btn-primary' : 'btn-secondary')}>{v.label}</button>
        ))}
      </div>
      {view === 'correlation' ? (
        <section className="panel p-4">
          <h2 className="mb-3 flex flex-wrap items-center gap-2 font-semibold">Correlation matrix <OriginTag origin="calculated" /></h2>
          {placeholders.length > 0 && (
            <section aria-label="Check these values first" className="mb-3 rounded-md border-2 border-warn bg-warn-soft p-3 text-sm">
              <p className="font-semibold">Check these values first: they are included in the coefficients.</p>
              <ul className="mt-1 list-disc space-y-1 break-words pl-5">{placeholders.map((i) => <li key={i}>{i}</li>)}</ul>
            </section>
          )}
          {analysis?.results.correlation ? (
            <CorrelationMatrix columns={analysis.results.correlation.columns} pairs={analysis.results.correlation.pairs} />
          ) : <p className="text-sm text-muted">Run an analysis with at least two numeric columns on the Analysis tab to see correlations.</p>}
        </section>
      ) : (
        <>
          <div className="panel grid gap-3 p-4 sm:grid-cols-2 lg:grid-cols-4">
            <label className="text-sm font-medium">{view === 'histogram' ? 'Variable' : view === 'bar' ? 'Category (X)' : 'X axis'}
              <select className="input mt-1" value={x} onChange={(e) => setX(e.target.value)}>{xOptions.map((c) => <option key={c}>{c}</option>)}</select>
            </label>
            {needsY ? (
              <label className="text-sm font-medium">Y axis
                <select className="input mt-1" value={y ?? ''} onChange={(e) => setY(e.target.value)}>{yOptions.map((c) => <option key={c}>{c}</option>)}</select>
              </label>
            ) : (
              <label className="text-sm font-medium">Bins
                <input className="input mt-1" type="number" min={2} max={100} placeholder="Automatic" value={bins} onChange={(e) => setBins(e.target.value)} />
                {bins !== '' && !(Number(bins) >= 2 && Number(bins) <= 100) && (
                  <span role="alert" className="mt-1 block text-xs font-normal text-warn">Use 2 to 100 bins. Showing automatic bins.</span>
                )}
              </label>
            )}
            <label className="text-sm font-medium lg:col-span-2">Chart title
              <input className="input mt-1" maxLength={120} placeholder="Automatic" value={title} onChange={(e) => setTitle(e.target.value)} />
            </label>
          </div>
          {needsY && !y ? <EmptyState title="Two columns needed">This chart needs two different columns. Try a histogram instead.</EmptyState> : (
            <ChartView dataset={dataset} type={view} x={x} y={needsY ? y : undefined}
              bins={Number(bins) >= 2 && Number(bins) <= 100 ? Math.round(Number(bins)) : undefined}
              title={title} container={container} showFit={showFit} setShowFit={setShowFit}
              fit={analysis?.results.trend} onError={(m) => toast(m, 'error')} />
          )}
        </>
      )}
    </div>
  )
}

/** An exported image leaves the page, so its title carries a short form of the warnings. */
export function chartExportTitle(heading: string, sample: boolean, notes: string[], fit: Trend | null | undefined, fitShown: boolean) {
  const marks: string[] = []
  if (sample) marks.push('simulated sample data')
  if (notes.some((n) => n.startsWith('Possible placeholder'))) marks.push('includes possible placeholder values')
  if (fitShown && fit) marks.push(fit.reading.described ? 'fitted line describes this sample only' : 'no overall direction described')
  else if (notes.some((n) => n.includes('non-linear'))) marks.push('curved: one line does not describe it')
  return [heading, ...marks.map((m) => `(${m})`)].join(' ')
}

function ChartView({ dataset, type, x, y, bins, title, container, showFit, setShowFit, fit, onError }: {
  dataset: Dataset; type: ChartType; x: string; y?: string; bins?: number; title: string
  container: React.RefObject<HTMLDivElement | null>; showFit: boolean; setShowFit: (v: boolean) => void
  fit?: Trend | null; onError: (message: string) => void
}) {
  const chart = useQuery({
    queryKey: ['chart', dataset.id, type, x, y, type === 'histogram' ? bins : undefined],
    queryFn: () => api.chart(dataset.id, { type, x, y, bins: type === 'histogram' ? bins : undefined }),
    retry: false,
  })
  if (chart.isPending) return <Spinner label="Drawing chart" />
  if (chart.isError) return <ErrorState error={chart.error} />

  const data = chart.data
  const defaultTitle = type === 'histogram' ? `Distribution of ${x}` : `${data.y_label} vs ${x}`
  const heading = title.trim() || defaultTitle
  const fitMatches = Boolean(fit?.available && fit.x === x && fit.y === y && (type === 'line' || type === 'scatter'))
  const exportTitle = chartExportTitle(heading, dataset.is_sample, data.notes, fitMatches ? fit : null, fitMatches && showFit)

  return (
    <section className="panel p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className="flex flex-wrap items-center gap-2 text-lg font-semibold">{heading}{dataset.is_sample && <SampleBadge />}</h2>
        <div className="flex flex-wrap items-center gap-2">
          {fitMatches && (
            <label className="mr-1 flex items-center gap-1.5 text-sm">
              <input type="checkbox" className="size-4 accent-[var(--color-accent)]" checked={showFit} onChange={(e) => setShowFit(e.target.checked)} />Show fitted line
            </label>
          )}
          <Button small onClick={() => downloadChartPng(container.current!, exportTitle, `${safeFilename(heading)}.png`).catch((e: Error) => onError(e.message))}>
            <Download className="size-3.5" aria-hidden />PNG
          </Button>
          <Button small onClick={() => downloadBlob(`${safeFilename(heading)}.csv`, new Blob([toCsv([
            [data.x_label, data.y_label], ...data.points.map((p) => [p.x, p.y]),
          ])], { type: 'text/csv' }))}>
            <Download className="size-3.5" aria-hidden />Plotted values CSV
          </Button>
        </div>
      </div>
      <div ref={container} className="mt-3">
        <DataChart data={data} fit={showFit ? fit : null} height={380} />
      </div>
      {fitMatches && showFit && fit && <p className="mt-2 break-words text-sm">{fit.reading.statement}</p>}
      <ul className="mt-2 break-words text-xs text-muted">{data.notes.map((n) => <li key={n}>{n}</li>)}</ul>
      <div className="mt-3 border-t border-line pt-3">
        <AIAction key={`${dataset.id}-${type}-${x}-${y ?? ''}`} projectId={dataset.project_id} label="Explain this graph"
          request={{ action: 'explain_chart', chart: { dataset_id: dataset.id, type, x, ...(y ? { y } : {}) } }} />
      </div>
    </section>
  )
}
