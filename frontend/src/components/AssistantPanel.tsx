import { useMutation, useQuery } from '@tanstack/react-query'
import { Eraser, Maximize2, MessageSquareText, Minimize2, Send, X } from 'lucide-react'
import { useCallback, useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { api } from '../lib/api'
import type { Project, Provenance } from '../lib/types'
import { CopilotContext, FollowUps, useAIStatus } from './AIAction'
import { EMERGENCY, SAFETY_NOTICES } from '../lib/safety'
import { originOf, OriginTag, ProvenanceNotice } from './provenance'
import { SafeMarkdown } from './SafeMarkdown'
import { Button, cx, ErrorState } from './ui'

type Message = { role: 'user' | 'assistant'; content: string; provenance?: Provenance; followUps?: string[] }
const MAX_QUESTION = 2000

/** Provides the research copilot to a project workspace: its launcher, panel and "ask next" function. */
export function Copilot({ project, children }: { project: Project; children: ReactNode }) {
  const [open, setOpen] = useState(false)
  const [wide, setWide] = useState(false)
  const [messages, setMessages] = useState<Message[]>([])
  const [draft, setDraft] = useState('')
  const end = useRef<HTMLDivElement>(null)
  const input = useRef<HTMLTextAreaElement>(null)
  const launcher = useRef<HTMLButtonElement>(null)

  const ask = useMutation({
    mutationFn: ({ question, history }: { question: string; history: Message[] }) =>
      api.ask(project.id, question, history.slice(-12).map(({ role, content }) => ({ role, content: content.slice(0, 6000) }))),
    onSuccess: (reply, { question }) =>
      setMessages((all) => [...all, { role: 'user', content: question },
        { role: 'assistant', content: reply.answer, provenance: reply.provenance, followUps: reply.follow_up_questions }]),
  })

  const submit = (question: string) => {
    const text = question.trim()
    if (!text || ask.isPending) return
    setDraft('')
    ask.mutate({ question: text, history: messages })
  }
  // Follow-up buttons only open the panel with the question filled in: sending stays a deliberate step.
  const prefill = useCallback((question: string) => {
    setOpen(true)
    setDraft(question.slice(0, MAX_QUESTION))
    setTimeout(() => input.current?.focus(), 0)
  }, [])
  const close = () => {
    setOpen(false)
    setTimeout(() => launcher.current?.focus(), 0)
  }

  useEffect(() => {
    if (open) input.current?.focus()
  }, [open])
  useEffect(() => {
    end.current?.scrollIntoView?.({ block: 'nearest' })
  }, [messages.length, ask.isPending])

  return (
    <CopilotContext.Provider value={prefill}>
      {children}
      {!open ? (
        <button ref={launcher} type="button" onClick={() => setOpen(true)} className="no-print btn btn-primary !fixed bottom-4 right-4 z-30 !rounded-full shadow-raised max-sm:!size-12 max-sm:!p-0">
          <MessageSquareText className="size-5 sm:size-4" aria-hidden /><span className="max-sm:sr-only">Ask assistant</span>
        </button>
      ) : (
        <aside aria-label="Research assistant" onKeyDown={(e) => e.key === 'Escape' && close()}
          className={cx('no-print fixed inset-0 z-50 flex animate-slide-left flex-col border-l border-line bg-surface shadow-raised sm:left-auto', wide ? 'sm:w-[44rem] sm:max-w-full' : 'sm:w-[27rem]')}>
          <PanelHeader project={project} wide={wide} onWide={() => setWide((w) => !w)} onClose={close}
            onClear={messages.length ? () => { setMessages([]); ask.reset() } : undefined} />
          <div className="flex-1 space-y-3 overflow-y-auto p-4" tabIndex={0} aria-label="Conversation" role="log">
            <ContextPreview projectId={project.id} showSuggestions={messages.length === 0 && !ask.isPending} onPick={submit} />
            {messages.map((m, i) =>
              m.role === 'user' ? (
                <p key={i} className="ml-8 whitespace-pre-wrap break-words rounded-lg bg-primary px-3 py-2 text-sm text-white">{m.content}</p>
              ) : (
                <div key={i} className="mr-2 space-y-1 rounded-lg border border-line bg-subtle px-3 py-2">
                  <OriginTag origin={originOf(m.provenance!)} label={m.provenance!.source === 'live_llm' ? `AI answer (${m.provenance!.model ?? 'model not reported'})` : 'Offline fallback'} />
                  <div className="prose-report break-words !text-sm !leading-6"><SafeMarkdown>{m.content}</SafeMarkdown></div>
                  {i === messages.length - 1 && (
                    <>
                      <details className="text-xs"><summary className="py-1 text-muted">About this answer</summary><div className="mt-2"><ProvenanceNotice provenance={m.provenance!} /></div></details>
                      <FollowUps questions={m.followUps} />
                    </>
                  )}
                  {i !== messages.length - 1 && m.provenance!.warnings.length > 0 && <p className="text-xs text-warn">{m.provenance!.warnings.join(' ')}</p>}
                </div>
              ),
            )}
            {ask.isPending && (
              <>
                <p className="ml-8 whitespace-pre-wrap rounded-lg bg-primary px-3 py-2 text-sm text-white">{ask.variables.question}</p>
                <p role="status" className="text-sm text-muted">Waiting for the answer. With live AI, nothing is sent until you confirm. An answer appears once it is complete and has been checked.</p>
              </>
            )}
            {ask.isError && <ErrorState error={ask.error} onRetry={() => ask.mutate(ask.variables!)} />}
            <div ref={end} />
          </div>
          <form className="border-t border-line p-3" onSubmit={(e: FormEvent) => { e.preventDefault(); submit(draft) }}>
            <div className="flex items-end gap-2">
              <label htmlFor="assistant-input" className="sr-only">Your question</label>
              <textarea id="assistant-input" ref={input} className="input resize-none" rows={2} maxLength={MAX_QUESTION} value={draft}
                placeholder="Ask about your research" onChange={(e) => setDraft(e.target.value)}
                onKeyDown={(e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); submit(draft) } }} />
              <Button type="submit" variant="primary" disabled={!draft.trim()} busy={ask.isPending} aria-label="Send question">
                {!ask.isPending && <Send className="size-4" aria-hidden />}
              </Button>
            </div>
            <p className="mt-1 flex justify-between gap-2 text-xs text-muted"><span>Enter sends. Shift+Enter adds a line.</span><span>{draft.length}/{MAX_QUESTION}</span></p>
          </form>
        </aside>
      )}
    </CopilotContext.Provider>
  )
}

function PanelHeader({ project, wide, onWide, onClose, onClear }: {
  project: Project; wide: boolean; onWide: () => void; onClose: () => void; onClear?: () => void
}) {
  const { data: reported } = useAIStatus()
  const status = reported && { ...reported, live: reported.live && Boolean(reported.live_result_text) }
  return (
    <div className="border-b border-line px-4 py-3">
      <div className="flex items-center justify-between gap-2">
        <h2 className="font-semibold text-heading">Research copilot</h2>
        <div className="flex items-center gap-1">
          {onClear && <button type="button" className="btn btn-ghost !p-1.5" aria-label="Clear conversation" title="Clear conversation" onClick={onClear}><Eraser className="size-4" aria-hidden /></button>}
          <button type="button" className="btn btn-ghost !hidden !p-1.5 sm:!inline-flex" aria-label={wide ? 'Narrow panel' : 'Widen panel'} onClick={onWide}>
            {wide ? <Minimize2 className="size-4" aria-hidden /> : <Maximize2 className="size-4" aria-hidden />}
          </button>
          <button type="button" className="btn btn-ghost !p-1.5" aria-label="Close assistant" onClick={onClose}><X className="size-4" aria-hidden /></button>
        </div>
      </div>
      <p className="truncate text-xs text-muted">Project: {project.title}</p>
      {status && (
        <p className="mt-1.5 flex flex-wrap items-center gap-1.5 text-xs text-muted">
          <OriginTag origin={status.live ? 'ai' : 'offline'} label={status.live ? `Live AI, requesting ${status.model}` : reported?.live ? 'Live AI off here' : 'Offline mode'} />
          {status.live ? 'You confirm what is shared before each question is sent.' : 'Answers come from a small built-in reference, not a language model.'}
        </p>
      )}
      <p className="mt-1.5 text-xs text-muted">{SAFETY_NOTICES[0]} {SAFETY_NOTICES[3]} <strong>{EMERGENCY}</strong></p>
    </div>
  )
}

function ContextPreview({ projectId, showSuggestions, onPick }: { projectId: number; showSuggestions: boolean; onPick: (q: string) => void }) {
  // a plain read of stored records: opening the panel never calls an AI provider
  const query = useQuery({ queryKey: ['assistant-context', projectId], queryFn: () => api.assistantContext(projectId), refetchOnMount: 'always' })
  if (query.isPending) return <p role="status" className="text-sm text-muted">Reading project context…</p>
  if (query.isError) return <ErrorState error={query.error} onRetry={() => query.refetch()} />
  const { context, suggested_questions: suggestions } = query.data
  return (
    <div className="space-y-2">
      <details className="rounded-md border border-line text-sm">
        <summary className="px-3 py-2 font-medium">What the copilot can see</summary>
        <div className="space-y-2 border-t border-line px-3 py-2">
          <p className="text-xs text-muted">Summaries of this project. The table of data rows is not included. With live AI, only shared columns appear.</p>
          <pre tabIndex={0} aria-label="Project context sent to the copilot" className="max-h-56 overflow-auto whitespace-pre-wrap break-words rounded bg-subtle p-2 text-xs">{JSON.stringify(context, null, 2)}</pre>
        </div>
      </details>
      {showSuggestions && (
        <div className="space-y-1.5">
          <p className="text-sm text-muted">Ask about your question, method, results, models or limitations.</p>
          {suggestions.map((s) => (
            <button key={s} type="button" onClick={() => onPick(s)} className="block w-full rounded-md border border-line px-3 py-2 text-left text-sm hover:bg-subtle">{s}</button>
          ))}
        </div>
      )}
    </div>
  )
}
