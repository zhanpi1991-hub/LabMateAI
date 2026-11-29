import { useMutation, useQuery } from '@tanstack/react-query'
import { Sparkles, X } from 'lucide-react'
import { createContext, useContext, type ReactNode } from 'react'
import { api } from '../lib/api'
import type { ActionRequest, ActionResponse } from '../lib/types'
import { ProvenanceNotice } from './provenance'
import { SafeMarkdown } from './SafeMarkdown'
import { Button, ErrorState } from './ui'

/** Lets any result send a follow-up question to the research copilot. */
export const CopilotContext = createContext<((question: string) => void) | null>(null)
export const useAskCopilot = () => useContext(CopilotContext)

export const useAIStatus = () => useQuery({ queryKey: ['ai-status'], queryFn: api.aiStatus })

/** Says, before anything is sent, whether pressing an AI button uses a paid provider. */
export function AIModeHint() {
  const { data } = useAIStatus()
  if (!data) return null
  return (
    <span className="text-xs text-muted">
      {!data.live ? 'Offline mode: rule-based result, nothing is sent.'
        : data.live_result_text ? 'You confirm what is shared before anything is sent. Requests may cost money.'
          : 'Live AI text is switched off here: offline fallback, nothing is sent.'}
    </span>
  )
}

export function FollowUps({ questions }: { questions?: string[] }) {
  const ask = useAskCopilot()
  if (!ask || !questions?.length) return null
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <span className="text-xs font-semibold text-muted">Ask next:</span>
      {questions.map((q) => (
        <button key={q} type="button" onClick={() => ask(q)} className="rounded-md border border-line px-2 py-1 text-left text-xs text-text hover:bg-subtle">{q}</button>
      ))}
    </div>
  )
}

export function ActionResultView({ response, children }: { response: ActionResponse; children?: ReactNode }) {
  const { content, provenance } = response
  return (
    <div className="space-y-3">
      <ProvenanceNotice provenance={provenance} />
      <div className="prose-report !text-sm !leading-6">
        {content.summary && <SafeMarkdown>{content.summary}</SafeMarkdown>}
        {content.text && <SafeMarkdown>{content.text}</SafeMarkdown>}
        {content.points && <ul>{content.points.map((p, i) => <li key={i}>{p}</li>)}</ul>}
      </div>
      {Boolean(content.caveats?.length) && (
        <div className="rounded-md border border-line bg-subtle p-3 text-sm">
          <p className="font-semibold">Keep in mind</p>
          <ul className="mt-1 list-disc space-y-1 pl-5">{content.caveats!.map((c, i) => <li key={i}>{c}</li>)}</ul>
        </div>
      )}
      <FollowUps questions={content.follow_up_questions} />
      {children}
    </div>
  )
}

/**
 * One explicit, user-triggered AI action. Nothing runs until the button is pressed, the button is
 * disabled while a request is running, and the result is never saved or applied automatically.
 * Give it a `key` that changes with the request so stale results are not shown for other records.
 */
export function AIAction({ projectId, request, label, description, footer }: {
  projectId: number
  request: ActionRequest
  label: string
  description?: string
  footer?: (response: ActionResponse, dismiss: () => void) => ReactNode
}) {
  const run = useMutation({ mutationFn: () => api.runAction(projectId, request) })
  return (
    <div className="no-print space-y-2" data-testid={`ai-action-${request.action}`}>
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <Button small busy={run.isPending} onClick={() => run.mutate()}>
          {!run.isPending && <Sparkles className="size-3.5 text-ai" aria-hidden />}{label}
        </Button>
        {!run.data && !run.isPending && <AIModeHint />}
      </div>
      {description && !run.data && <p className="text-xs text-muted">{description}</p>}
      {run.isPending && <p role="status" className="text-sm text-muted">Working. A live request can take up to a minute.</p>}
      {run.isError && <ErrorState error={run.error} onRetry={() => run.mutate()} />}
      {run.data && !run.isPending && (
        <section aria-label={`${label} result`} className="relative animate-rise rounded-panel border border-ai/30 bg-surface p-4 shadow-card">
          <button type="button" className="btn btn-ghost !absolute right-2 top-2 !p-1.5" aria-label={`Dismiss ${label} result`} onClick={() => run.reset()}>
            <X className="size-4" aria-hidden />
          </button>
          <div className="pr-8">
            <ActionResultView response={run.data}>{footer?.(run.data, () => run.reset())}</ActionResultView>
          </div>
        </section>
      )}
    </div>
  )
}
