import { useQuery } from '@tanstack/react-query'
import { ArrowRight, Database, FlaskConical, Plus } from 'lucide-react'
import { Link } from 'react-router-dom'
import { ProjectList, Samples, StatusBadge, useCreateProject } from '../components/ProjectList'
import { Button, EmptyState, ErrorState, PageHeader, SampleBadge, Spinner } from '../components/ui'
import { api } from '../lib/api'
import { formatDateTime } from '../lib/format'
import type { Dashboard as Overview, Project } from '../lib/types'
import { nextStage, stages } from '../lib/workflow'

export default function Dashboard() {
  const projects = useQuery({ queryKey: ['projects'], queryFn: api.projects })
  const overview = useQuery({ queryKey: ['dashboard'], queryFn: api.dashboard })
  const create = useCreateProject()
  const all = projects.data ?? []
  const latest = all[0]

  return (
    <div className="space-y-6">
      <PageHeader title="Welcome to your lab" description="Pick up where you left off, or start a new investigation."
        actions={<Button variant="primary" onClick={create.open}><Plus className="size-4" aria-hidden />Create New Research</Button>} />

      {projects.isPending ? <Spinner label="Loading your workspace" />
        : projects.isError ? <ErrorState error={projects.error} onRetry={() => projects.refetch()} />
        : all.length === 0 ? <Onboarding onCreate={create.open} />
        : (
          <>
            <ContinueCard project={latest} />
            {overview.data && <Totals totals={overview.data.totals} />}
            <div className="grid grid-cols-1 gap-6 xl:grid-cols-[minmax(0,1fr)_21rem]">
              <div className="min-w-0 space-y-6">
                <section aria-labelledby="recent-projects" className="space-y-3">
                  <div className="flex items-center justify-between gap-3">
                    <h2 id="recent-projects" className="text-lg font-semibold text-heading">Recent research projects</h2>
                    <Link to="/app/projects" className="py-1 text-sm font-medium text-accent hover:underline">All projects ({all.length})</Link>
                  </div>
                  <ProjectList projects={all.slice(0, 4)} label="Recent research projects" />
                </section>
                <Samples />
              </div>
              <div className="min-w-0 space-y-6">
                {overview.isError ? <ErrorState error={overview.error} onRetry={() => overview.refetch()} />
                  : !overview.data ? <Spinner label="Loading activity" />
                  : <ActivityColumn data={overview.data} />}
              </div>
            </div>
          </>
        )}
      {create.dialog}
    </div>
  )
}

function Onboarding({ onCreate }: { onCreate: () => void }) {
  const steps = [
    ['Create a project', 'Write the question you want to answer and what you expect to happen.'],
    ['Add your data', 'Upload a CSV with a header row and one measurement per row.'],
    ['Analyze and report', 'Check the calculations, interpret them with care and write them up.'],
  ]
  return (
    <div className="space-y-6">
      <EmptyState icon={<FlaskConical className="size-8" />} title="Start your first research project"
        action={<Button variant="primary" onClick={onCreate}>Create your first project</Button>}>
        Everything you add is saved on this computer. A sample project below shows the whole workflow in a few minutes.
      </EmptyState>
      <ol className="grid gap-3 md:grid-cols-3" aria-label="Getting started">
        {steps.map(([title, text], i) => (
          <li key={title} className="panel p-4">
            <h2 className="font-semibold text-heading"><span className="mr-1.5 text-accent">{i + 1}.</span>{title}</h2>
            <p className="mt-1 text-sm text-muted">{text}</p>
          </li>
        ))}
      </ol>
      <Samples />
    </div>
  )
}

function ContinueCard({ project }: { project: Project }) {
  const next = nextStage(project)
  const base = `/app/projects/${project.id}`
  return (
    <section aria-labelledby="continue-title" className="panel p-4 sm:p-5">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0 flex-1 basis-72">
          <div className="flex flex-wrap items-center gap-2">
            <h2 id="continue-title" className="line-clamp-2 break-words text-lg font-semibold text-heading">Continue: {project.title}</h2>
            <StatusBadge status={project.status} />
            {project.is_sample && <SampleBadge />}
          </div>
          <p className="mt-1 text-sm text-muted">{next ? `${next.label}: ${next.missing}` : 'Every stage has something recorded. Review your report.'}</p>
        </div>
        <Link className="btn btn-primary" to={next ? `${base}${next.slug && `/${next.slug}`}` : `${base}/report`}>
          {next ? next.action : 'Open the report'}<ArrowRight className="size-4" aria-hidden />
        </Link>
      </div>
      <nav aria-label="Quick actions" className="mt-4 flex flex-wrap gap-2 border-t border-line pt-3">
        {stages(project).slice(1).map((s) => <Link key={s.key} className="btn btn-ghost btn-sm" to={`${base}/${s.slug}`}>{s.label}</Link>)}
      </nav>
    </section>
  )
}

/** Plain counts of the records stored in this workspace. */
function Totals({ totals }: { totals: Overview['totals'] }) {
  const items: [string, number][] = [['Projects', totals.projects], ['Datasets', totals.datasets], ['Analyses', totals.analyses], ['Report drafts', totals.reports]]
  return (
    <dl className="panel grid grid-cols-2 sm:grid-cols-4" aria-label="Saved in this workspace">
      {items.map(([label, value]) => (
        <div key={label} className="border-line px-4 py-3 [&:not(:first-child)]:sm:border-l">
          <dt className="text-xs text-muted">{label}</dt>
          <dd className="font-display text-2xl font-semibold tabular-nums text-heading">{value}</dd>
        </div>
      ))}
    </dl>
  )
}

function Side({ title, empty, children }: { title: string; empty: string; children: React.ReactNode[] }) {
  const id = `side-${title.replace(/\W+/g, '-').toLowerCase()}`
  return (
    <section aria-labelledby={id} className="panel p-4">
      <h2 id={id} className="text-base font-semibold text-heading">{title}</h2>
      {children.length === 0 ? <p className="mt-2 text-sm text-muted">{empty}</p> : <ul className="mt-2 divide-y divide-line">{children}</ul>}
    </section>
  )
}

function ActivityColumn({ data }: { data: Overview }) {
  return (
    <>
      <Side title="Recent datasets" empty="Uploaded files appear here.">
        {(data.recent_datasets ?? []).map((d) => (
          <li key={d.id} className="flex gap-2.5 py-2 text-sm">
            <Database className="mt-0.5 size-4 shrink-0 text-muted" aria-hidden />
            <div className="min-w-0">
              <Link to={`/app/projects/${d.project_id}/data?dataset=${d.id}`} className="block truncate font-medium hover:text-accent hover:underline">{d.filename}</Link>
              <p className="truncate text-xs text-muted">{d.row_count} rows, {d.column_count} columns{d.is_sample ? ' (simulated)' : ''}</p>
              <p className="truncate text-xs text-muted">{d.project_title}</p>
            </div>
          </li>
        ))}
      </Side>
      <Side title="Data analysis overview" empty="Analyses you run appear here.">
        {data.recent_analyses.map((a) => (
          <li key={a.id} className="py-2 text-sm">
            <Link className="block truncate font-medium hover:text-accent hover:underline" to={`/app/projects/${a.project_id}/analysis`}>{a.project_title}</Link>
            <p className="truncate text-xs text-muted">{a.filename}{a.is_sample ? ' (simulated)' : ''}</p>
            <p className="text-xs text-muted">{a.row_count} rows, {a.issue_count} data quality note{a.issue_count === 1 ? '' : 's'}</p>
          </li>
        ))}
      </Side>
      <Side title="Recent activity" empty="No activity yet.">
        {data.activity.slice(0, 8).map((a) => (
          <li key={a.id} className="py-2 text-sm">
            <Link to={`/app/projects/${a.project_id}`} className="break-words hover:text-accent hover:underline">{a.message}</Link>
            <p className="truncate text-xs text-muted">{formatDateTime(a.created_at)}</p>
          </li>
        ))}
      </Side>
    </>
  )
}
