import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CheckCircle2, FlaskConical, Pencil, Plus, Save, Trash2 } from 'lucide-react'
import { useEffect, useState, type FormEvent } from 'react'
import { OriginTag, ProvenanceNotice } from '../../components/provenance'
import { Button, ConfirmDialog, ErrorState, Field, Notice, Spinner, useToast } from '../../components/ui'
import { AIAction } from '../../components/AIAction'
import { api } from '../../lib/api'
import { formatDateTime } from '../../lib/format'
import { useRefreshSummaries } from '../../lib/hooks'
import type { Experiment, ExperimentInputs, ExperimentPlan, PlanKey, Project } from '../../lib/types'
import { useUnsavedGuard } from '../../lib/useUnsavedGuard'

const SECTIONS: { key: PlanKey; title: string; list: boolean; ordered?: boolean }[] = [
  { key: 'research_objective', title: 'Research objective', list: false },
  { key: 'research_question', title: 'Research question', list: false },
  { key: 'hypothesis', title: 'Hypothesis', list: false },
  { key: 'independent_variables', title: 'Independent variables', list: true },
  { key: 'dependent_variables', title: 'Dependent variables', list: true },
  { key: 'controlled_variables', title: 'Controlled variables', list: true },
  { key: 'materials_and_equipment', title: 'Materials and equipment', list: true },
  { key: 'methodology', title: 'Experimental methodology', list: true, ordered: true },
  { key: 'data_collection_plan', title: 'Data collection plan', list: true },
  { key: 'potential_error_sources', title: 'Potential sources of error', list: true },
  { key: 'safety_considerations', title: 'Safety considerations', list: true },
  { key: 'limitations', title: 'Limitations', list: true },
]

export default function ExperimentTab({ project }: { project: Project }) {
  const query = useQuery({ queryKey: ['experiments', project.id], queryFn: () => api.experiments(project.id) })
  const [selectedId, setSelectedId] = useState<number | null>(null)
  const [showForm, setShowForm] = useState(false)
  const [editingPlan, setEditingPlan] = useState(false)

  if (query.isPending) return <Spinner label="Loading experiment plans" />
  if (query.isError) return <ErrorState error={query.error} onRetry={() => query.refetch()} />
  const selected = query.data.find((e) => e.id === selectedId) ?? query.data[0]

  if (!selected || showForm) {
    return <BriefForm project={project} onCancel={selected ? () => setShowForm(false) : undefined} onCreated={(e) => { setSelectedId(e.id); setShowForm(false) }} />
  }
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <label className="flex items-center gap-2 text-sm font-medium">Plan
          <select className="input !w-auto max-w-72" disabled={editingPlan} value={selected.id} onChange={(e) => setSelectedId(Number(e.target.value))}>
            {query.data.map((e) => <option key={e.id} value={e.id}>#{e.id} {e.inputs.topic} ({formatDateTime(e.created_at)})</option>)}
          </select>
        </label>
        <Button disabled={editingPlan} onClick={() => setShowForm(true)}><Plus className="size-4" aria-hidden />New plan</Button>
      </div>
      <PlanView key={`${selected.id}-${selected.updated_at}`} experiment={selected} onEditing={setEditingPlan} />
    </div>
  )
}

function BriefForm({ project, onCreated, onCancel }: { project: Project; onCreated: (e: Experiment) => void; onCancel?: () => void }) {
  const client = useQueryClient()
  const refresh = useRefreshSummaries()
  const live = useQuery({ queryKey: ['ai-status'], queryFn: api.aiStatus }).data?.live
  const [value, setValue] = useState<ExperimentInputs>({
    topic: project.title, research_question: project.research_question, field: project.field,
    equipment: '', constraints: '', expected_outcome: '',
  })
  const generate = useMutation({
    mutationFn: () => api.generateExperiment(project.id, value),
    onSuccess: async (experiment) => {
      await client.invalidateQueries({ queryKey: ['experiments', project.id] })
      refresh()
      onCreated(experiment)
    },
  })
  const bind = (key: keyof ExperimentInputs) => ({ value: value[key], onChange: (e: { target: { value: string } }) => setValue((v) => ({ ...v, [key]: e.target.value })) })
  const ready = value.topic.trim().length >= 3 && value.research_question.trim().length >= 3

  return (
    <form className="panel space-y-4 p-5" onSubmit={(e: FormEvent) => { e.preventDefault(); if (ready) generate.mutate() }}>
      <div>
        <h2 className="flex items-center gap-2 text-lg font-semibold"><FlaskConical className="size-5 text-accent" aria-hidden />Experiment designer</h2>
        <p className="text-sm text-muted">Describe what you want to test. You will get an editable proposal, not a validated protocol.</p>
      </div>
      {live === false && <Notice>Live AI is unavailable. You will get a generic offline template built from your entries, with gaps marked for you to fill in.</Notice>}
      <div className="grid gap-4 md:grid-cols-2">
        <Field label="Research topic" required>{(id) => <input id={id} className="input" required maxLength={300} {...bind('topic')} />}</Field>
        <Field label="Scientific field">{(id) => <input id={id} className="input" maxLength={100} {...bind('field')} />}</Field>
      </div>
      <Field label="Research question" required>{(id) => <textarea id={id} className="input" rows={2} required maxLength={2000} {...bind('research_question')} />}</Field>
      <div className="grid gap-4 md:grid-cols-3">
        <Field label="Available equipment" hint="Separate items with commas or new lines.">{(id) => <textarea id={id} className="input" rows={3} maxLength={2000} {...bind('equipment')} />}</Field>
        <Field label="Constraints" hint="Time, budget, space, safety rules.">{(id) => <textarea id={id} className="input" rows={3} maxLength={2000} {...bind('constraints')} />}</Field>
        <Field label="Expected outcome">{(id) => <textarea id={id} className="input" rows={3} maxLength={2000} {...bind('expected_outcome')} />}</Field>
      </div>
      {generate.isError && <ErrorState error={generate.error} />}
      <div className="flex justify-end gap-2">
        {onCancel && <Button onClick={onCancel}>Cancel</Button>}
        <Button type="submit" variant="primary" disabled={!ready} busy={generate.isPending}>{generate.isPending ? 'Drafting plan' : 'Generate experiment plan'}</Button>
      </div>
    </form>
  )
}

const toDraft = (plan: ExperimentPlan) =>
  Object.fromEntries(SECTIONS.map((s) => [s.key, Array.isArray(plan[s.key]) ? (plan[s.key] as string[]).join('\n') : (plan[s.key] as string)])) as Record<PlanKey, string>

const fromDraft = (draft: Record<PlanKey, string>) =>
  Object.fromEntries(SECTIONS.map((s) => [s.key, s.list ? draft[s.key].split('\n').map((l) => l.trim()).filter(Boolean) : draft[s.key].trim()])) as ExperimentPlan

function PlanView({ experiment, onEditing }: { experiment: Experiment; onEditing: (editing: boolean) => void }) {
  const client = useQueryClient()
  const refresh = useRefreshSummaries()
  const toast = useToast()
  const [editing, setEditing] = useState(false)
  const [confirm, setConfirm] = useState(false)
  const [draft, setDraft] = useState(() => toDraft(experiment.plan))
  useUnsavedGuard(editing && JSON.stringify(draft) !== JSON.stringify(toDraft(experiment.plan)))
  useEffect(() => {
    onEditing(editing)
    return () => onEditing(false)
  }, [editing, onEditing])
  const invalidate = () => { client.invalidateQueries({ queryKey: ['experiments', experiment.project_id] }); refresh() }
  const save = useMutation({
    mutationFn: () => api.saveExperiment(experiment.id, fromDraft(draft)),
    onSuccess: () => { setEditing(false); invalidate(); toast('Plan saved') },
  })
  const review = useMutation({
    mutationFn: () => api.reviewExperiment(experiment.id),
    onSuccess: () => { invalidate(); toast('Marked as reviewed') },
    onError: (error) => toast(error.message, 'error'),
  })
  const reviewed = experiment.provenance.reviewed_at
  const live = experiment.provenance.source === 'live_llm'
  const remove = useMutation({
    mutationFn: () => api.deleteExperiment(experiment.id),
    onSuccess: () => { invalidate(); toast('Plan deleted') },
    onError: (error) => toast(error.message, 'error'),
  })

  return (
    <article className="space-y-4">
      <ProvenanceNotice provenance={experiment.provenance} />
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-line bg-surface px-3 py-2 text-sm" data-testid="review-state">
        <p>
          <strong>{reviewed ? `Reviewed by you on ${formatDateTime(reviewed)}.` : live ? 'AI-generated, not yet reviewed.' : 'Template draft, not yet reviewed.'}</strong>{' '}
          <span className="text-muted">{reviewed ? 'Reviewing is not scientific validation. Editing the plan clears this mark.' : 'Read every section, correct it, then mark it as reviewed.'}</span>
        </p>
        {!reviewed && !editing && <Button small busy={review.isPending} onClick={() => review.mutate()}><CheckCircle2 className="size-3.5" aria-hidden />Mark as reviewed</Button>}
      </div>
      <Notice tone="info">This is a proposed design. It has not been scientifically validated. Check methods against trusted sources and your safety rules before starting.</Notice>
      <div className="flex flex-wrap justify-end gap-2">
        {editing ? (
          <>
            <Button onClick={() => { setDraft(toDraft(experiment.plan)); save.reset(); setEditing(false) }}>Discard changes</Button>
            <Button variant="primary" busy={save.isPending} onClick={() => save.mutate()}><Save className="size-4" aria-hidden />Save plan</Button>
          </>
        ) : (
          <>
            <Button variant="danger" onClick={() => setConfirm(true)}><Trash2 className="size-4" aria-hidden />Delete plan</Button>
            <Button onClick={() => setEditing(true)}><Pencil className="size-4" aria-hidden />Edit plan</Button>
          </>
        )}
      </div>
      {save.isError && <ErrorState error={save.error} />}
      {!editing && (
        <div className="panel p-4">
          <AIAction key={`${experiment.id}-${experiment.updated_at}`} projectId={experiment.project_id} label="Improve my experiment"
            description="Suggestions are never applied to your plan automatically."
            request={{ action: 'improve_experiment', experiment_id: experiment.id }} />
        </div>
      )}
      <div className="panel divide-y divide-line">
        {SECTIONS.map((s) => (
          <section key={s.key} className="grid gap-2 p-4 md:grid-cols-[13rem_1fr]">
            <h3 className="font-semibold">
              {s.title}
              {s.key === 'hypothesis' && <span className="mt-1 block"><OriginTag origin="hypothesis" label="To be tested" /></span>}
            </h3>
            {editing ? (
              <div>
                <textarea className="input" aria-label={s.title} rows={s.list ? Math.min(Math.max(draft[s.key].split('\n').length + 1, 3), 12) : 3}
                  value={draft[s.key]} onChange={(e) => setDraft((d) => ({ ...d, [s.key]: e.target.value }))} />
                {s.list && <p className="mt-1 text-xs text-muted">One item per line.</p>}
              </div>
            ) : s.list ? (
              s.ordered
                ? <ol className="list-decimal space-y-1 pl-5 text-sm leading-6">{(experiment.plan[s.key] as string[]).map((item, i) => <li key={i}>{item}</li>)}</ol>
                : <ul className="list-disc space-y-1 pl-5 text-sm leading-6">{(experiment.plan[s.key] as string[]).map((item, i) => <li key={i}>{item}</li>)}</ul>
            ) : <p className="text-sm leading-6">{experiment.plan[s.key]}</p>}
          </section>
        ))}
      </div>
      {confirm && <ConfirmDialog title="Delete plan?" message="This experiment plan will be permanently deleted." confirmLabel="Delete plan" busy={remove.isPending} onCancel={() => setConfirm(false)} onConfirm={() => remove.mutate()} />}
    </article>
  )
}
