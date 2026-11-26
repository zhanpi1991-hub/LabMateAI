import { useEffect, useState, type FormEvent } from 'react'
import type { ProjectInput, Status } from '../lib/types'
import { Button, ErrorState, Field } from './ui'

export const STATUS_LABELS: Record<Status, string> = {
  planning: 'Planning',
  collecting: 'Collecting data',
  analyzing: 'Analyzing',
  reporting: 'Writing report',
  completed: 'Completed',
}

export const FIELDS = ['Physics', 'Chemistry', 'Biology', 'Environmental science', 'Engineering', 'Mathematics', 'Computer science', 'Psychology', 'Health science', 'Other']

const EMPTY: ProjectInput = { title: '', research_question: '', field: '', description: '', hypothesis: '', status: 'planning' }

export function ProjectForm({ initial, submitLabel, busy, error, onSubmit, onCancel, onDirtyChange }: {
  initial?: ProjectInput
  submitLabel: string
  busy?: boolean
  error?: unknown
  onSubmit: (value: ProjectInput) => void
  onCancel: () => void
  onDirtyChange?: (dirty: boolean) => void
}) {
  const [value, setValue] = useState<ProjectInput>(() => {
    if (!initial) return EMPTY
    const { title, research_question, field, description, hypothesis, status } = initial
    return { title, research_question, field, description, hypothesis, status }
  })
  const [titleMissing, setTitleMissing] = useState(false)
  const [start] = useState(value)
  const dirty = JSON.stringify(value) !== JSON.stringify(start)
  useEffect(() => onDirtyChange?.(dirty), [dirty, onDirtyChange])
  const bind = (key: keyof ProjectInput) => ({
    value: value[key],
    onChange: (e: { target: { value: string } }) => setValue((v) => ({ ...v, [key]: e.target.value })),
  })

  const submit = (event: FormEvent) => {
    event.preventDefault()
    if (!value.title.trim()) return setTitleMissing(true)
    onSubmit(value)
  }

  return (
    <form onSubmit={submit} className="space-y-4" noValidate>
      <Field label="Research title" required>
        {(id) => <input id={id} className="input" maxLength={200} required aria-invalid={titleMissing && !value.title.trim()} placeholder="e.g. Effect of surface area on cooling rate" {...bind('title')} />}
      </Field>
      {titleMissing && !value.title.trim() && <p role="alert" className="text-sm text-danger">Enter a title for this research.</p>}
      <Field label="Research question">
        {(id) => <textarea id={id} className="input" rows={2} maxLength={2000} placeholder="What do you want to find out?" {...bind('research_question')} />}
      </Field>
      <Field label="Hypothesis" hint="A testable prediction. You can leave this blank for now.">
        {(id) => <textarea id={id} className="input" rows={2} maxLength={2000} placeholder="If … then … because …" {...bind('hypothesis')} />}
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Scientific field">
          {(id) => (
            <>
              <input id={id} className="input" list={`${id}-fields`} maxLength={100} {...bind('field')} />
              <datalist id={`${id}-fields`}>{FIELDS.map((f) => <option key={f} value={f} />)}</datalist>
            </>
          )}
        </Field>
        <Field label="Status">
          {(id) => (
            <select id={id} className="input" {...bind('status')}>
              {Object.entries(STATUS_LABELS).map(([k, label]) => <option key={k} value={k}>{label}</option>)}
            </select>
          )}
        </Field>
      </div>
      <Field label="Description">
        {(id) => <textarea id={id} className="input" rows={3} maxLength={5000} {...bind('description')} />}
      </Field>
      {error ? <ErrorState error={error} /> : null}
      <div className="flex justify-end gap-2">
        <Button onClick={onCancel}>Cancel</Button>
        <Button type="submit" variant="primary" busy={busy}>{submitLabel}</Button>
      </div>
    </form>
  )
}
