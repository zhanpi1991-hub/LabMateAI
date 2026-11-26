import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Download, Sigma } from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { Link } from 'react-router-dom'
import { DatasetPicker, WithDataset } from '../../components/DatasetPicker'
import { ActualVsPredictedChart, FitChart, MODEL_STYLE, niceLimit, RateChart, ResidualChart, residualRows } from '../../components/ModelCharts'
import { OriginTag } from '../../components/provenance'
import { Button, cx, EmptyState, ErrorState, Field, Notice, SampleBadge, ScrollRegion, Spinner, useToast } from '../../components/ui'
import { AIAction } from '../../components/AIAction'
import { api } from '../../lib/api'
import { downloadBlob, safeFilename, toCsv } from '../../lib/export'
import { formatNumber } from '../../lib/format'
import { useAnalyses, useDatasets, useRefreshSummaries } from '../../lib/hooks'
import type { Analysis, Dataset, IntervalRate, ModelFit, ModelName, Models, ModelSettings, Project } from '../../lib/types'

const DEFAULTS: ModelSettings = { asymptote: 'estimated', split: null, x_unit: null, y_unit: null }
const MODELS: ModelName[] = ['linear', 'exponential']

export default function ModelsTab({ project }: { project: Project }) {
  const state = useDatasets(project.id)
  return (
    <WithDataset projectId={project.id} state={state}>
      {(dataset) => (
        <div className="space-y-5">
          <DatasetPicker state={state} />
          <ModelsPanel key={dataset.id} project={project} dataset={dataset} />
        </div>
      )}
    </WithDataset>
  )
}

function ModelsPanel({ project, dataset }: { project: Project; dataset: Dataset }) {
  const analyses = useAnalyses(dataset.id)
  const client = useQueryClient()
  const refresh = useRefreshSummaries()
  const toast = useToast()
  const analysis: Analysis | undefined = analyses.data?.[0]
  const update = useMutation({
    mutationFn: (settings: ModelSettings) => api.updateModels(analysis!.id, settings),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ['analyses', dataset.id] })
      refresh()
      toast('Model comparison updated')
    },
  })

  if (analyses.isPending) return <Spinner label="Loading analysis" />
  if (analyses.isError) return <ErrorState error={analyses.error} onRetry={() => analyses.refetch()} />
  const analysisLink = `/app/projects/${project.id}/analysis?dataset=${dataset.id}`
  const trend = analysis?.results.trend
  if (!analysis || !trend?.available) {
    return (
      <EmptyState icon={<Sigma className="size-7" />} title={analysis ? 'No two-variable trend to model' : 'Run the analysis first'}
        action={<Link className="btn btn-primary" to={analysisLink}>Go to Analysis</Link>}>
        {analysis ? (trend?.reason ?? 'Select at least two numeric columns, then run the analysis again.') : 'Models are fitted to the X and Y chosen for the trend in your analysis.'}
      </EmptyState>
    )
  }
  const models = analysis.results.models
  if (!models) {
    return (
      <EmptyState icon={<Sigma className="size-7" />} title="This analysis has no model comparison yet"
        action={<Button variant="primary" busy={update.isPending} onClick={() => update.mutate(DEFAULTS)}>Compare models</Button>}>
        It was saved before model comparison was available. Your other results will not change.
        {update.isError && <span role="alert" className="mt-2 block text-danger">{update.error.message}</span>}
      </EmptyState>
    )
  }

  return (
    <div className="space-y-5" data-testid="models">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-xl font-semibold">{models.y} against {models.x}</h2>
        <OriginTag origin="calculated" />
        {dataset.is_sample && <SampleBadge />}
      </div>
      <p className="-mt-3 text-sm text-muted">
        {models.available && `${models.n} complete rows. `}To change X or Y, run the <Link className="underline underline-offset-2" to={analysisLink}>analysis</Link> again.
      </p>
      <SettingsForm key={JSON.stringify(models.settings)} models={models} busy={update.isPending} onApply={(s) => update.mutate(s)} />
      {update.isError && <ErrorState error={update.error} />}
      {!models.available ? <Notice>{models.reason}</Notice> : (
        <>
          <Notice tone="info">
            <strong>A close fit is not proof of a sound experiment or a true model.</strong> It does not check how the data were
            measured, show a physical mechanism, rule out other models or apply outside the measured range.
          </Notice>
          <Comparison models={models} />
          <div className="panel p-4">
            <AIAction key={`${analysis.id}-${JSON.stringify(models.settings)}`} projectId={project.id} label="Compare the models"
              request={{ action: 'explain_models', analysis_id: analysis.id }} />
          </div>
          <Residuals models={models} />
          <Rates models={models} />
          <details className="panel p-4 text-sm">
            <summary className="cursor-pointer font-semibold">How these models and diagnostics are calculated</summary>
            <dl className="mt-3 space-y-2">
              {Object.entries(models.methods).map(([name, text]) => (
                <div key={name}><dt className="font-medium capitalize">{name.replace(/_/g, ' ')}</dt><dd className="text-muted">{text}</dd></div>
              ))}
            </dl>
          </details>
        </>
      )}
    </div>
  )
}

function SettingsForm({ models, busy, onApply }: { models: Models; busy: boolean; onApply: (settings: ModelSettings) => void }) {
  const saved = models.settings
  const [asymptote, setAsymptote] = useState(saved.asymptote)
  const [split, setSplit] = useState(saved.split === null ? '' : String(saved.split))
  const [xUnit, setXUnit] = useState(saved.x_unit ?? '')
  const [yUnit, setYUnit] = useState(saved.y_unit ?? '')
  const badSplit = split.trim() !== '' && !Number.isFinite(Number(split))
  const next: ModelSettings = {
    asymptote, split: split.trim() === '' || badSplit ? null : Number(split), x_unit: xUnit.trim() || null, y_unit: yUnit.trim() || null,
  }
  const changed = JSON.stringify(next) !== JSON.stringify({ asymptote: saved.asymptote, split: saved.split, x_unit: saved.x_unit, y_unit: saved.y_unit })
  const midpoint = models.available ? formatNumber((models.x_min + models.x_max) / 2, 8) : ''

  return (
    <form className="panel p-4" aria-label="Model settings" noValidate onSubmit={(e: FormEvent) => { e.preventDefault(); if (changed && !badSplit) onApply(next) }}>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Field label="Decay approaches">
          {(id) => (
            <select id={id} className="input" value={asymptote} onChange={(e) => setAsymptote(e.target.value as ModelSettings['asymptote'])}>
              <option value="estimated">An estimated level C</option>
              <option value="zero">Zero (all y positive)</option>
            </select>
          )}
        </Field>
        <Field label="Early / late split (x)" hint="Choose from your research question. Blank uses the midpoint.">
          {(id) => <input id={id} className="input" inputMode="decimal" aria-invalid={badSplit} placeholder={midpoint && `Midpoint: ${midpoint}`} value={split} onChange={(e) => setSplit(e.target.value)} />}
        </Field>
        <Field label="Unit of x" hint={saved.x_unit ? undefined : models.units?.x.source}>
          {(id) => <input id={id} className="input" maxLength={30} placeholder={models.units?.x.label} value={xUnit} onChange={(e) => setXUnit(e.target.value)} />}
        </Field>
        <Field label="Unit of y" hint={saved.y_unit ? undefined : models.units?.y.source}>
          {(id) => <input id={id} className="input" maxLength={30} placeholder={models.units?.y.label} value={yUnit} onChange={(e) => setYUnit(e.target.value)} />}
        </Field>
      </div>
      {badSplit && <p role="alert" className="mt-2 text-sm text-danger">The split must be a number.</p>}
      <div className="mt-3 flex flex-wrap items-center justify-end gap-2">
        <span className="mr-auto text-xs text-muted">Saved with this analysis and used by the interpreter and report.</span>
        <Button disabled={busy || JSON.stringify(saved) === JSON.stringify(DEFAULTS)} onClick={() => onApply(DEFAULTS)}>Reset to defaults</Button>
        <Button type="submit" variant="primary" busy={busy} disabled={!changed || badSplit}>Update comparison</Button>
      </div>
    </form>
  )
}

const ciText = (ci: [number, number] | null) => (ci ? `${formatNumber(ci[0])} to ${formatNumber(ci[1])}` : 'not available')

function FitCard({ name, fit }: { name: ModelName; fit: ModelFit }) {
  const title = name === 'linear' ? 'Linear model' : 'Exponential decay model'
  return (
    <section className="rounded-[10px] border border-line p-3" aria-label={title}>
      <h4 className="flex items-center gap-2 font-semibold">
        <span aria-hidden className={cx('inline-block w-5 border-t-[3px]', name === 'linear' && 'border-dashed')} style={{ borderColor: MODEL_STYLE[name].color }} />
        {title}
      </h4>
      {!fit.available ? <div className="mt-2"><Notice>{fit.reason}</Notice></div> : (
        <>
          <p className="mt-2 break-words text-sm tabular-nums">{fit.equation}</p>
          <dl className="mt-3 grid grid-cols-2 gap-2 text-sm">
            {([['RMSE', fit.rmse], ['R²', fit.r_squared], ['Residual std. error', fit.residual_std_error], ['AICc', fit.aicc], ['Rows (n)', fit.n], ['Fitted parameters', fit.parameter_count], ...(fit.half_life ? [['Half-life (x units)', fit.half_life]] : [])] as [string, number | null][]).map(([label, value]) => (
              <div key={label} className="rounded-md bg-subtle px-2.5 py-1.5">
                <dt className="text-xs text-muted">{label}</dt>
                <dd className="font-semibold tabular-nums">{formatNumber(value, label === 'R²' ? 5 : 4)}</dd>
              </div>
            ))}
          </dl>
          <ul className="mt-3 space-y-2 text-sm">
            {fit.parameters.map((p) => (
              <li key={p.name} className="border-t border-line pt-2">
                <span className="font-medium">{p.label}:</span> <span className="tabular-nums">{formatNumber(p.value)}</span> <span className="text-muted">{p.unit}</span>
                <span className="block text-xs text-muted">Std. error {formatNumber(p.std_error, 3)}; approx. 95% CI {ciText(p.ci95)}</span>
              </li>
            ))}
          </ul>
          {fit.notes.map((n) => <div key={n} className="mt-2"><Notice>{n}</Notice></div>)}
        </>
      )}
    </section>
  )
}

function Comparison({ models }: { models: Models }) {
  const [visible, setVisible] = useState({ linear: true, exponential: true })
  return (
    <section className="panel space-y-4 p-4" aria-labelledby="comparison-title">
      <h3 id="comparison-title" className="text-lg font-semibold">1. Model comparison</h3>
      <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
        {MODELS.map((m) => <FitCard key={m} name={m} fit={models[m]} />)}
      </div>
      <div>
        <div className="mb-1 flex flex-wrap gap-4 text-sm" role="group" aria-label="Fitted curves shown">
          {MODELS.filter((m) => models[m].available).map((m) => (
            <label key={m} className="flex items-center gap-1.5">
              <input type="checkbox" className="size-4 accent-[var(--color-accent)]" checked={visible[m]} onChange={(e) => setVisible((v) => ({ ...v, [m]: e.target.checked }))} />
              Show {MODEL_STYLE[m].label.toLowerCase()} fit
            </label>
          ))}
        </div>
        <FitChart models={models} visible={visible} />
        <p className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted">
          <span><span aria-hidden className="mr-1.5 inline-block size-2 rounded-full bg-chart-data" />Observed values</span>
          <span><span aria-hidden className="mr-1.5 inline-block w-4 border-t-2 border-dashed border-chart-reference align-middle" />Linear prediction</span>
          {models.exponential.available && <span><span aria-hidden className="mr-1.5 inline-block w-4 border-t-2 border-chart-model align-middle" />Exponential prediction</span>}
        </p>
      </div>
      <div className="text-sm">
        <h4 className="font-semibold">What the diagnostics say about these rows</h4>
        <ul className="mt-1 list-disc space-y-1 pl-5">{models.comparison.statements.map((s) => <li key={s}>{s}</li>)}</ul>
        <p className="mt-2 text-xs text-muted">Confidence intervals are approximate. They assume the fitted form and independent errors of constant size.</p>
      </div>
    </section>
  )
}

const PAGE = 10

function Residuals({ models }: { models: Models }) {
  const available = MODELS.filter((m) => models[m].available)
  const [against, setAgainst] = useState<'x' | 'predicted'>('x')
  const [view, setView] = useState<'residual' | 'actual'>('residual')
  const [highlight, setHighlight] = useState(true)
  const [page, setPage] = useState(0)
  // one shared scale, so a model with smaller errors visibly has smaller errors
  const limit = niceLimit(1.05 * Math.max(...available.flatMap((m) => residualRows(models.points, m).map((r) => Math.abs(r.residual))), 1e-12))

  const header = ['Row', models.x, `Actual ${models.y}`, ...available.flatMap((m) => [`${MODEL_STYLE[m].label} predicted`, `${MODEL_STYLE[m].label} residual`])]
  const rows = models.points.map((p) => [p.row, p.x, p.actual, ...available.flatMap((m) => {
    const predicted = p[`${m}_predicted`] as number
    return [predicted, p.actual - predicted]
  })])

  return (
    <section className="panel space-y-4 p-4" aria-labelledby="residual-title">
      <h3 id="residual-title" className="text-lg font-semibold">2. Residual analysis</h3>
      <p className="max-w-3xl text-sm text-muted">
        A residual is the actual value minus the model's prediction. A single score such as R² can look high while the model is
        systematically wrong. If a model has captured the shape of the data, residuals should scatter around zero without a pattern.
        Curves, long runs on one side or a changing spread suggest something is missing. Patternless residuals still do not prove
        that the model or the experiment is right.
      </p>
      <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
        <div className="flex gap-1.5" role="group" aria-label="Plot type">
          {([['residual', 'Residual plot'], ['actual', 'Actual vs predicted']] as const).map(([id, label]) => (
            <button key={id} type="button" aria-pressed={view === id} onClick={() => setView(id)} className={cx('btn btn-sm', view === id ? 'btn-primary' : 'btn-secondary')}>{label}</button>
          ))}
        </div>
        {view === 'residual' && (
          <>
            <label className="flex items-center gap-2 text-sm">Plot against
              <select className="input !w-auto !py-1" value={against} onChange={(e) => setAgainst(e.target.value as 'x' | 'predicted')}>
                <option value="x">{models.x}</option>
                <option value="predicted">Predicted value</option>
              </select>
            </label>
            <label className="flex items-center gap-1.5 text-sm">
              <input type="checkbox" className="size-4 accent-[var(--color-accent)]" checked={highlight} onChange={(e) => setHighlight(e.target.checked)} />
              Highlight flagged points
            </label>
          </>
        )}
      </div>

      <div className="grid grid-cols-1 gap-4 xl:grid-cols-2">
        {available.map((m) => {
          const diagnostic = models.residuals[m]!
          return (
            <section key={m} aria-label={`${MODEL_STYLE[m].label} residuals`} className="min-w-0 rounded-[10px] border border-line p-3">
              <h4 className="font-semibold">{MODEL_STYLE[m].label}</h4>
              {view === 'residual'
                ? <ResidualChart models={models} model={m} against={against} limit={limit} highlight={new Set(highlight ? diagnostic.highlight_rows : [])} />
                : <ActualVsPredictedChart models={models} model={m} />}
              {!diagnostic.screened ? <p className="mt-2 text-sm text-muted">{diagnostic.reason}</p>
                : diagnostic.flags.length === 0 ? <p className="mt-2 text-sm">No systematic pattern was flagged. This does not show that the model is correct.</p>
                : (
                  <div className="mt-2">
                    <Notice>
                      <p className="font-semibold">Possible systematic pattern</p>
                      <ul className="mt-1 list-disc space-y-1 pl-4">{diagnostic.flags.map((f) => <li key={f.code}>{f.message}</li>)}</ul>
                    </Notice>
                  </div>
                )}
            </section>
          )
        })}
      </div>
      <p className="text-xs text-muted">
        {view === 'residual'
          ? 'Both residual plots use the same vertical scale. Orange diamonds mark long same-sign runs and unusually large residuals. These flags are rules of thumb, not statistical tests.'
          : 'Points on the dashed line are predicted exactly.'}
        {models.points_shown < models.n && ` Plots and table show ${models.points_shown} evenly spaced rows of ${models.n}; all rows are used in calculations.`}
      </p>

      <details>
        <summary className="cursor-pointer text-sm font-semibold">Actual and predicted values</summary>
        <ScrollRegion label="Actual and predicted values table" className="mt-2">
          <table className="w-full text-sm">
            <thead className="bg-subtle"><tr>{header.map((h) => <th key={h} scope="col" className="whitespace-nowrap px-3 py-2 text-right font-semibold">{h}</th>)}</tr></thead>
            <tbody className="divide-y divide-line">
              {rows.slice(page * PAGE, (page + 1) * PAGE).map((row) => (
                <tr key={row[0]}>{row.map((value, i) => <td key={i} className="px-3 py-1.5 text-right">{i < 3 ? String(value) : formatNumber(value, 5)}</td>)}</tr>
              ))}
            </tbody>
          </table>
        </ScrollRegion>
        <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-sm">
          <span className="text-muted">Showing {page * PAGE + 1}–{Math.min((page + 1) * PAGE, rows.length)} of {rows.length}</span>
          <span className="flex gap-2">
            <Button small disabled={page === 0} onClick={() => setPage((p) => p - 1)}>Previous</Button>
            <Button small disabled={(page + 1) * PAGE >= rows.length} onClick={() => setPage((p) => p + 1)}>Next</Button>
            <Button small onClick={() => downloadBlob(`${safeFilename(`${models.y}-residuals`)}.csv`, new Blob([toCsv([header, ...rows])], { type: 'text/csv' }))}>
              <Download className="size-3.5" aria-hidden />CSV
            </Button>
          </span>
        </div>
      </details>
    </section>
  )
}

function RateCard({ interval, unit }: { interval: IntervalRate; unit: string }) {
  return (
    <section className="rounded-[10px] border border-line p-3 text-sm" aria-label={interval.label}>
      <h4 className="flex items-center gap-2 font-semibold">
        <span aria-hidden className="inline-block w-5 border-t-[3px]" style={{ borderColor: interval.label.startsWith('Early') ? 'var(--color-chart-early)' : 'var(--color-chart-late)' }} />
        {interval.label}
      </h4>
      <p className="text-muted">
        Definition: {interval.definition}. Rows (n): {interval.n}
        {interval.x_start !== null && `. Observed x from ${formatNumber(interval.x_start, 8)} to ${formatNumber(interval.x_end, 8)}`}
      </p>
      {!interval.available ? <div className="mt-2"><Notice>{interval.reason}</Notice></div> : (
        <>
          <p className="mt-2"><span className="font-display text-2xl font-semibold">{formatNumber(interval.rate)}</span> <span className="text-muted">{unit}</span></p>
          <p className="text-muted">
            {interval.ci95 ? `95% CI ${ciText(interval.ci95)}; std. error ${formatNumber(interval.std_error, 3)}` : `No confidence interval. ${interval.ci_reason}`}
          </p>
        </>
      )}
    </section>
  )
}

function Rates({ models }: { models: Models }) {
  const { rates } = models
  return (
    <section className="panel space-y-3 p-4" aria-labelledby="rates-title">
      <h3 id="rates-title" className="text-lg font-semibold">3. Early and late rates</h3>
      <p className="text-sm text-muted">
        Each rate is the slope of a straight line fitted within one interval, in {rates.unit}.
        {rates.split !== null && ` Split at x = ${formatNumber(rates.split, 8)} (${rates.split_source}). No row is in both intervals.`}
      </p>
      {!rates.available && <Notice>{rates.reason}</Notice>}
      {rates.early && rates.late && (
        <>
          <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
            <RateCard interval={rates.early} unit={rates.unit} />
            <RateCard interval={rates.late} unit={rates.unit} />
          </div>
          <RateChart models={models} />
        </>
      )}
      <ul className="list-disc space-y-1 pl-5 text-sm">{rates.statements.map((s) => <li key={s}>{s}</li>)}</ul>
      {rates.available && <p className="text-xs text-muted">Intervals assume a straight line within each interval and independent errors. Curvature inside an interval also widens them.</p>}
    </section>
  )
}
