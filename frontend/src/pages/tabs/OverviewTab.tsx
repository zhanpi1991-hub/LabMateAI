import { ArrowRight, Check, Circle } from 'lucide-react'
import { Link } from 'react-router-dom'
import { AIAction } from '../../components/AIAction'
import { OriginTag } from '../../components/provenance'
import { cx } from '../../components/ui'
import { formatDate } from '../../lib/format'
import type { Project } from '../../lib/types'
import { nextStage, stages } from '../../lib/workflow'

export default function OverviewTab({ project }: { project: Project }) {
  const all = stages(project)
  const next = nextStage(project)

  return (
    <div className="space-y-4">
      <section className="panel p-4 sm:p-5" aria-labelledby="workflow-title">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <h2 id="workflow-title" className="text-lg font-semibold text-heading">Research workflow</h2>
          <p className="text-sm text-muted">{all.filter((s) => s.done).length} of {all.length} stages recorded</p>
        </div>
        <ol className="mt-3 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
          {all.map((s, i) => {
            const isNext = next?.key === s.key
            return (
              <li key={s.key}>
                <Link to={`/app/projects/${project.id}${s.slug && `/${s.slug}`}`}
                  className={cx('flex h-full items-start gap-3 rounded-md border p-3 hover:bg-subtle', isNext ? 'border-primary' : 'border-line')}>
                  <span className={cx('mt-0.5 flex size-6 shrink-0 items-center justify-center rounded-full border text-xs font-semibold', s.done ? 'border-primary bg-primary text-white' : isNext ? 'border-primary text-accent' : 'border-line-strong text-muted')}>
                    {s.done ? <Check className="size-3.5" aria-label="Recorded" /> : i + 1}
                  </span>
                  <span className="min-w-0">
                    <span className="block text-sm font-semibold text-heading">{s.label}</span>
                    <span className="block text-xs text-muted">{s.done ? s.available : s.missing}</span>
                    {isNext && <span className="mt-1 inline-flex items-center gap-1 text-xs font-semibold text-accent">Next: {s.action}<ArrowRight className="size-3" aria-hidden /></span>}
                  </span>
                </Link>
              </li>
            )
          })}
        </ol>
        {!next && <p className="mt-3 flex items-center gap-2 text-sm text-muted"><Circle className="size-3 text-ok" aria-hidden />Every stage has something saved. That does not mean the research is complete: review it critically.</p>}
      </section>

      <section className="panel space-y-5 p-4 sm:p-5" aria-label="Project details">
        <div>
          <h2 className="font-semibold text-heading">Research question</h2>
          <p className="mt-1 max-w-3xl break-words text-muted">{project.research_question || 'Not recorded yet. Use Edit to add it.'}</p>
        </div>
        <div>
          <h2 className="flex flex-wrap items-center gap-2 font-semibold text-heading">Hypothesis <OriginTag origin="hypothesis" label="To be tested" /></h2>
          <p className="mt-1 max-w-3xl break-words text-muted">{project.hypothesis || 'Not recorded yet. Use Edit to add it.'}</p>
        </div>
        <div>
          <h2 className="font-semibold text-heading">Description</h2>
          <p className="mt-1 max-w-3xl whitespace-pre-wrap break-words text-muted">{project.description || 'No description.'}</p>
        </div>
        <p className="text-xs text-muted">Created {formatDate(project.created_at)}</p>
        <div className="border-t border-line pt-3">
          <AIAction key={project.id} projectId={project.id} request={{ action: 'error_sources' }} label="Identify experimental limitations"
            description="Uses the plan and data checks recorded for this project." />
        </div>
      </section>
    </div>
  )
}
