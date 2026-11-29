/** The privacy preview, the column allow-list and honest model labels. The API is mocked. */
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { ProvenanceNotice } from '../components/provenance'
import type { Column, Dataset, Project, Provenance } from '../lib/types'
import { renderApp } from './helpers'

const project: Project = {
  id: 1, title: 'Cooling study', research_question: 'How does water cool?', field: 'Physics', description: '',
  hypothesis: 'It cools.', status: 'planning', is_sample: false, created_at: '2026-11-27T10:00:00',
  updated_at: '2026-11-27T10:00:00', dataset_count: 1, analysis_count: 0, experiment_count: 0, report_count: 0,
  interpretation_count: 0,
}
const live = {
  live: true, provider: 'anthropic', model: 'claude-requested', message: 'Configured.', configuration_problem: null,
  limits: { max_upload_mb: 5, max_rows: 50000, max_columns: 100 },
}
const base: Provenance = {
  source: 'live_llm', provider: 'anthropic', model: 'claude-served', requested_model: 'claude-requested',
  fallback_used: true, notice: 'You requested claude-requested.', failure: null, warnings: [],
  generated_at: '2026-11-27T10:00:00Z',
}
const needsConsent = {
  error: {
    code: 'sharing_confirmation_required', message: 'Confirm what will be shared.',
    details: {
      token: 'token-123', destination: 'api.anthropic.com (Anthropic)', requested_model: 'claude-requested',
      instructions: 'SYSTEM-RULES', messages: [{ role: 'user', content: 'EXACT-OUTGOING-TEXT' }],
    },
  },
}
const answer = {
  action: 'error_sources', content: { summary: 'Possible sources.', points: ['Calibration offset.'], caveats: [], follow_up_questions: [] },
  provenance: base,
}

type Call = { key: string; headers: Record<string, string>; body: unknown }

function mockApi(routes: Record<string, (call: Call) => [number, unknown]>) {
  const calls: Call[] = []
  const defaults: Record<string, () => [number, unknown]> = {
    'GET /api/ai/status': () => [200, live],
    'GET /api/projects': () => [200, [project]],
    'GET /api/projects/1': () => [200, project],
    'GET /api/projects/1/assistant/context': () => [200, { context: {}, suggested_questions: [], max_characters: 24000 }],
  }
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    const call = {
      key: `${init?.method ?? 'GET'} ${url.split('?')[0]}`, headers: (init?.headers ?? {}) as Record<string, string>,
      body: typeof init?.body === 'string' ? JSON.parse(init.body) : init?.body,
    }
    calls.push(call)
    const handler = routes[call.key] ?? defaults[call.key]
    if (!handler) return new Response(JSON.stringify({ error: { message: `No mock for ${call.key}` } }), { status: 404 })
    const [status, payload] = handler(call)
    return new Response(JSON.stringify(payload), { status })
  }))
  return calls
}

const actions = 'POST /api/projects/1/ai/actions'
const consentRoute = (call: Call): [number, unknown] =>
  call.headers['X-AI-Consent'] === 'token-123' ? [200, answer] : [428, needsConsent]

async function pressAI() {
  const user = userEvent.setup()
  renderApp('/app/projects/1')
  await user.click(await screen.findByRole('button', { name: 'Identify experimental limitations' }))
  const dialog = await screen.findByRole('dialog', { name: 'Confirm what will be shared' })
  return { user, dialog }
}

describe('privacy preview', () => {
  it('shows the exact outgoing text and where it goes before anything is sent', async () => {
    const calls = mockApi({ [actions]: consentRoute })
    const { dialog } = await pressAI()
    expect(within(dialog).getByLabelText('Content to be sent')).toHaveTextContent('EXACT-OUTGOING-TEXT')
    expect(within(dialog).getByLabelText('Instructions to be sent')).toHaveTextContent('SYSTEM-RULES')
    expect(dialog).toHaveTextContent('Nothing has been sent')
    expect(dialog).toHaveTextContent('api.anthropic.com (Anthropic)')
    expect(dialog).toHaveTextContent('are not detected')
    expect(within(dialog).getByRole('button', { name: 'Cancel' })).toHaveFocus() // the safe choice
    expect(calls.filter((c) => c.key === actions)).toHaveLength(1)
    expect(calls.find((c) => c.key === actions)!.headers['X-AI-Consent']).toBeUndefined()
  })

  it.each(['Cancel', 'Close dialog'])('sends nothing after %s', async (name) => {
    const calls = mockApi({ [actions]: consentRoute })
    const { user, dialog } = await pressAI()
    await user.click(within(dialog).getByRole('button', { name }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Nothing was sent to the AI provider.')
    expect(calls.filter((c) => c.key === actions)).toHaveLength(1)
  })

  it('sends nothing after Escape', async () => {
    const calls = mockApi({ [actions]: consentRoute })
    const { user } = await pressAI()
    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.queryByRole('dialog')).not.toBeInTheDocument())
    expect(calls.filter((c) => c.key === actions)).toHaveLength(1)
  })

  it('sends once more, with the confirmation token, only after Send', async () => {
    const calls = mockApi({ [actions]: consentRoute })
    const { user, dialog } = await pressAI()
    await user.click(within(dialog).getByRole('button', { name: 'Send to provider' }))
    expect(await screen.findByText('Calibration offset.')).toBeInTheDocument()
    const posts = calls.filter((c) => c.key === actions)
    expect(posts).toHaveLength(2)
    expect(posts[1].headers['X-AI-Consent']).toBe('token-123')
    expect(posts[1].body).toEqual(posts[0].body)
  })

  it('does not loop if the content changed after confirmation', async () => {
    const calls = mockApi({ [actions]: () => [428, needsConsent] })
    const { user, dialog } = await pressAI()
    await user.click(within(dialog).getByRole('button', { name: 'Send to provider' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Confirm what will be shared')
    expect(calls.filter((c) => c.key === actions)).toHaveLength(2)
  })
})

describe('model labels', () => {
  it('names the model the provider reported, not the requested one', () => {
    render(<ProvenanceNotice provenance={base} />)
    expect(screen.getByText('AI-generated (claude-served)')).toBeInTheDocument()
    expect(screen.queryByText('AI-generated (claude-requested)')).not.toBeInTheDocument()
  })

  it('says so when the provider did not report a model', () => {
    render(<ProvenanceNotice provenance={{ ...base, model: null }} />)
    expect(screen.getByText('AI-generated (model not reported)')).toBeInTheDocument()
  })

  it('labels offline results as Offline fallback', () => {
    render(<ProvenanceNotice provenance={{ ...base, source: 'local_fallback', model: null }} />)
    expect(screen.getByText('Offline fallback')).toBeInTheDocument()
  })
})

const column = (name: string, extra: Partial<Column> = {}): Column => ({
  name, type: 'numeric', missing: 0, unique: 3, description: '', identifier: false, share_with_ai: false, ...extra,
} as Column)
const dataset: Dataset = {
  id: 7, project_id: 1, filename: 'run.csv', is_sample: false, created_at: '2026-11-27T10:00:00',
  meta: {
    row_count: 3, column_count: 3, size_bytes: 20, duplicate_rows: 0, warnings: [],
    columns: [column('temperature_c'), column('student_id', { identifier: true }), column('student_name', { type: 'text' })],
  },
}

describe('live AI sharing', () => {
  const routes = {
    'GET /api/projects/1/datasets': (): [number, unknown] => [200, [dataset]],
    'GET /api/datasets/7/preview': (): [number, unknown] => [200, { columns: ['temperature_c'], rows: [{ temperature_c: 1 }], offset: 0, total: 1 }],
    'PUT /api/datasets/7/ai-sharing': (): [number, unknown] => [200, dataset],
  }

  it('starts with nothing shared, blocks identifiers and saves only what is ticked', async () => {
    const calls = mockApi(routes)
    const user = userEvent.setup()
    renderApp('/app/projects/1/data')
    const region = await screen.findByRole('region', { name: 'Live AI sharing' })
    const measurement = within(region).getByRole('checkbox', { name: 'Share temperature_c' })
    expect(measurement).not.toBeChecked()
    expect(within(region).getByRole('checkbox', { name: /student_id \(not allowed/ })).toBeDisabled()
    expect(within(region).queryByRole('checkbox', { name: /student_name/ })).not.toBeInTheDocument() // text column
    expect(within(region).getByRole('button', { name: 'Save sharing choices' })).toBeDisabled()
    await user.click(measurement)
    await user.click(within(region).getByRole('button', { name: 'Save sharing choices' }))
    await waitFor(() => expect(calls.find((c) => c.key === 'PUT /api/datasets/7/ai-sharing')?.body)
      .toEqual({ columns: ['temperature_c'] }))
  })
})

describe('analysis of a dataset with identifiers', () => {
  it('does not select or send identifier columns by default, and says why', async () => {
    const calls = mockApi({
      'GET /api/projects/1/datasets': () => [200, [dataset]],
      'GET /api/datasets/7/analyses': () => [200, []],
      'POST /api/datasets/7/analyses': () => [422, { error: { code: 'stop', message: 'stop here' } }],
    })
    const user = userEvent.setup()
    renderApp('/app/projects/1/analysis')
    await user.click(await screen.findByRole('button', { name: 'Run analysis' }))
    expect(screen.getByRole('checkbox', { name: /student_id/ })).not.toBeChecked()
    expect(screen.getByText(/Looks like an identifier: student_id\. It starts unticked/)).toBeInTheDocument()
    await waitFor(() => expect(calls.find((c) => c.key === 'POST /api/datasets/7/analyses')?.body)
      .toEqual({ columns: ['temperature_c'] }))
  })
})
