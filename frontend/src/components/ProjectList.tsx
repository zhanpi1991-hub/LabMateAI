import { useMutation, useQuery } from '@tanstack/react-query'
import { Play, Trash2 } from 'lucide-react'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../lib/api'
import { formatDate } from '../lib/format'
import { useRefreshSummaries } from '../lib/hooks'
import type { Project } from '../lib/types'
import { nextStage, stages } from '../lib/workflow'
import { ProjectDialog } from './ProjectDialog'
import { STATUS_LABELS } from './ProjectForm'
import { Button, ConfirmDialog, cx, ErrorState, SampleBadge, Spinner, useToast } from './ui'

export function StatusBadge({ status }: { status: Project['status'] }) {
  const tone = status === 'completed' ? 'bg-ok-soft text-ok' : status === 'planning' ? 'bg-subtle text-muted' : 'bg-accent-soft text-accent'
  return <span className={cx('inline-flex items-center rounded px-1.5 py-0.5 text-xs font-semibold', tone)}>{STATUS_LABELS[status]}</span>
}

/** One row per project, showing how far its research workflow has actually got. */
export function ProjectList({ projects, label }: { projects: Project[]; label: string }) {
  const refresh = useRefreshSummaries()
  const toast = useToast()
  const [removing, setRemoving] = useState<Project | null>(null)
  const remove = useMutation({
    mutationFn: (project: Project) => api.deleteProject(project.id),
    onSuccess: () => { refresh(); setRemoving(null); toast('Project deleted') },
    onError: (error) => toast(error.message, 'error'),
  })

  return (
    <>
      <ul className="panel divide-y divide-line" aria-label={label}>
        {projects.map((p) => {
          const all = stages(p)
          const done = all.filter((s) => s.done).length
          const next = nextStage(p)
          return (
            <li key={p.id} className="flex items-start gap-2 p-4 hover:bg-subtle">
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <Link to={`/app/projects/${p.id}`} className="break-words font-display text-base font-semibold text-heading hover:text-accent hover:underline">{p.title}</Link>
                  <StatusBadge status={p.status} />
                  {p.is_sample && <SampleBadge />}
                </div>
                <p className="mt-0.5 line-clamp-2 break-words text-sm text-muted">{p.research_question || 'No research question yet.'}</p>
                <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted">
                  <span className="flex items-center gap-1.5">
                    <span aria-hidden className="flex gap-0.5">{all.map((s) => <span key={s.key} className={cx('h-1.5 w-4 rounded-sm', s.done ? 'bg-primary' : 'bg-line-strong')} />)}</span>
                    {done} of {all.length} stages recorded
                  </span>
                  <span>Updated {formatDate(p.updated_at)}</span>
                  {p.field && <span>{p.field}</span>}
                  {next && <Link to={`/app/projects/${p.id}${next.slug && `/${next.slug}`}`} className="py-1 font-semibold text-accent hover:underline">Next: {next.action}</Link>}
                </div>
              </div>
              <Button variant="ghost" small aria-label={`Delete project ${p.title}`} onClick={() => setRemoving(p)}><Trash2 className="size-4" aria-hidden /></Button>
            </li>
          )
        })}
      </ul>
      {removing && (
        <ConfirmDialog title="Delete project?" confirmLabel="Delete project" busy={remove.isPending}
          message={`“${removing.title}” and its datasets, analyses, planning worksheets and reports will be permanently deleted.`}
          onCancel={() => setRemoving(null)} onConfirm={() => remove.mutate(removing)} />
      )}
    </>
  )
}

export function useCreateProject() {
  const navigate = useNavigate()
  const toast = useToast()
  const refresh = useRefreshSummaries()
  const [open, setOpen] = useState(false)
  const create = useMutation({
    mutationFn: api.createProject,
    onSuccess: (project) => {
      refresh()
      setOpen(false)
      toast('Research project created')
      navigate(`/app/projects/${project.id}`)
    },
  })
  return {
    open: () => { create.reset(); setOpen(true) },
    dialog: open && (
      <ProjectDialog title="Create new research" submitLabel="Create project" busy={create.isPending} error={create.error}
        onSubmit={(value) => create.mutate(value)} onClose={() => setOpen(false)} />
    ),
  }
}

const SAMPLE_BUTTONS: Record<string, string> = { cooling: 'Load demo project', spring: 'Load spring sample' }

/** The bundled sample projects. Their data is simulated and labelled everywhere it appears. */
export function Samples() {
  const navigate = useNavigate()
  const toast = useToast()
  const refresh = useRefreshSummaries()
  const samples = useQuery({ queryKey: ['samples'], queryFn: api.samples })
  const load = useMutation({
    mutationFn: (key: string) => api.createDemo(key),
    onSuccess: (project) => {
      refresh()
      toast('Sample project created with simulated data')
      navigate(`/app/projects/${project.id}`)
    },
    onError: (error) => toast(error.message, 'error'),
  })
  if (samples.isPending) return <Spinner label="Loading samples" />
  if (samples.isError) return <ErrorState error={samples.error} onRetry={() => samples.refetch()} />
  return (
    <section aria-labelledby="samples-title" className="space-y-3">
      <div className="flex flex-wrap items-center gap-2">
        <h2 id="samples-title" className="text-lg font-semibold text-heading">Sample projects</h2>
        <SampleBadge />
        <p className="w-full text-sm text-muted">For learning the workflow. Their values are generated by a script and are not experimental evidence.</p>
      </div>
      <div className="grid gap-3 md:grid-cols-2">
        {samples.data.map((s) => (
          <article key={s.key} className="panel flex flex-col items-start gap-2 p-4">
            <h3 className="font-semibold text-heading">{s.title}</h3>
            <p className="flex-1 text-sm text-muted">{s.summary}</p>
            <Button small busy={load.isPending && load.variables === s.key} disabled={load.isPending} onClick={() => load.mutate(s.key)}>
              <Play className="size-3.5" aria-hidden />{SAMPLE_BUTTONS[s.key] ?? `Load ${s.title}`}
            </Button>
          </article>
        ))}
      </div>
    </section>
  )
}
