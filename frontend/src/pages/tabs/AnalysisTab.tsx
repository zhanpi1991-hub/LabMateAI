import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Calculator, Download } from 'lucide-react'
import { useState } from 'react'
import { Link } from 'react-router-dom'
import { CorrelationMatrix } from '../../components/CorrelationMatrix'
import { DataChart } from '../../components/DataChart'
import { DatasetPicker, WithDataset } from '../../components/DatasetPicker'
import { OriginTag } from '../../components/provenance'
import { Button, EmptyState, ErrorState, Notice, ScrollRegion, Spinner, useToast } from '../../components/ui'
import { AIAction } from '../../components/AIAction'
import { api } from '../../lib/api'
import { downloadBlob, safeFilename, toCsv } from '../../lib/export'
import { formatDateTime, formatNumber } from '../../lib/format'
import { useAnalyses, useDatasets, useRefreshSummaries } from '../../lib/hooks'
import type { Analysis, Dataset, Project } from '../../lib/types'

export default function AnalysisTab({ project }: { project: Project }) {
  const state = useDatasets(project.id)
  return (
    <WithDataset projectId={project.id} state={state}>
      {(dataset) => (
        <div className="space-y-5">
          <DatasetPicker state={state} />
          <AnalysisPanel key={dataset.id} project={project} dataset={dataset} />
        </div>
      )}
    </WithDataset>
  )
}

function AnalysisPanel({ project, dataset }: { project: Project; dataset: Dataset }) {
  const analyses = useAnalyses(dataset.id)
  const client = useQueryClient()
  const refresh = useRefreshSummaries()
  const toast = useToast()
  const allNumeric = dataset.meta.columns.filter((c) => c.type === 'numeric')
  const numeric = allNumeric.map((c) => c.name)
  // detection can be wrong, so suspected identifiers start unticked and the user decides
  const identifiers = allNumeric.filter((c) => c.identifier).map((c) => c.name)
  const [columns, setColumns] = useState<string[]>(numeric.filter((name) => !identifiers.includes(name)))
  const [x, setX] = useState('')
  const [y, setY] = useState('')
  const axesError = Boolean(x) !== Boolean(y) || (x !== '' && x === y)

  const run = useMutation({
    mutationFn: () => {
      const included = columns.filter((name) => identifiers.includes(name))
      return api.analyze(dataset.id, { columns, ...(x && y ? { x, y } : {}), ...(included.length ? { include_identifiers: included } : {}) })
    },
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ['analyses', dataset.id] })
      refresh()
      toast('Analysis complete')
    },
  })

  if (!allNumeric.length) {
    return <EmptyState title="No numeric columns">This dataset has no columns where every value is a number, so numeric statistics cannot be calculated. Check the warnings on the Data tab.</EmptyState>
  }

  const toggle = (name: string) => {
    const next = columns.includes(name) ? columns.filter((c) => c !== name) : numeric.filter((c) => c === name || columns.includes(c))
    setColumns(next)
    if (!next.includes(x)) setX('')
    if (!next.includes(y)) setY('')
  }
  const latest = analyses.data?.[0]

  return (
    <>
      <section className="panel p-4" aria-labelledby="setup-title">
        <h2 id="setup-title" className="font-semibold">Choose variables</h2>
        <div className="mt-3 grid gap-4 lg:grid-cols-[1fr_auto]">
          <fieldset>
            <legend className="mb-1 text-sm font-medium">Numeric columns to analyze</legend>
            <div className="flex flex-wrap gap-x-4 gap-y-2">
              {numeric.map((name) => (
                <label key={name} className="flex items-center gap-1.5 text-sm">
                  <input type="checkbox" className="size-4 accent-[var(--color-accent)]" checked={columns.includes(name)} onChange={() => toggle(name)} />
                  {name}{identifiers.includes(name) && <span className="text-xs text-muted">(looks like an identifier)</span>}
                </label>
              ))}
            </div>
            {identifiers.length > 0 && <p className="mt-2 text-xs text-muted">Looks like an identifier: {identifiers.join(', ')}. It starts unticked. Tick it only if it is a measurement. Ticking it here does not share it with live AI.</p>}
          </fieldset>
          <div className="flex flex-wrap items-end gap-3">
            {([['Trend X', x, setX], ['Trend Y', y, setY]] as const).map(([label, value, set]) => (
              <label key={label} className="flex flex-col text-sm font-medium">
                {label}
                <select className="input mt-1 !w-44" value={value} onChange={(e) => set(e.target.value)}>
                  <option value="">Automatic</option>
                  {columns.map((c) => <option key={c} value={c}>{c}</option>)}
                </select>
              </label>
            ))}
            <Button variant="primary" disabled={!columns.length || axesError} busy={run.isPending} onClick={() => run.mutate()}>
              <Calculator className="size-4" aria-hidden />Run analysis
            </Button>
          </div>
        </div>
        {axesError && <p className="mt-2 text-sm text-warn">Choose two different columns for Trend X and Trend Y, or leave both automatic.</p>}
        {!columns.length && <p className="mt-2 text-sm text-warn">Select at least one column.</p>}
        {run.isError && <div className="mt-3"><ErrorState error={run.error} /></div>}
      </section>

      {analyses.isPending ? <Spinner label="Loading results" />
        : analyses.isError ? <ErrorState error={analyses.error} onRetry={() => analyses.refetch()} />
        : !latest ? <EmptyState icon={<Calculator className="size-7" />} title="No results yet">Select variables and run the analysis. All values are calculated from your uploaded rows.</EmptyState>
        : <Results project={project} dataset={dataset} analysis={latest} />}
    </>
  )
}

const STAT_KEYS = ['count', 'missing', 'mean', 'median', 'std', 'min', 'q1', 'q3', 'max'] as const
const STAT_LABELS = ['n', 'Missing', 'Mean', 'Median', 'SD', 'Min', 'Q1', 'Q3', 'Max']

function Results({ project, dataset, analysis }: { project: Project; dataset: Dataset; analysis: Analysis }) {
  const { statistics, results } = analysis
  const trend = results.trend
  const placeholders = results.quality.issues.filter((i) => i.startsWith('Possible placeholder'))
  const trendChart = useQuery({
    queryKey: ['chart', dataset.id, 'scatter', trend?.x, trend?.y],
    queryFn: () => api.chart(dataset.id, { type: 'scatter', x: trend!.x, y: trend!.y! }),
    enabled: Boolean(trend?.available),
  })
  const base = safeFilename(`${dataset.filename.replace(/\.csv$/i, '')}-analysis`)
  const exportCsv = () => downloadBlob(`${base}-statistics.csv`, new Blob([toCsv([
    ['variable', ...STAT_KEYS],
    ...Object.entries(statistics).map(([name, s]) => [name, ...STAT_KEYS.map((k) => s[k])]),
  ])], { type: 'text/csv' }))
  const exportJson = () => downloadBlob(`${base}.json`, new Blob([JSON.stringify(
    { dataset: dataset.filename, simulated_sample_data: dataset.is_sample, analyzed_at: analysis.created_at, statistics, results }, null, 2,
  )], { type: 'application/json' }))

  return (
    <div className="space-y-5" data-testid="analysis-results">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap items-center gap-2">
          <h2 className="text-xl font-semibold">Results</h2>
          <OriginTag origin="calculated" />
          <span className="text-xs text-muted">{results.row_count} rows, run {formatDateTime(analysis.created_at)}</span>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button small onClick={exportCsv}><Download className="size-3.5" aria-hidden />Statistics CSV</Button>
          <Button small onClick={exportJson}><Download className="size-3.5" aria-hidden />Full results JSON</Button>
          <Link className="btn btn-primary btn-sm" to={`/app/projects/${project.id}/interpretation?dataset=${dataset.id}`}>Interpret these results</Link>
        </div>
      </div>

      {placeholders.length > 0 && (
        <section aria-label="Check these values first" className="rounded-[10px] border-2 border-warn bg-warn-soft p-4 text-sm">
          <h3 className="text-base font-semibold">Check these values first</h3>
          <ul className="mt-2 list-disc space-y-1 break-words pl-5">{placeholders.map((i) => <li key={i}>{i}</li>)}</ul>
        </section>
      )}

      <ScrollRegion label="Descriptive statistics" className="panel">
        <table className="w-full text-sm">
          <caption className="px-4 py-3 text-left font-display text-base font-semibold">Descriptive statistics</caption>
          <thead className="bg-subtle">
            <tr>
              <th scope="col" className="px-4 py-2 text-left font-semibold">Variable</th>
              {STAT_LABELS.map((l) => <th key={l} scope="col" className="px-3 py-2 text-right font-semibold">{l}</th>)}
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            {Object.entries(statistics).map(([name, s]) => (
              <tr key={name}>
                <th scope="row" className="whitespace-nowrap px-4 py-2 text-left font-medium">{name}</th>
                {STAT_KEYS.map((k) => <td key={k} className="px-3 py-2 text-right">{formatNumber(s[k], 5)}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </ScrollRegion>

      {trend && (
        <section className="panel p-4" aria-labelledby="trend-title">
          <h3 id="trend-title" className="font-semibold">Linear trend: {trend.y} against {trend.x}</h3>
          {!trend.available ? <p className="mt-2 text-sm text-muted">{trend.reason}</p> : (
            <>
              <section aria-label="What this fit can tell you" className="mt-2 rounded-md border-l-4 border-warn bg-warn-soft p-3 text-sm">
                <p className="font-semibold">What this fit can tell you</p>
                <p className="mt-1 break-words">{trend.reading.statement}</p>
              </section>
              {trend.equation && <p className="mt-2 break-words text-sm tabular-nums">{trend.equation}</p>}
              <dl className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
                {[['Slope', formatNumber(trend.slope)], ...(trend.equation ? [] : [['Intercept', formatNumber(trend.intercept)]]), ['R²', formatNumber(trend.r_squared)], ['Slope std. error', formatNumber(trend.slope_stderr, 3)], ['Complete rows', trend.n]].map(([label, value]) => (
                  <div key={label} className="rounded-md bg-subtle px-3 py-2">
                    <dt className="text-xs text-muted">{label}</dt>
                    <dd className="font-semibold tabular-nums">{value}</dd>
                  </div>
                ))}
              </dl>
              {trend.notes.map((note) => <div key={note} className="mt-3"><Notice>{note}</Notice></div>)}
              <p className="mt-3 text-sm">
                <Link className="font-medium text-accent underline underline-offset-2" to={`/app/projects/${project.id}/models?dataset=${dataset.id}`}>
                  Compare with an exponential model, check residuals and compare early and late rates
                </Link>
              </p>
              <div className="mt-4">
                {trendChart.data ? <DataChart data={trendChart.data} fit={trend} height={300} /> : trendChart.isError ? <ErrorState error={trendChart.error} onRetry={() => trendChart.refetch()} /> : <Spinner label="Drawing chart" />}
              </div>
            </>
          )}
        </section>
      )}

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <section className="panel p-4" aria-labelledby="quality-title">
          <h3 id="quality-title" className="font-semibold">Data quality</h3>
          {results.quality.issues.length === 0 ? <p className="mt-2 text-sm text-muted">No missing values, duplicate rows, constant columns or IQR-flagged values were found. This does not show that the data are free of errors or placeholder codes, or check how they were measured.</p> : (
            <ul className="mt-2 list-disc space-y-1 pl-5 text-sm">{results.quality.issues.map((i) => <li key={i}>{i}</li>)}</ul>
          )}
          {results.quality.duplicate_row_numbers.length > 0 && <p className="mt-2 text-xs text-muted">Duplicate rows: {results.quality.duplicate_row_numbers.join(', ')}</p>}
        </section>
        <section className="panel p-4" aria-labelledby="outlier-title">
          <h3 id="outlier-title" className="font-semibold">Outlier check (1.5 × IQR)</h3>
          <ul className="mt-2 space-y-2 text-sm">
            {Object.entries(results.outliers).map(([name, o]) => (
              <li key={name}>
                <span className="font-medium">{name}: </span>
                {!o.evaluated ? <span className="text-muted">not evaluated. {o.reason}</span> : (
                  <>
                    {o.total ? `${o.total} flagged` : 'none flagged'}
                    <span className="text-muted"> (limits {formatNumber(o.lower_fence)} to {formatNumber(o.upper_fence)})</span>
                    {o.points.length > 0 && <span className="block text-warn">{o.points.slice(0, 10).map((p) => `row ${p.row}: ${formatNumber(p.value)}`).join('; ')}</span>}
                  </>
                )}
              </li>
            ))}
          </ul>
          <p className="mt-2 text-xs text-muted">Flagged values stay in every calculation.</p>
        </section>
      </div>

      {results.correlation && (
        <section className="panel p-4" aria-labelledby="correlation-title">
          <h3 id="correlation-title" className="mb-3 font-semibold">Correlation</h3>
          <CorrelationMatrix columns={results.correlation.columns} pairs={results.correlation.pairs} />
        </section>
      )}

      <div className="panel p-4">
        <AIAction key={analysis.id} projectId={project.id} label="Identify experimental limitations"
          request={{ action: 'error_sources', analysis_id: analysis.id }} />
      </div>

      <details className="panel p-4 text-sm">
        <summary className="cursor-pointer font-semibold">How these values were calculated</summary>
        <dl className="mt-3 space-y-2">
          {Object.entries(results.methods).map(([name, text]) => (
            <div key={name}><dt className="font-medium capitalize">{name}</dt><dd className="text-muted">{text}</dd></div>
          ))}
        </dl>
      </details>
    </div>
  )
}
