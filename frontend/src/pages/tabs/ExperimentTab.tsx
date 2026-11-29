import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { CheckCircle2, ClipboardList, Pencil, Plus, Save, Trash2 } from 'lucide-react'
import { useEffect, useState, type FormEvent } from 'react'
import { OriginTag, ProvenanceNotice } from '../../components/provenance'
import { SafetyNotice, TitledList } from '../../components/SafetyNotice'
import { Button, ConfirmDialog, ErrorState, Field, Notice, Spinner, useToast } from '../../components/ui'
import { AIAction } from '../../components/AIAction'
import { api } from '../../lib/api'
import { formatDateTime } from '../../lib/format'
import { useRefreshSummaries } from '../../lib/hooks'
import type { Experiment, ExperimentInputs, PlanKey, Project, Worksheet } from '../../lib/types'
import { useUnsavedGuard } from '../../lib/useUnsavedGuard'

const SECTIONS: { key: PlanKey; title: string; list: boolean }[] = [
  { key: 'research_question', title: 'Research question', list: false },
  { key: 'hypothesis', title: 'Hypothesis', list: false },
  { key: 'independent_variables', title: 'Independent variables', list: true },
  { key: 'dependent_variables', title: 'Dependent variables', list: true },
  { key: 'data_to_collect', title: 'Data to collect', list: true },
  { key: 'known_limitations', title: 'Known limitations', list: true },
  { key: 'safety_concerns', title: 'Safety concerns to raise (not checked by LabMate)', list: true },
  { key: 'review_questions', title: 'Questions for review by a teacher or qualified adult', list: true },
]

const NO_PROCEDURES = 'LabMate does not generate practical procedures, and no AI model is used for this worksheet.'

export default function ExperimentTab({ project }: { project: Project }) {
  const query = useQuery({ queryKey: ['experiments', project.id], queryFn: () => api.experiments(project.id) })
  const [selectedId, setSelectedId] = useState<number | null>(null)
  const [showForm, setShowForm] = useState(false)
  const [editingPlan, setEditingPlan] = useState(false)

  if (query.isPending) return <Spinner label="Loading planning worksheets" />
  if (query.isError) return <ErrorState error={query.error} onRetry={() => query.refetch()} />
  const selected = query.data.find((e) => e.id === selectedId) ?? query.data[0]

  if (!selected || showForm) {
    return <BriefForm project={project} onCancel={selected ? () => setShowForm(false) : undefined} onCreated={(e) => { setSelectedId(e.id); setShowForm(false) }} />
  }
  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <label className="flex min-w-0 max-w-full items-center gap-2 text-sm font-medium">Worksheet
          <select className="input !w-auto min-w-0 max-w-72" disabled={editingPlan} value={selected.id} onChange={(e) => setSelectedId(Number(e.target.value))}>
            {query.data.map((e) => <option key={e.id} value={e.id}>#{e.id} {e.inputs.topic} ({formatDateTime(e.created_at)})</option>)}
          </select>
        </label>
        <Button disabled={editingPlan} onClick={() => setShowForm(true)}><Plus className="size-4" aria-hidden />New worksheet</Button>
      </div>
      <PlanView key={`${selected.id}-${selected.updated_at}`} experiment={selected} onEditing={setEditingPlan} />
    </div>
  )
}

function BriefForm({ project, onCreated, onCancel }: { project: Project; onCreated: (e: Experiment) => void; onCancel?: () => void }) {
  const client = useQueryClient()
  const refresh = useRefreshSummaries()
  const [value, setValue] = useState<ExperimentInputs>({
    topic: project.title, research_question: project.research_question, field: project.field, expected_outcome: '',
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
    <div className="space-y-4">
      <SafetyNotice />
      <form className="panel space-y-4 p-5" onSubmit={(e: FormEvent) => { e.preventDefault(); if (ready) generate.mutate() }}>
        <div>
          <h2 className="flex items-center gap-2 text-lg font-semibold"><ClipboardList className="size-5 text-accent" aria-hidden />Planning worksheet</h2>
          <p className="text-sm text-muted">Organise a question before anyone plans practical work. {NO_PROCEDURES}</p>
        </div>
        <div className="grid gap-4 md:grid-cols-2">
          <Field label="Research topic" required>{(id) => <input id={id} className="input" required maxLength={300} {...bind('topic')} />}</Field>
          <Field label="Scientific field">{(id) => <input id={id} className="input" maxLength={100} {...bind('field')} />}</Field>
        </div>
        <Field label="Research question" required>{(id) => <textarea id={id} className="input" rows={2} required maxLength={2000} {...bind('research_question')} />}</Field>
        <Field label="Expected outcome">{(id) => <textarea id={id} className="input" rows={3} maxLength={2000} {...bind('expected_outcome')} />}</Field>
        {generate.isError && <ErrorState error={generate.error} />}
        <div className="flex justify-end gap-2">
          {onCancel && <Button onClick={onCancel}>Cancel</Button>}
          <Button type="submit" variant="primary" disabled={!ready} busy={generate.isPending}>Create planning worksheet</Button>
        </div>
      </form>
    </div>
  )
}

const toDraft = (plan: Worksheet) =>
  Object.fromEntries(SECTIONS.map((s) => [s.key, Array.isArray(plan[s.key]) ? (plan[s.key] as string[]).join('\n') : (plan[s.key] as string)])) as Record<PlanKey, string>

const fromDraft = (draft: Record<PlanKey, string>) =>
  Object.fromEntries(SECTIONS.map((s) => [s.key, s.list ? draft[s.key].split('\n').map((l) => l.trim()).filter(Boolean) : draft[s.key].trim()])) as unknown as Worksheet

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
    onSuccess: () => { setEditing(false); invalidate(); toast('Worksheet saved') },
  })
  const markRead = useMutation({
    mutationFn: () => api.markExperimentRead(experiment.id),
    onSuccess: () => { invalidate(); toast('Marked as read') },
    onError: (error) => toast(error.message, 'error'),
  })
  const readAt = experiment.provenance.read_by_author_at
  const { safety } = experiment
  const remove = useMutation({
    mutationFn: () => api.deleteExperiment(experiment.id),
    onSuccess: () => { invalidate(); toast('Worksheet deleted') },
    onError: (error) => toast(error.message, 'error'),
  })
  const preserved = safety.saved_safety_notes.length + safety.saved_error_sources.length + safety.withheld_sections.length > 0

  return (
    <article className="space-y-4">
      <h2 className="flex items-center gap-2 text-lg font-semibold"><ClipboardList className="size-5 text-accent" aria-hidden />Planning worksheet</h2>
      <SafetyNotice />
      <ProvenanceNotice provenance={experiment.provenance} />
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-md border border-line bg-surface px-3 py-2 text-sm" data-testid="review-state">
        <p>
          <strong>{safety.review_status}</strong>{' '}
          <span className="text-muted">
            {readAt ? `You marked it as read on ${formatDateTime(readAt)}. That is not a review or an approval. Editing clears the mark.`
              : 'You can record that you have read it. That is not a review or an approval.'}
          </span>
        </p>
        {!readAt && !editing && <Button small busy={markRead.isPending} onClick={() => markRead.mutate()}><CheckCircle2 className="size-3.5" aria-hidden />Mark that I have read it</Button>}
      </div>
      <Notice tone="info">This worksheet organises planning only. It is not a procedure and gives no instructions for practical work.</Notice>
      <div className="flex flex-wrap justify-end gap-2">
        {editing ? (
          <>
            <Button onClick={() => { setDraft(toDraft(experiment.plan)); save.reset(); setEditing(false) }}>Discard changes</Button>
            <Button variant="primary" busy={save.isPending} onClick={() => save.mutate()}><Save className="size-4" aria-hidden />Save worksheet</Button>
          </>
        ) : (
          <>
            <Button variant="danger" onClick={() => setConfirm(true)}><Trash2 className="size-4" aria-hidden />Delete worksheet</Button>
            <Button onClick={() => setEditing(true)}><Pencil className="size-4" aria-hidden />Edit worksheet</Button>
          </>
        )}
      </div>
      {save.isError && <ErrorState error={save.error} />}
      {!editing && (
        <div className="panel p-4">
          <AIAction key={`${experiment.id}-${experiment.updated_at}`} projectId={experiment.project_id} label="Check my worksheet"
            description="Lists what is still missing. It changes nothing and does not judge safety."
            request={{ action: 'improve_experiment', experiment_id: experiment.id }} />
        </div>
      )}
      <div className="panel divide-y divide-line">
        {SECTIONS.map((s) => (
          <section key={s.key} className="grid grid-cols-[minmax(0,1fr)] gap-2 p-4 [overflow-wrap:anywhere] md:grid-cols-[13rem_minmax(0,1fr)]">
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
              <ul className="list-disc space-y-1 break-words pl-5 text-sm leading-6">{(experiment.plan[s.key] as string[]).map((item, i) => <li key={i}>{item}</li>)}</ul>
            ) : <p className="break-words text-sm leading-6">{experiment.plan[s.key]}</p>}
          </section>
        ))}
      </div>
      <div className="panel space-y-3 p-4 text-sm [overflow-wrap:anywhere]">
        <TitledList title="A qualified adult must consider" items={safety.required_review_questions} />
        {preserved && (
          <div className="space-y-2 border-t border-line pt-3">
            <p className="font-semibold">Kept from an earlier plan. It was never safety reviewed.</p>
            <TitledList title="Saved safety notes" items={safety.saved_safety_notes} />
            <TitledList title="Saved error sources" items={safety.saved_error_sources} />
            {safety.withheld_sections.length > 0 && <p>Withheld from an earlier plan: {safety.withheld_sections.join(', ')}.</p>}
          </div>
        )}
      </div>
      {confirm && <ConfirmDialog title="Delete worksheet?" message="This planning worksheet will be permanently deleted." confirmLabel="Delete worksheet" busy={remove.isPending} onCancel={() => setConfirm(false)} onConfirm={() => remove.mutate()} />}
    </article>
  )
}
