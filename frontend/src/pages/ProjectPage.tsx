import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { ArrowRight, Check, Pencil, Trash2 } from 'lucide-react'
import { useEffect, useRef, useState } from 'react'
import { Link, NavLink, useLocation, useNavigate, useParams } from 'react-router-dom'
import { Copilot } from '../components/AssistantPanel'
import { ProjectDialog } from '../components/ProjectDialog'
import { STATUS_LABELS } from '../components/ProjectForm'
import { Button, ConfirmDialog, cx, ErrorState, PageHeader, SampleBadge, Spinner, useToast } from '../components/ui'
import { api } from '../lib/api'
import { useRefreshSummaries } from '../lib/hooks'
import type { Project, ProjectInput, Status } from '../lib/types'
import { nextStage, stageForTab, stages } from '../lib/workflow'
import AnalysisTab from './tabs/AnalysisTab'
import ChartsTab from './tabs/ChartsTab'
import DataTab from './tabs/DataTab'
import ExperimentTab from './tabs/ExperimentTab'
import InterpretationTab from './tabs/InterpretationTab'
import ModelsTab from './tabs/ModelsTab'
import OverviewTab from './tabs/OverviewTab'
import ReportTab from './tabs/ReportTab'

const TABS = [
  { slug: '', label: 'Overview', Component: OverviewTab },
  { slug: 'experiment', label: 'Experiment', Component: ExperimentTab },
  { slug: 'data', label: 'Data', Component: DataTab },
  { slug: 'analysis', label: 'Analysis', Component: AnalysisTab },
  { slug: 'models', label: 'Models', Component: ModelsTab },
  { slug: 'charts', label: 'Charts', Component: ChartsTab },
  { slug: 'interpretation', label: 'Interpretation', Component: InterpretationTab },
  { slug: 'report', label: 'Report', Component: ReportTab },
]

export default function ProjectPage() {
  const params = useParams()
  const id = Number(params.projectId)
  const tab = TABS.find((t) => t.slug === (params.tab ?? ''))
  const { search } = useLocation()
  const navigate = useNavigate()
  const toast = useToast()
  const refresh = useRefreshSummaries()
  const client = useQueryClient()
  const [dialog, setDialog] = useState<'edit' | 'delete' | null>(null)
  const tabBar = useRef<HTMLElement>(null)
  const query = useQuery({ queryKey: ['project', id], queryFn: () => api.project(id), enabled: Number.isInteger(id) && id > 0, retry: false })

  useEffect(() => {
    tabBar.current?.querySelector('[aria-current="page"]')?.scrollIntoView?.({ block: 'nearest', inline: 'nearest' })
  }, [params.tab, query.data?.id])

  const update = useMutation({
    mutationFn: (body: Partial<ProjectInput>) => api.updateProject(id, body),
    onSuccess: () => {
      refresh()
      client.invalidateQueries({ queryKey: ['assistant-context', id] })
      setDialog(null)
      toast('Project saved')
    },
    onError: (error) => toast(error.message, 'error'),
  })
  const remove = useMutation({
    mutationFn: () => api.deleteProject(id),
    onSuccess: () => {
      // leave the page without re-requesting the project that no longer exists
      navigate('/app')
      for (const key of ['projects', 'dashboard']) client.invalidateQueries({ queryKey: [key] })
      toast('Project deleted')
    },
    onError: (error) => toast(error.message, 'error'),
  })

  if (!tab || !(id > 0)) return <ErrorState error={new Error('That page does not exist. Return to the dashboard and choose a project.')} />
  if (query.isPending) return <Spinner label="Loading project" />
  if (query.isError) {
    return (
      <div className="space-y-3">
        <ErrorState error={query.error} onRetry={() => query.refetch()} />
        <Link to="/app" className="btn btn-secondary">Back to dashboard</Link>
      </div>
    )
  }
  const project = query.data
  const Component = tab.Component
  const openEdit = () => { update.reset(); setDialog('edit') }

  return (
    <Copilot key={`copilot-${id}`} project={project}>
      <div className="space-y-4 pb-16">
        <PageHeader title={project.title}
          crumbs={[{ label: 'Projects', to: '/app/projects' }, ...(tab.slug ? [{ label: project.title, to: `/app/projects/${id}` }, { label: tab.label }] : [{ label: project.title }])]}
          badges={<>{project.field && <span>{project.field}</span>}{project.is_sample && <SampleBadge />}</>}
          actions={
            <>
              <select aria-label="Project status" className="input !w-auto" value={project.status} disabled={update.isPending}
                onChange={(e) => update.mutate({ status: e.target.value as Status })}>
                {Object.entries(STATUS_LABELS).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
              </select>
              <Button onClick={openEdit}><Pencil className="size-4" aria-hidden />Edit</Button>
              <Button variant="danger" aria-label="Delete project" onClick={() => setDialog('delete')}><Trash2 className="size-4" aria-hidden /></Button>
            </>
          } />

        <SectionNav project={project} current={tab.slug} search={search} navRef={tabBar} />
        {tab.slug !== '' && <NextStep project={project} tab={tab.slug} onEdit={openEdit} />}

        <div key={tab.slug} className="animate-fade">
          <Component key={id} project={project} />
        </div>

        {dialog === 'edit' && (
          <ProjectDialog title="Edit research" initial={project} submitLabel="Save changes" busy={update.isPending} error={update.error}
            onSubmit={(v) => update.mutate(v)} onClose={() => setDialog(null)} />
        )}
        {dialog === 'delete' && (
          <ConfirmDialog title="Delete project?" confirmLabel="Delete project" busy={remove.isPending}
            message={`“${project.title}” and its datasets, analyses, planning worksheets and reports will be permanently deleted.`}
            onCancel={() => setDialog(null)} onConfirm={() => remove.mutate()} />
        )}
      </div>
    </Copilot>
  )
}

/** The workflow doubles as the section navigation: a tick marks stages that have something saved. */
function SectionNav({ project, current, search, navRef }: {
  project: Project; current: string; search: string; navRef: React.RefObject<HTMLElement | null>
}) {
  const bySlug = Object.fromEntries(stages(project).filter((s) => s.slug).map((s) => [s.slug, s]))
  return (
    <nav ref={navRef} aria-label="Project sections" className="no-print flex gap-0.5 overflow-x-auto overflow-y-hidden border-b border-line">
      {TABS.map((t) => (
        <NavLink key={t.slug} end to={{ pathname: `/app/projects/${project.id}${t.slug && `/${t.slug}`}`, search }}
          title={bySlug[t.slug] ? (bySlug[t.slug].done ? bySlug[t.slug].available : bySlug[t.slug].missing) : undefined}
          className={cx('flex items-center gap-1.5 whitespace-nowrap border-b-2 px-3 py-2 text-sm font-medium transition-colors', current === t.slug ? 'border-primary text-accent' : 'border-transparent text-muted hover:text-text')}>
          {bySlug[t.slug]?.done && <Check className="size-3.5 text-ok" aria-hidden />}
          {t.label}
        </NavLink>
      ))}
    </nav>
  )
}

function NextStep({ project, tab, onEdit }: { project: Project; tab: string; onEdit: () => void }) {
  const next = nextStage(project)
  if (!next || next.key === stageForTab(tab)) return null
  return (
    <div className="no-print flex flex-wrap items-center justify-between gap-2 rounded-md border border-line bg-surface px-3 py-2 text-sm" data-testid="next-step">
      <p className="text-muted"><strong className="text-text">Next in your workflow:</strong> {next.missing}</p>
      {next.key === 'question'
        ? <Button small onClick={onEdit}>{next.action}</Button>
        : <Link className="btn btn-secondary btn-sm" to={`/app/projects/${project.id}/${next.slug}`}>{next.action}<ArrowRight className="size-3.5" aria-hidden /></Link>}
    </div>
  )
}
