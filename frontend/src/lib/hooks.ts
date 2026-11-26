import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useSearchParams } from 'react-router-dom'
import { api } from './api'

/** The dataset chosen in the URL (?dataset=ID), defaulting to the newest upload. */
export function useDatasets(projectId: number) {
  const query = useQuery({ queryKey: ['datasets', projectId], queryFn: () => api.datasets(projectId) })
  const [params, setParams] = useSearchParams()
  const requested = Number(params.get('dataset'))
  const datasets = query.data ?? []
  const selected = datasets.find((d) => d.id === requested) ?? datasets[datasets.length - 1]
  const select = (id: number) => setParams({ dataset: String(id) }, { replace: true })
  return { query, datasets, selected, select }
}

export const useAnalyses = (datasetId: number | undefined) =>
  useQuery({
    queryKey: ['analyses', datasetId],
    queryFn: () => api.analyses(datasetId!),
    enabled: datasetId !== undefined,
    refetchOnMount: 'always', // "stale" interpretation flags depend on edits made on other tabs
  })

/** Refresh project counts, sidebar and dashboard after anything changes. */
export function useRefreshSummaries() {
  const client = useQueryClient()
  return () => {
    for (const key of ['project', 'projects', 'dashboard']) client.invalidateQueries({ queryKey: [key] })
  }
}
