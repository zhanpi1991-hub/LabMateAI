import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { FileUp, Loader2, Trash2 } from 'lucide-react'
import { useEffect, useState, type DragEvent } from 'react'
import { Link } from 'react-router-dom'
import { DatasetPicker } from '../../components/DatasetPicker'
import { OriginTag } from '../../components/provenance'
import { Button, ConfirmDialog, cx, ErrorState, Notice, ScrollRegion, Spinner, useToast } from '../../components/ui'
import { api } from '../../lib/api'
import { useDatasets, useRefreshSummaries } from '../../lib/hooks'
import type { Dataset, Project } from '../../lib/types'
import { useUnsavedGuard } from '../../lib/useUnsavedGuard'

const PAGE = 15

export default function DataTab({ project }: { project: Project }) {
  const state = useDatasets(project.id)
  const client = useQueryClient()
  const refresh = useRefreshSummaries()
  const toast = useToast()
  const limits = useQuery({ queryKey: ['ai-status'], queryFn: api.aiStatus }).data?.limits
  const maxMb = limits?.max_upload_mb ?? 5
  const [dragging, setDragging] = useState(false)
  const [localError, setLocalError] = useState<Error | null>(null)
  const [removing, setRemoving] = useState<Dataset | null>(null)

  const upload = useMutation({
    mutationFn: (file: File) => api.upload(project.id, file),
    onSuccess: async (dataset) => {
      await client.invalidateQueries({ queryKey: ['datasets', project.id] })
      state.select(dataset.id)
      refresh()
      toast(`Uploaded ${dataset.filename}`)
    },
  })
  const remove = useMutation({
    mutationFn: (dataset: Dataset) => api.deleteDataset(dataset.id),
    onSuccess: () => {
      client.invalidateQueries({ queryKey: ['datasets', project.id] })
      refresh()
      setRemoving(null)
      toast('Dataset deleted')
    },
    onError: (error) => toast(error.message, 'error'),
  })

  const accept = (file: File | undefined) => {
    if (!file || upload.isPending) return
    upload.reset()
    // quick client-side checks; the server validates everything again
    if (!file.name.toLowerCase().endsWith('.csv')) return setLocalError(new Error('Only .csv files are supported.'))
    if (file.size > maxMb * 1024 * 1024) return setLocalError(new Error(`File is too large. The limit is ${maxMb} MB.`))
    setLocalError(null)
    upload.mutate(file)
  }
  const drop = (event: DragEvent) => {
    event.preventDefault()
    setDragging(false)
    accept(event.dataTransfer.files[0])
  }

  return (
    <div className="space-y-5">
      <label
        onDragOver={(e) => { e.preventDefault(); setDragging(true) }} onDragLeave={() => setDragging(false)} onDrop={drop}
        className={cx('flex cursor-pointer flex-col items-center rounded-[10px] border-2 border-dashed px-4 py-7 text-center focus-within:border-accent', dragging ? 'border-accent bg-accent-soft' : 'border-line bg-surface hover:border-accent/60')}>
        {upload.isPending ? <Loader2 className="size-7 animate-spin text-accent" aria-hidden /> : <FileUp className="size-7 text-accent" aria-hidden />}
        <span className="mt-2 font-semibold">{upload.isPending ? 'Checking and uploading…' : 'Drop a CSV file here, or click to choose one'}</span>
        <span className="mt-1 text-sm text-muted">
          A header row and one measurement per row. Up to {maxMb} MB, {(limits?.max_rows ?? 50000).toLocaleString()} rows and {limits?.max_columns ?? 100} columns.
        </span>
        <input type="file" accept=".csv,text/csv" className="sr-only" aria-label="Upload CSV file" disabled={upload.isPending}
          onChange={(e) => { accept(e.target.files?.[0]); e.target.value = '' }} />
      </label>
      {(localError || upload.isError) && <ErrorState error={localError ?? upload.error} />}

      {state.query.isPending ? <Spinner label="Loading datasets" />
        : state.query.isError ? <ErrorState error={state.query.error} onRetry={() => state.query.refetch()} />
        : !state.selected ? <p className="text-center text-sm text-muted">No datasets yet. Your uploaded files will appear here.</p>
        : (
          <>
            <div className="flex flex-wrap items-center justify-between gap-3">
              <DatasetPicker state={state} />
              <div className="flex gap-2">
                <Button variant="danger" small onClick={() => setRemoving(state.selected!)}><Trash2 className="size-3.5" aria-hidden />Delete dataset</Button>
                <Link className="btn btn-primary btn-sm" to={`/app/projects/${project.id}/analysis?dataset=${state.selected.id}`}>Analyze this dataset</Link>
              </div>
            </div>
            <DatasetDetails key={state.selected.id} dataset={state.selected} />
          </>
        )}

      {removing && (
        <ConfirmDialog title="Delete dataset?" confirmLabel="Delete dataset" busy={remove.isPending}
          message={`“${removing.filename}” and its analyses will be permanently deleted.`}
          onCancel={() => setRemoving(null)} onConfirm={() => remove.mutate(removing)} />
      )}
    </div>
  )
}

function DatasetDetails({ dataset }: { dataset: Dataset }) {
  const [page, setPage] = useState(0)
  const preview = useQuery({
    queryKey: ['preview', dataset.id, page],
    queryFn: () => api.preview(dataset.id, page * PAGE, PAGE),
    placeholderData: (previous) => previous,
  })
  const { meta } = dataset
  const missing = meta.columns.reduce((sum, c) => sum + c.missing, 0)

  return (
    <div className="space-y-5">
      <dl className="panel grid grid-cols-2 divide-line sm:grid-cols-4 sm:divide-x">
        {[['Rows', meta.row_count], ['Columns', meta.column_count], ['Missing values', missing], ['Duplicate rows', meta.duplicate_rows]].map(([label, value]) => (
          <div key={label} className="px-4 py-3">
            <dt className="text-xs text-muted">{label}</dt>
            <dd className="font-display text-2xl font-semibold tabular-nums">{Number(value).toLocaleString()}</dd>
          </div>
        ))}
      </dl>
      {meta.warnings.length > 0 && <Notice>{meta.warnings.map((w) => <p key={w}>{w}</p>)}</Notice>}

      <section className="panel overflow-hidden" aria-labelledby="preview-title">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-4 py-3">
          <h2 id="preview-title" className="font-semibold">Data preview</h2>
          <OriginTag origin="observed" label={dataset.is_sample ? 'Simulated sample values' : undefined} />
        </div>
        {preview.isPending ? <Spinner label="Loading preview" /> : preview.isError ? <div className="p-4"><ErrorState error={preview.error} onRetry={() => preview.refetch()} /></div> : (
          <>
            <ScrollRegion label="Data preview table">
              <table className="w-full text-sm">
                <thead className="bg-subtle text-left">
                  <tr>
                    <th scope="col" className="w-14 px-4 py-2 text-xs font-medium text-muted">Row</th>
                    {preview.data.columns.map((c) => <th key={c} scope="col" className="whitespace-nowrap px-4 py-2 font-semibold">{c}</th>)}
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {preview.data.rows.map((row, i) => (
                    <tr key={preview.data.offset + i}>
                      <td className="px-4 py-1.5 text-xs text-muted">{preview.data.offset + i + 1}</td>
                      {preview.data.columns.map((c) => (
                        <td key={c} className="max-w-72 truncate whitespace-nowrap px-4 py-1.5">
                          {row[c] === null ? <span className="rounded bg-warn-soft px-1.5 text-xs text-warn">missing</span> : String(row[c])}
                        </td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </ScrollRegion>
            <div className="flex items-center justify-between gap-2 border-t border-line px-4 py-2 text-sm">
              <span className="text-muted">Rows {preview.data.offset + 1}–{preview.data.offset + preview.data.rows.length} of {preview.data.total.toLocaleString()}</span>
              <span className="flex gap-2">
                <Button small disabled={page === 0} onClick={() => setPage((p) => p - 1)}>Previous</Button>
                <Button small disabled={(page + 1) * PAGE >= preview.data.total} onClick={() => setPage((p) => p + 1)}>Next</Button>
              </span>
            </div>
          </>
        )}
      </section>

      <ColumnEditor dataset={dataset} />
    </div>
  )
}

function ColumnEditor({ dataset }: { dataset: Dataset }) {
  const client = useQueryClient()
  const toast = useToast()
  const saved = () => Object.fromEntries(dataset.meta.columns.map((c) => [c.name, c.description]))
  const [values, setValues] = useState<Record<string, string>>(saved)
  useEffect(() => setValues(saved()), [dataset.id]) // eslint-disable-line
  const dirty = dataset.meta.columns.some((c) => (values[c.name] ?? '') !== c.description)
  useUnsavedGuard(dirty)
  const save = useMutation({
    mutationFn: () => api.describeColumns(dataset.id, values),
    onSuccess: () => { client.invalidateQueries({ queryKey: ['datasets', dataset.project_id] }); toast('Column descriptions saved') },
    onError: (error) => toast(error.message, 'error'),
  })
  return (
    <section className="panel p-4" aria-labelledby="columns-title">
      <h2 id="columns-title" className="font-semibold">Columns</h2>
      <p className="text-sm text-muted">Describe each column, including units and how it was measured. The interpreter uses these notes.</p>
      <ul className="mt-3 divide-y divide-line">
        {dataset.meta.columns.map((c) => (
          <li key={c.name} className="grid items-center gap-2 py-2 sm:grid-cols-[minmax(0,15rem)_1fr]">
            <div className="min-w-0">
              <p className="truncate text-sm font-semibold" title={c.name}>{c.name}</p>
              <p className="text-xs text-muted">{c.type}, {c.unique} distinct{c.missing ? `, ${c.missing} missing` : ''}</p>
            </div>
            <input className="input" aria-label={`Description of ${c.name}`} maxLength={500} placeholder="Units and measurement method"
              value={values[c.name] ?? ''} onChange={(e) => setValues((v) => ({ ...v, [c.name]: e.target.value }))} />
          </li>
        ))}
      </ul>
      <div className="mt-3 flex justify-end">
        <Button disabled={!dirty} busy={save.isPending} onClick={() => save.mutate()}>Save descriptions</Button>
      </div>
    </section>
  )
}
