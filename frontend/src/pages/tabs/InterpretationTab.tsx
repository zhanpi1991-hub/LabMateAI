import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { RefreshCw, Sparkles } from 'lucide-react'
import { useState, type ReactNode } from 'react'
import { Link } from 'react-router-dom'
import { DatasetPicker, WithDataset } from '../../components/DatasetPicker'
import { OriginTag, originOf, ProvenanceNotice, type Origin } from '../../components/provenance'
import { Button, EmptyState, ErrorState, Notice, Spinner } from '../../components/ui'
import { api } from '../../lib/api'
import { formatDateTime } from '../../lib/format'
import { useAnalyses, useDatasets, useRefreshSummaries } from '../../lib/hooks'
import type { Dataset, InterpretationContent, Project, Provenance } from '../../lib/types'

export default function InterpretationTab({ project }: { project: Project }) {
  const state = useDatasets(project.id)
  return (
    <WithDataset projectId={project.id} state={state}>
      {(dataset) => (
        <div className="space-y-4">
          <DatasetPicker state={state} />
          <Interpreter key={dataset.id} project={project} dataset={dataset} />
        </div>
      )}
    </WithDataset>
  )
}

function Interpreter({ project, dataset }: { project: Project; dataset: Dataset }) {
  const analyses = useAnalyses(dataset.id)
  const status = useQuery({ queryKey: ['ai-status'], queryFn: api.aiStatus }).data
  const client = useQueryClient()
  const refresh = useRefreshSummaries()
  const [chartContext, setChartContext] = useState('')
  const analysis = analyses.data?.[0]
  const run = useMutation({
    mutationFn: () => api.interpret(analysis!.id, chartContext),
    onSuccess: async () => {
      await client.invalidateQueries({ queryKey: ['analyses', dataset.id] })
      refresh()
    },
  })

  if (analyses.isPending) return <Spinner label="Loading analysis" />
  if (analyses.isError) return <ErrorState error={analyses.error} onRetry={() => analyses.refetch()} />
  if (!analysis) {
    return (
      <EmptyState title="Run the analysis first" action={<Link className="btn btn-primary" to={`/app/projects/${project.id}/analysis?dataset=${dataset.id}`}>Go to Analysis</Link>}>
        Interpretation works from calculated results, so there must be an analysis to interpret.
      </EmptyState>
    )
  }

  const trend = analysis.results.trend
  const result = analysis.interpretation
  return (
    <div className="space-y-4">
      <section className="panel space-y-3 p-4">
        <div className="grid gap-4 md:grid-cols-2">
          <div className="text-sm">
            <p className="font-semibold">Research question</p>
            <p className="text-muted">{project.research_question || 'Not recorded.'}</p>
            <p className="mt-2 font-semibold">Hypothesis</p>
            <p className="text-muted">{project.hypothesis || 'Not recorded. Without one, the verdict will be inconclusive.'}</p>
          </div>
          <label className="text-sm font-medium">Chart you are looking at (optional context)
            <select className="input mt-1" value={chartContext} onChange={(e) => setChartContext(e.target.value)}>
              <option value="">None selected</option>
              {trend?.available && <option value={`Scatter plot of ${trend.y} against ${trend.x}`}>Scatter plot of {trend.y} against {trend.x}</option>}
              {trend?.available && <option value={`Line chart of ${trend.y} against ${trend.x}`}>Line chart of {trend.y} against {trend.x}</option>}
              {analysis.results.numeric_columns.map((c) => <option key={c} value={`Histogram of ${c}`}>Histogram of {c}</option>)}
            </select>
            <span className="mt-2 block text-xs font-normal text-muted">
              Uses the analysis run {formatDateTime(analysis.created_at)}.{' '}
              {status?.live ? 'Sends summary statistics, fit results, column and project text, and any flagged outlier values to your AI provider. The full data table is not sent.' : 'Live AI is unavailable, so this produces a labelled rule-based summary.'}
            </span>
          </label>
        </div>
        <Button variant="primary" busy={run.isPending} onClick={() => run.mutate()}>
          {result ? <RefreshCw className="size-4" aria-hidden /> : <Sparkles className="size-4" aria-hidden />}
          {status?.live ? (result ? 'Interpret again' : 'Request AI interpretation') : (result ? 'Summarize again' : 'Create offline summary')}
        </Button>
        {run.isError && <ErrorState error={run.error} />}
      </section>
      {run.isPending && <Spinner label="Interpreting calculated results" />}
      {result?.stale && !run.isPending && (
        <div role="alert">
          <Notice>
            <strong>This interpretation is out of date.</strong> The research question, hypothesis or column notes changed after it
            was written, so its verdict may not apply to what is shown above. It will be left out of new reports until you run it again.
          </Notice>
        </div>
      )}
      {result && !run.isPending && <InterpretationView content={result.content} provenance={result.provenance} />}
    </div>
  )
}

const VERDICTS = {
  supports: { label: 'Observations support the hypothesis', style: 'border-accent bg-accent-soft' },
  contradicts: { label: 'Observations contradict the hypothesis', style: 'border-danger bg-danger-soft' },
  inconclusive: { label: 'Inconclusive', style: 'border-warn bg-warn-soft' },
}

function Block({ title, origin, originLabel, children }: { title: string; origin: Origin; originLabel?: string; children: ReactNode }) {
  return (
    <section className="panel p-4">
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <h3 className="font-semibold">{title}</h3>
        <OriginTag origin={origin} label={originLabel} />
      </div>
      <div className="text-sm leading-6">{children}</div>
    </section>
  )
}

const List = ({ items }: { items: string[] }) => <ul className="list-disc space-y-1 pl-5">{items.map((item, i) => <li key={i}>{item}</li>)}</ul>

export function InterpretationView({ content, provenance }: { content: InterpretationContent; provenance: Provenance }) {
  const origin = originOf(provenance)
  const written = origin === 'ai' ? 'AI interpretation' : 'Offline rule-based'
  const verdict = VERDICTS[content.hypothesis_assessment.verdict]
  return (
    <div className="space-y-4" data-testid="interpretation">
      <ProvenanceNotice provenance={provenance} />
      <section className={`rounded-[10px] border-l-4 p-4 ${verdict.style}`}>
        <h3 className="font-semibold">Hypothesis assessment: {verdict.label}</h3>
        <p className="mt-1 text-sm">{content.hypothesis_assessment.reasoning}</p>
        <p className="mt-2 text-xs text-muted">No verdict here means a hypothesis is proven.</p>
      </section>
      <Block title="Summary" origin={origin} originLabel={written}><p>{content.summary}</p></Block>
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        <Block title="What the observations show" origin={origin} originLabel={origin === 'ai' ? 'AI restatement of results' : 'From calculated values'}><List items={content.observations} /></Block>
        <Block title="Relationships between variables" origin={origin} originLabel={written}><List items={content.variable_relationships} /></Block>
        <Block title="Possible interpretation" origin={origin} originLabel={written}><p>{content.possible_interpretation}</p></Block>
        <Block title="Alternative explanations" origin={origin} originLabel={written}><List items={content.alternative_explanations} /></Block>
        <Block title="Potential experimental errors" origin="limitation"><List items={content.potential_experimental_errors} /></Block>
        <Block title="Limitations and uncertainty" origin="limitation"><List items={content.limitations} /><p className="mt-2 border-t border-line pt-2"><strong>Uncertainty:</strong> {content.uncertainty}</p></Block>
      </div>
      {Boolean(content.model_and_residual_notes?.length) && (
        <Block title="What the models and residuals might mean" origin={origin} originLabel={written}><List items={content.model_and_residual_notes!} /></Block>
      )}
      <Block title="Suggested follow-ups and additional measurements" origin={origin} originLabel={written}><List items={content.follow_up_experiments} /></Block>
    </div>
  )
}
