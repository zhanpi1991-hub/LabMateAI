import { Database } from 'lucide-react'
import { Link } from 'react-router-dom'
import type { useDatasets } from '../lib/hooks'
import { EmptyState, ErrorState, SampleBadge, Spinner } from './ui'
import type { Dataset } from '../lib/types'

type State = ReturnType<typeof useDatasets>

export function DatasetPicker({ state }: { state: State }) {
  const { datasets, selected, select } = state
  if (!selected) return null
  return (
    <div className="flex min-w-0 max-w-full flex-wrap items-center gap-2">
      <label htmlFor="dataset-picker" className="text-sm font-medium">Dataset</label>
      <select id="dataset-picker" className="input !w-auto max-w-full" value={selected.id} onChange={(e) => select(Number(e.target.value))}>
        {datasets.map((d) => <option key={d.id} value={d.id}>{d.filename} ({d.meta.row_count} rows, #{d.id})</option>)}
      </select>
      {selected.is_sample && <SampleBadge />}
    </div>
  )
}

/** Loading, error and "no data yet" states shared by the analysis-dependent tabs. */
export function WithDataset({ projectId, state, children }: {
  projectId: number; state: State; children: (dataset: Dataset) => React.ReactNode
}) {
  if (state.query.isPending) return <Spinner label="Loading datasets" />
  if (state.query.isError) return <ErrorState error={state.query.error} onRetry={() => state.query.refetch()} />
  if (!state.selected) {
    return (
      <EmptyState icon={<Database className="size-7" />} title="No data yet"
        action={<Link className="btn btn-primary" to={`/app/projects/${projectId}/data`}>Upload a CSV file</Link>}>
        Upload your experimental measurements before running this step.
      </EmptyState>
    )
  }
  return <>{children(state.selected)}</>
}
