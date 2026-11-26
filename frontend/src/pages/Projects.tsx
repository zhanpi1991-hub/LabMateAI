import { useQuery } from '@tanstack/react-query'
import { FolderKanban, Plus, Search } from 'lucide-react'
import { useState } from 'react'
import { ProjectList, Samples, useCreateProject } from '../components/ProjectList'
import { STATUS_LABELS } from '../components/ProjectForm'
import { Button, EmptyState, ErrorState, PageHeader, Spinner } from '../components/ui'
import { api } from '../lib/api'
import type { Project, Status } from '../lib/types'

const SORTS: Record<string, { label: string; compare: (a: Project, b: Project) => number }> = {
  updated: { label: 'Recently updated', compare: (a, b) => b.updated_at.localeCompare(a.updated_at) },
  created: { label: 'Newest first', compare: (a, b) => b.created_at.localeCompare(a.created_at) },
  title: { label: 'Title A to Z', compare: (a, b) => a.title.localeCompare(b.title) },
}

export default function Projects() {
  const projects = useQuery({ queryKey: ['projects'], queryFn: api.projects })
  const create = useCreateProject()
  const [search, setSearch] = useState('')
  const [status, setStatus] = useState<Status | ''>('')
  const [sort, setSort] = useState('updated')

  const all = projects.data ?? []
  const visible = all
    .filter((p) => (!status || p.status === status) && `${p.title} ${p.field} ${p.research_question}`.toLowerCase().includes(search.trim().toLowerCase()))
    .sort(SORTS[sort].compare)

  return (
    <div className="space-y-5">
      <PageHeader title="Projects" description="Every investigation, with how far its workflow has got."
        crumbs={[{ label: 'Dashboard', to: '/app' }, { label: 'Projects' }]}
        actions={<Button variant="primary" onClick={create.open}><Plus className="size-4" aria-hidden />Create New Research</Button>} />

      {projects.isPending ? <Spinner label="Loading projects" />
        : projects.isError ? <ErrorState error={projects.error} onRetry={() => projects.refetch()} />
        : all.length === 0 ? (
          <>
            <EmptyState icon={<FolderKanban className="size-8" />} title="No projects yet" action={<Button variant="primary" onClick={create.open}>Create your first project</Button>}>
              A project holds one research question and everything that goes with it.
            </EmptyState>
            <Samples />
          </>
        ) : (
          <>
            <div className="flex flex-wrap gap-2">
              <label className="relative min-w-0 flex-1 basis-56">
                <span className="sr-only">Search projects</span>
                <Search className="pointer-events-none absolute left-2.5 top-2.5 size-4 text-muted" aria-hidden />
                <input className="input !pl-8" type="search" placeholder="Search by title, field or question" value={search} onChange={(e) => setSearch(e.target.value)} />
              </label>
              <select aria-label="Filter by status" className="input !w-auto" value={status} onChange={(e) => setStatus(e.target.value as Status | '')}>
                <option value="">All statuses</option>
                {Object.entries(STATUS_LABELS).map(([k, label]) => <option key={k} value={k}>{label} ({all.filter((p) => p.status === k).length})</option>)}
              </select>
              <select aria-label="Sort projects" className="input !w-auto" value={sort} onChange={(e) => setSort(e.target.value)}>
                {Object.entries(SORTS).map(([k, s]) => <option key={k} value={k}>{s.label}</option>)}
              </select>
            </div>
            <p className="text-sm text-muted" aria-live="polite">Showing {visible.length} of {all.length}</p>
            {visible.length === 0
              ? <EmptyState title="No projects match" action={<Button onClick={() => { setSearch(''); setStatus('') }}>Clear filters</Button>}>Try another word or status.</EmptyState>
              : <ProjectList projects={visible} label="Projects" />}
            <Samples />
          </>
        )}
      {create.dialog}
    </div>
  )
}
