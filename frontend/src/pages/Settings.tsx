import { useMutation, useQuery } from '@tanstack/react-query'
import { CircleCheck, CircleX, PlugZap } from 'lucide-react'
import type { ReactNode } from 'react'
import { LocalQwenCard } from '../components/LocalQwenCard'
import { OriginTag } from '../components/provenance'
import { Button, cx, ErrorState, Notice, PageHeader, Spinner } from '../components/ui'
import { api } from '../lib/api'
import { useTheme, type ThemeChoice } from '../lib/theme'

const THEMES: { value: ThemeChoice; label: string; help: string }[] = [
  { value: 'light', label: 'Light', help: 'The default.' },
  { value: 'dark', label: 'Dark', help: 'Easier in low light. Printing and PNG export stay light.' },
  { value: 'system', label: 'Match my device', help: 'Follows your operating system.' },
]

const SECTIONS = [
  ['appearance', 'Appearance'], ['local-ai', 'Local AI'], ['ai-provider', 'Cloud AI provider'], ['data-sent', 'Data sent to AI'], ['limits', 'Limits and privacy'],
]

function Card({ id, title, children }: { id: string; title: string; children: ReactNode }) {
  return (
    <section id={id} aria-labelledby={`${id}-title`} className="panel scroll-mt-20 p-4 sm:p-5">
      <h2 id={`${id}-title`} className="section-title">{title}</h2>
      <div className="mt-3 space-y-3 text-sm">{children}</div>
    </section>
  )
}

export default function Settings() {
  const { choice, setTheme } = useTheme()
  const status = useQuery({ queryKey: ['ai-status'], queryFn: api.aiStatus, refetchOnMount: 'always' })
  const test = useMutation({ mutationFn: api.testAI })

  return (
    <div className="space-y-5">
      <PageHeader title="Settings" description="Appearance, the AI provider and what this workspace does with your data."
        crumbs={[{ label: 'Dashboard', to: '/app' }, { label: 'Settings' }]} />

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-[11rem_minmax(0,1fr)]">
        <nav aria-label="Settings sections" className="flex flex-wrap gap-1 self-start lg:sticky lg:top-6 lg:flex-col">
          {SECTIONS.map(([id, label]) => <a key={id} href={`#${id}`} className="btn btn-ghost btn-sm !justify-start">{label}</a>)}
        </nav>
        <div className="min-w-0 space-y-5">

      <Card id="appearance" title="Appearance">
        <fieldset className="grid gap-2 sm:grid-cols-3">
          <legend className="sr-only">Theme</legend>
          {THEMES.map((t) => (
            <label key={t.value} className={cx('flex cursor-pointer gap-2.5 rounded-md border p-3', choice === t.value ? 'border-primary bg-accent-soft' : 'border-line hover:bg-subtle')}>
              <input type="radio" name="theme" className="size-6 shrink-0" checked={choice === t.value} onChange={() => setTheme(t.value)} aria-describedby={`theme-${t.value}`} />
              <span><span className="block font-medium">{t.label}</span><span id={`theme-${t.value}`} className="block text-xs text-muted">{t.help}</span></span>
            </label>
          ))}
        </fieldset>
        <p className="text-xs text-muted">Saved in this browser.</p>
      </Card>

      <Card id="local-ai" title="AI on this computer">
        <LocalQwenCard />
      </Card>

      <Card id="ai-provider" title="Cloud AI provider">
        {status.isPending ? <Spinner label="Checking configuration" /> : status.isError ? <ErrorState error={status.error} onRetry={() => status.refetch()} /> : (
          <>
            <div className="flex flex-wrap items-center gap-2">
              <OriginTag origin={status.data.live && status.data.live_result_text ? 'ai' : 'offline'}
                label={!status.data.live ? 'Offline mode' : status.data.live_result_text ? 'Live AI configured' : 'Provider configured, AI features off'} />
              {status.data.live && <span>{status.data.provider}, requested model: <strong>{status.data.model}</strong></span>}
            </div>
            <p className="text-muted">{status.data.message}</p>
            {status.data.configuration_problem && <Notice><strong>Configuration problem:</strong> {status.data.configuration_problem}</Notice>}
            <div className="flex flex-wrap items-center gap-3">
              <Button busy={test.isPending} disabled={!status.data.live} onClick={() => test.mutate()}><PlugZap className="size-4" aria-hidden />Test connection</Button>
              <span className="text-xs text-muted">{status.data.live ? 'Sends one fixed test prompt (no project data), at most 128 output tokens, without retries. Your provider may charge for it.' : 'Available once a provider is configured.'}</span>
            </div>
            {test.isError && <ErrorState error={test.error} onRetry={() => test.mutate()} />}
            {test.data && (
              <p role="status" className={cx('flex items-start gap-2 rounded-md p-3', test.data.ok ? 'bg-ok-soft text-ok' : 'bg-danger-soft text-danger')}>
                {test.data.ok ? <CircleCheck className="mt-0.5 size-4 shrink-0" aria-hidden /> : <CircleX className="mt-0.5 size-4 shrink-0" aria-hidden />}{test.data.message}
              </p>
            )}
          </>
        )}
        <div className="border-t border-line pt-3">
          <h3 className="font-semibold">Configure a provider</h3>
          <p className="mt-1 text-muted">Keys are read by the backend only. This page cannot see or change them.</p>
          <p className="mt-1 text-muted"><strong>Live AI is locked.</strong> It stays off until an authorized adult has reviewed provider eligibility, account ownership, billing, privacy and terms (<code className="rounded bg-subtle px-1">AI_PROVIDER_REVIEW.md</code>) and recorded that review in the code. No setting on this computer unlocks it. After a review:</p>
          <ol className="mt-2 list-decimal space-y-1 pl-5 text-muted">
            <li>Create <code className="rounded bg-subtle px-1">backend/.env</code> (start from <code className="rounded bg-subtle px-1">backend/.env.example</code>).</li>
            <li>Live AI is off until the file sets <code className="rounded bg-subtle px-1">LABMATE_LIVE_AI=true</code>. A key on its own never turns it on, and keys in system environment variables are not read.</li>
            <li>For Claude set <code className="rounded bg-subtle px-1">AI_PROVIDER=anthropic</code> and <code className="rounded bg-subtle px-1">ANTHROPIC_API_KEY</code>. <code className="rounded bg-subtle px-1">ANTHROPIC_MODEL</code> is optional.</li>
            <li>For an OpenAI-compatible service set <code className="rounded bg-subtle px-1">LLM_API_KEY</code>, <code className="rounded bg-subtle px-1">LLM_MODEL</code> and, if needed, <code className="rounded bg-subtle px-1">LLM_BASE_URL</code>.</li>
            <li>Restart the backend, then test the connection here.</li>
          </ol>
        </div>
      </Card>

      <Card id="data-sent" title="What is sent to a live AI provider">
        <ul className="list-disc space-y-1 pl-5 text-muted">
          <li>All cloud AI features are switched off. Only the connection test (a fixed prompt) can contact a provider, and only when you press Test connection. Opening pages never calls the provider.</li>
          <li>Local Qwen is separate and stays on this computer. When you press a button in that panel it is sent only the topic you chose, or the question or passage you typed there. It is never sent datasets, results or project records.</li>
          <li>The planning worksheet is made by fixed rules and is not sent. LabMate does not generate practical procedures.</li>
          <li>The points below describe what the switched-off features were built to send, after you confirm the exact text in a preview.</li>
          <li>Project text and planning worksheets. For the CSV columns you share under Data: names, descriptions and calculated summaries. These include real values such as minimum, median, maximum and flagged outliers.</li>
          <li>The assistant would also send your recent conversation.</li>
          <li>Not sent: the data table, columns you did not share, identifier columns, uploaded filenames, or saved report and interpretation text from the project record. Email addresses are removed.</li>
          <li>Names typed into project text or questions are not detected. Check the preview. In offline mode nothing is sent.</li>
        </ul>
      </Card>

      <Card id="limits" title="Workspace limits and privacy">
        {status.data && (
          <p className="text-muted">Uploads: up to {status.data.limits.max_upload_mb} MB, {status.data.limits.max_rows.toLocaleString('en-GB')} rows and {status.data.limits.max_columns} columns.</p>
        )}
        <p className="text-muted">Projects are stored on this computer. There are no user accounts or login, so do not expose the app to other people or the internet.</p>
      </Card>
        </div>
      </div>
    </div>
  )
}
