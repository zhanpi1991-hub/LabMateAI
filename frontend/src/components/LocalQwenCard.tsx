/** Local Qwen3 in Settings. Every request goes to LabMate's backend, never to the model server, and only after a
 *  button press. The choice to show this panel is saved in this browser; it changes nothing else in LabMate. */
import { useMutation, useQuery } from '@tanstack/react-query'
import { CircleCheck, CircleX, PlugZap, Send } from 'lucide-react'
import { useState } from 'react'
import { api } from '../lib/api'
import type { LocalAIAnswer, LocalAIStatus } from '../lib/types'
import { OriginTag } from './provenance'
import { Button, cx, ErrorState, Field, Notice, Spinner } from './ui'

const STORAGE_KEY = 'labmate-ai-assistance'

const TASK_LABELS: Record<string, string> = {
  explain_term: 'Explain a science term or concept',
  explain_metric: 'Explain what a measure means',
  explain_limitation: 'Explain a limitation',
  report_writing_help: 'What a report section is for',
  explain_research_question: 'Explain a research question',
}

function readChoice(): boolean {
  try {
    return localStorage.getItem(STORAGE_KEY) === 'local_qwen'
  } catch {
    return false
  }
}

function saveChoice(local: boolean) {
  try {
    localStorage.setItem(STORAGE_KEY, local ? 'local_qwen' : 'offline')
  } catch { /* private browsing: the choice lasts until the page is closed */ }
}

const errorText = (error: unknown) => (error instanceof Error ? error.message : 'The request failed.')

function Answer({ answer, label }: { answer: LocalAIAnswer; label: string }) {
  const generated = answer.source === 'live_llm'
  return (
    <div role="region" aria-label={label} className="space-y-2 rounded-md border border-line p-3">
      <OriginTag origin={generated ? 'ai' : 'offline'} label={generated ? 'Written by the local model, unchecked' : 'No model text shown'} />
      {answer.text && <p className="whitespace-pre-wrap break-words">{answer.text}</p>}
      <p className="text-xs text-muted">{answer.notice}</p>
    </div>
  )
}

export function LocalQwenCard() {
  const [selected, setSelected] = useState(readChoice)
  const choose = (local: boolean) => {
    saveChoice(local)
    setSelected(local)
  }

  return (
    <div className="space-y-3">
      <fieldset className="grid gap-2 sm:grid-cols-2">
        <legend className="sr-only">AI assistance on this computer</legend>
        {[
          { local: false, label: 'Offline', help: 'The default. Nothing is sent to a model.' },
          { local: true, label: 'Local Qwen', experimental: true, help: 'A small model run by llama-server on this computer. No account, key or fee. Its answers may be inaccurate.' },
        ].map((option) => (
          <label key={option.label} className={cx('flex cursor-pointer gap-2.5 rounded-md border p-3', selected === option.local ? 'border-primary bg-accent-soft' : 'border-line hover:bg-subtle')}>
            <input type="radio" name="local-ai" className="size-6 shrink-0" checked={selected === option.local}
              onChange={() => choose(option.local)} aria-label={option.label} aria-describedby={`local-ai-${option.local}`} />
            <span id={`local-ai-${option.local}`}>
              <span className="flex flex-wrap items-center gap-2 font-medium">
                {option.label}
                {option.experimental && <span className="rounded border border-warn/30 bg-warn-soft px-1.5 py-0.5 text-xs text-warn">Experimental</span>}
              </span>
              <span className="block text-xs text-muted">{option.help}</span>
            </span>
          </label>
        ))}
      </fieldset>
      <p className="text-xs text-muted">
        Saved in this browser. It affects only this panel: analysis, interpretation, the copilot and reports work as before.
      </p>
      {selected && <LocalPanel />}
    </div>
  )
}

function LocalPanel() {
  const status = useQuery({
    queryKey: ['local-ai-status'], queryFn: api.localStatus, retry: false, refetchOnMount: 'always',
    refetchOnWindowFocus: false, refetchOnReconnect: false,
  })
  const tasks = useQuery({ queryKey: ['local-ai-tasks'], queryFn: api.localTasks, staleTime: Infinity })
  const test = useMutation({ mutationFn: api.localTest, onSettled: () => status.refetch() })

  const [task, setTask] = useState('explain_term')
  const [topic, setTopic] = useState('')
  const [question, setQuestion] = useState('')
  const [passage, setPassage] = useState('')
  const explain = useMutation({ mutationFn: api.localExplain })
  const wording = useMutation({ mutationFn: api.localWording })

  // one request at a time: the model server handles them one by one on this computer
  const asking = test.isPending || explain.isPending || wording.isPending
  const topics = tasks.data?.topics[task] ?? []
  const chosenTopic = topics.includes(topic) ? topic : topics[0] ?? ''
  const needsQuestion = task === 'explain_research_question'

  const checking = status.isFetching
  // an earlier success is never shown while a new check runs or after a check fails
  const current: LocalAIStatus | undefined = !checking && !status.isError ? status.data : undefined
  const connected = current?.connected === true
  const checkedAt = status.dataUpdatedAt ? new Date(status.dataUpdatedAt).toLocaleTimeString() : null

  return (
    <div className="space-y-4 border-t border-line pt-3">
      <Notice>
        <strong>This small model is often wrong.</strong> In testing, some definitions it gave were plainly incorrect.
        LabMate discards some replies by checking their wording, but that cannot tell whether a reply is true. Check
        every statement in a textbook or with your teacher. It sees no data or results and gives no scientific verdict.
        It is not a safety check, and it has not been shown to be suitable for minors.
      </Notice>

      <dl className="grid gap-x-4 gap-y-1 sm:grid-cols-[10rem_minmax(0,1fr)]">
        <dt className="font-medium">Provider</dt><dd>Local Qwen3 (experimental)</dd>
        <dt className="font-medium">Status</dt>
        <dd>
          {checking ? <Spinner label="Checking the local server" /> : (
            <span className={cx('inline-flex items-center gap-1.5 rounded px-2 py-0.5 font-medium', connected ? 'bg-ok-soft text-ok' : 'bg-danger-soft text-danger')}>
              {connected ? <CircleCheck className="size-4" aria-hidden /> : <CircleX className="size-4" aria-hidden />}
              {connected ? 'Connected' : 'Disconnected'}
            </span>
          )}
        </dd>
        <dt className="font-medium">Local server address</dt><dd className="break-all">{status.data?.address ?? 'Not available'}</dd>
        <dt className="font-medium">Model name</dt><dd className="break-all">{status.data?.model ?? 'Not available'}</dd>
        <dt className="font-medium">Last connection result</dt>
        <dd>
          <span role="status">{checking ? 'Checking…' : status.isError ? errorText(status.error) : current ? `${current.message}${checkedAt ? ` (checked ${checkedAt})` : ''}` : 'Not checked'}</span>
        </dd>
      </dl>

      <div className="flex flex-wrap items-center gap-3">
        <Button busy={checking} onClick={() => status.refetch()}><PlugZap className="size-4" aria-hidden />Check connection</Button>
        <Button variant="primary" busy={test.isPending} disabled={asking} onClick={() => test.mutate()}><Send className="size-4" aria-hidden />Test prompt</Button>
        <span className="text-xs text-muted">The test sends one fixed sentence, with no project data. A reply can take a while.</span>
      </div>
      {test.isError && <ErrorState error={test.error} />}
      {test.data && !test.isPending && (
        test.data.ok ? (
          <div role="region" aria-label="Test reply" className="space-y-2 rounded-md border border-line p-3">
            <OriginTag origin="ai" label="Written by the local model, unchecked" />
            <p className="whitespace-pre-wrap break-words">{test.data.reply}</p>
            <p className="text-xs text-muted">{test.data.message}{test.data.model ? ` Reported model file: ${test.data.model}.` : ''}</p>
          </div>
        ) : <p role="alert" className="rounded-md bg-danger-soft p-3 text-danger">{test.data.message}</p>
      )}

      <form className="space-y-3 border-t border-line pt-3" onSubmit={(event) => {
        event.preventDefault()
        explain.mutate(needsQuestion ? { task, research_question: question.trim() } : { task, topic: chosenTopic })
      }}>
        <h3 className="font-semibold">Ask for an explanation</h3>
        {tasks.isError && <ErrorState error={tasks.error} onRetry={() => tasks.refetch()} />}
        <Field label="Kind of help">
          {(id) => (
            <select id={id} className="input w-full" value={task} onChange={(e) => { setTask(e.target.value); explain.reset() }}>
              {Object.entries(TASK_LABELS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select>
          )}
        </Field>
        {needsQuestion ? (
          <Field label="Research question to explain" hint="Only this text is sent. Do not type names or other personal details: they are not detected.">
            {(id) => <textarea id={id} className="input w-full" rows={2} maxLength={tasks.data?.max_question_characters ?? 500} value={question} onChange={(e) => setQuestion(e.target.value)} />}
          </Field>
        ) : (
          <Field label="Topic" hint="Only the topic's name is sent, never a value from your data.">
            {(id) => (
              <select id={id} className="input w-full" value={chosenTopic} onChange={(e) => { setTopic(e.target.value); explain.reset() }}>
                {topics.map((value) => <option key={value} value={value}>{value.replaceAll('_', ' ')}</option>)}
              </select>
            )}
          </Field>
        )}
        <Button type="submit" busy={explain.isPending} disabled={asking || (needsQuestion ? !question.trim() : !chosenTopic)}>Explain</Button>
        {explain.isError && <ErrorState error={explain.error} />}
        {explain.data && !explain.isPending && <Answer answer={explain.data} label="Explanation" />}
      </form>

      <form className="space-y-3 border-t border-line pt-3" onSubmit={(event) => {
        event.preventDefault()
        wording.mutate(passage.trim())
      }}>
        <h3 className="font-semibold">Improve the wording of a short passage</h3>
        <Field label="Your passage" hint="Only this text is sent. Do not paste data, names or other personal details. Nothing is saved or put into a report.">
          {(id) => <textarea id={id} className="input w-full" rows={4} maxLength={tasks.data?.max_passage_characters ?? 600} value={passage} onChange={(e) => { setPassage(e.target.value); wording.reset() }} />}
        </Field>
        <Button type="submit" busy={wording.isPending} disabled={asking || !passage.trim()}>Suggest wording</Button>
        {wording.isError && <ErrorState error={wording.error} />}
        {wording.data && !wording.isPending && (
          <>
            <Answer answer={wording.data} label="Suggested wording" />
            {wording.data.text && (
              <p className="text-xs text-muted">Compare it with your text word by word. LabMate cannot detect every change of meaning.</p>
            )}
          </>
        )}
      </form>
    </div>
  )
}
