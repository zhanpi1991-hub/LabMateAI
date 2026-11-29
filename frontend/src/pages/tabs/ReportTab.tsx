import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Download, FilePlus2, FileText, Pencil, Printer, Save, Trash2 } from 'lucide-react'
import { useEffect, useState } from 'react'
import { DataChart } from '../../components/DataChart'
import { SafeMarkdown } from '../../components/SafeMarkdown'
import { Button, ConfirmDialog, EmptyState, ErrorState, Notice, SampleBadge, ScrollRegion, Spinner, useToast } from '../../components/ui'
import { AIAction } from '../../components/AIAction'
import { ReportSafetyBlock } from '../../components/SafetyNotice'
import { api } from '../../lib/api'
import { ASSEMBLED_LABEL, AUTHOR_LABEL, FOOTER, TITLE_LABEL } from '../../lib/safety'
import { formatDateTime } from '../../lib/format'
import { useRefreshSummaries } from '../../lib/hooks'
import type { ActionResponse, DraftSectionKey, Project, Report } from '../../lib/types'
import { useUnsavedGuard } from '../../lib/useUnsavedGuard'

export default function ReportTab({ project }: { project: Project }) {
  const query = useQuery({ queryKey: ['reports', project.id], queryFn: () => api.reports(project.id) })
  const client = useQueryClient()
  const refresh = useRefreshSummaries()
  const toast = useToast()
  const [selectedId, setSelectedId] = useState<number | null>(null)
  const [editingReport, setEditingReport] = useState(false)
  const generate = useMutation({
    mutationFn: () => api.generateReport(project.id),
    onSuccess: async (report) => {
      await client.invalidateQueries({ queryKey: ['reports', project.id] })
      setSelectedId(report.id)
      refresh()
      toast('Report draft generated')
    },
  })

  if (query.isPending) return <Spinner label="Loading reports" />
  if (query.isError) return <ErrorState error={query.error} onRetry={() => query.refetch()} />
  const selected = query.data.find((r) => r.id === selectedId) ?? query.data[0]
  const generateButton = (label: string) => (
    <Button variant={selected ? 'secondary' : 'primary'} busy={generate.isPending} disabled={editingReport} onClick={() => generate.mutate()}>
      <FilePlus2 className="size-4" aria-hidden />{label}
    </Button>
  )

  return (
    <div className="space-y-4">
      {generate.isError && <ErrorState error={generate.error} />}
      {!selected ? (
        <EmptyState icon={<FileText className="size-7" />} title="No report yet" action={generateButton('Generate report')}>
          LabMate assembles your project details, latest planning worksheet, latest analysis and interpretation, and adds safety information. Missing information is marked for you to fill in.
        </EmptyState>
      ) : (
        <>
          <div className="no-print flex flex-wrap items-center justify-between gap-2">
            <label className="flex items-center gap-2 text-sm font-medium">Version
              <select className="input !w-auto" disabled={editingReport} value={selected.id} onChange={(e) => setSelectedId(Number(e.target.value))}>
                {query.data.map((r) => <option key={r.id} value={r.id}>#{r.id}, generated {formatDateTime(r.created_at)}</option>)}
              </select>
            </label>
            {generateButton('Generate new version')}
          </div>
          <ReportEditor key={`${selected.id}-${selected.updated_at}`} report={selected} onEditing={setEditingReport} />
        </>
      )}
    </div>
  )
}

const DRAFTABLE: Record<string, string> = {
  abstract: 'abstract', discussion: 'discussion', limitations: 'limitations', conclusion: 'conclusion', future_work: 'future research',
}

function ReportEditor({ report, onEditing }: { report: Report; onEditing: (editing: boolean) => void }) {
  const client = useQueryClient()
  const refresh = useRefreshSummaries()
  const toast = useToast()
  const [editing, setEditing] = useState(false)
  const [confirm, setConfirm] = useState(false)
  const [printing, setPrinting] = useState(false)
  const [title, setTitle] = useState(report.content.title)
  const [sections, setSections] = useState(report.content.sections)
  const invalidate = () => { client.invalidateQueries({ queryKey: ['reports', report.project_id] }); refresh() }
  const save = useMutation({
    mutationFn: () => api.saveReport(report.id, title.trim(), sections),
    onSuccess: () => { setEditing(false); invalidate(); toast('Report saved') },
  })
  const remove = useMutation({
    mutationFn: () => api.deleteReport(report.id),
    onSuccess: () => { invalidate(); toast('Report deleted') },
    onError: (error) => toast(error.message, 'error'),
  })
  const incomplete = report.content.sections.filter((s) => s.needs_input)
  const dirty = editing && (title !== report.content.title || sections.some((s, i) => s.content !== report.content.sections[i].content))
  useUnsavedGuard(dirty)
  useEffect(() => {
    onEditing(editing)
    return () => onEditing(false)
  }, [editing, onEditing])
  const figure = report.content.figure
  const legacy = Boolean(report.content.legacy) // read-only: the server refuses to save over it

  const insertDraft = (index: number, response: ActionResponse) => {
    const label = response.provenance.source === 'live_llm'
      ? `*[AI-generated draft (${response.provenance.model ?? 'model not reported'}): review and rewrite before keeping]*`
      : '*[Offline fallback template, not written by a language model: complete before keeping]*'
    const warnings = response.provenance.warnings.length
      ? `\n\n**Check before keeping:**\n${response.provenance.warnings.map((w) => `- ${w}`).join('\n')}`
      : ''
    setSections((all) => all.map((item, i) => (i === index ? { ...item, content: `${item.content}\n\n${label}\n\n${response.content.text ?? ''}${warnings}`.slice(0, 40000) } : item)))
    setEditing(true)
    toast('Draft inserted. Review it, then save the report.')
  }

  // the figure is redrawn at a fixed width so it fits a printed page
  useEffect(() => {
    if (!printing) return
    const timer = setTimeout(() => { window.print(); setPrinting(false) }, 150)
    return () => clearTimeout(timer)
  }, [printing])

  return (
    <div className="space-y-4">
      <div className="no-print flex flex-wrap gap-2 sm:justify-end">
        {editing ? (
          <>
            <Button onClick={() => { setTitle(report.content.title); setSections(report.content.sections); save.reset(); setEditing(false) }}>Discard changes</Button>
            <Button variant="primary" busy={save.isPending} disabled={!title.trim()} onClick={() => save.mutate()}><Save className="size-4" aria-hidden />Save report</Button>
          </>
        ) : (
          <>
            <Button variant="danger" onClick={() => setConfirm(true)}><Trash2 className="size-4" aria-hidden />Delete</Button>
            {!legacy && <Button onClick={() => setEditing(true)}><Pencil className="size-4" aria-hidden />Edit report</Button>}
            <a className="btn btn-secondary" href={api.reportMarkdownUrl(report.id)} download><Download className="size-4" aria-hidden />Export Markdown</a>
            <Button variant="primary" busy={printing} onClick={() => setPrinting(true)}><Printer className="size-4" aria-hidden />Print or save as PDF</Button>
          </>
        )}
      </div>
      {save.isError && <ErrorState error={save.error} />}
      {incomplete.length > 0 && !editing && (
        <div className="no-print">
          <Notice>{incomplete.length} section{incomplete.length === 1 ? ' still needs' : 's still need'} your input: {incomplete.map((s) => s.title).join(', ')}.</Notice>
        </div>
      )}

      <article className="panel print-plain mx-auto max-w-4xl px-5 py-6 sm:px-10 sm:py-9" data-testid="report">
        {editing ? (
          <label className="block text-sm font-medium">Report title
            <input className="input mt-1 !text-lg" maxLength={200} value={title} onChange={(e) => setTitle(e.target.value)} />
          </label>
        ) : (
          <>
            <h2 className="break-words text-3xl font-bold text-heading">{report.content.title}</h2>
            {!legacy && <p className="mt-1 text-xs text-muted">{TITLE_LABEL}</p>}
          </>
        )}
        <p className="mt-1 text-sm text-muted">Draft generated {formatDateTime(report.content.generated_at)}{report.content.dataset_filename ? ` from ${report.content.dataset_filename}` : ''}</p>
        {report.content.uses_sample_data && (
          <div className="mt-3 flex flex-wrap items-center gap-2"><SampleBadge /><span className="text-sm text-warn">Not real experimental observations.</span></div>
        )}

        {report.content.safety && <ReportSafetyBlock safety={report.content.safety} />}

        {sections.map((s, index) => (
          <section key={s.key} data-testid={`section-${s.key}`} className="report-section mt-7">
            <h2 className="border-b border-line pb-1 text-xl font-semibold">{s.title}</h2>
            {editing ? (
              <textarea className="input mt-2 text-[13px] leading-6" aria-label={s.title} maxLength={40000}
                rows={Math.min(Math.max(s.content.split('\n').length + 1, 4), 18)} value={s.content}
                onChange={(e) => setSections((all) => all.map((item, i) => (i === index ? { ...item, content: e.target.value } : item)))} />
            ) : (
              <>
                {s.key === 'visualization' && figure && (
                  <ScrollRegion label="Report figure" className="report-figure mt-3">
                    <p className="text-center text-sm font-semibold">{figure.title}{figure.is_sample ? ' (simulated sample data)' : ''}</p>
                    <DataChart data={figure} height={300} width={printing ? 640 : undefined} />
                  </ScrollRegion>
                )}
                {s.origin && s.origin !== 'withheld' && (
                  <p className="mt-2 text-xs font-semibold text-muted">{s.origin === 'author' ? AUTHOR_LABEL : ASSEMBLED_LABEL}</p>
                )}
                {/* typed text is set apart in a quotation, on screen and on paper */}
                <div data-origin={s.origin} className={s.origin === 'author' ? 'mt-1 border-l-4 border-line-strong pl-3' : s.origin === 'withheld' ? 'mt-2 rounded-md border border-warn bg-warn-soft p-3' : ''}>
                  <ScrollRegion label={`${s.title} text`} className="prose-report"><SafeMarkdown>{s.content}</SafeMarkdown></ScrollRegion>
                </div>
                {s.edited && <p className="no-print text-xs text-muted">Edited by you</p>}
              </>
            )}
            {!legacy && DRAFTABLE[s.key] && (
              <div className="mt-2">
                <AIAction key={`${report.id}-${s.key}`} projectId={report.project_id} label={`Draft the ${DRAFTABLE[s.key]} section`}
                  request={{ action: 'draft_section', section: s.key as DraftSectionKey }}
                  footer={(response, dismiss) => (
                    <div className="flex flex-wrap items-center gap-2">
                      <Button small variant="primary" onClick={() => { insertDraft(index, response); dismiss() }}>Insert into section</Button>
                      <span className="text-xs text-muted">Adds the draft below your text. Nothing is saved until you save the report.</span>
                    </div>
                  )} />
              </div>
            )}
          </section>
        ))}
        <p className="mt-8 border-t border-line pt-3 text-xs text-muted">Assembled with LabMate. {FOOTER}</p>
      </article>

      {confirm && <ConfirmDialog title="Delete report?" message="This report version will be permanently deleted." confirmLabel="Delete report" busy={remove.isPending} onCancel={() => setConfirm(false)} onConfirm={() => remove.mutate()} />}
    </div>
  )
}
