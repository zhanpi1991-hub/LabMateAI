/** Local Qwen in Settings, with a mocked LabMate API. No model is contacted. */
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { renderApp } from './helpers'

const offline = {
  live: false, live_result_text: false, provider: null, model: null, message: 'Live AI is off.',
  configuration_problem: null, limits: { max_upload_mb: 5, max_rows: 5, max_columns: 5 },
}
const connected = {
  provider: 'local_qwen', name: 'Local Qwen3', connected: true, address: 'http://127.0.0.1:8080', model: 'Qwen3-0.6B',
  message: 'The local model server answered its health check.',
}
const disconnected = { ...connected, connected: false, message: 'The local model server cannot be reached.' }
const tasks = {
  topics: {
    explain_term: ['mean', 'variable'], explain_metric: ['slope'], explain_limitation: ['small sample'],
    report_writing_help: ['future_work'],
  },
  max_question_characters: 500, max_passage_characters: 600,
}
const testOk = { ok: true, reply: 'REPLY-MARKER ready to help.', model: 'q.gguf', message: 'The local model replied.' }

type Route = (body: unknown) => [number, unknown] | Promise<[number, unknown]>

function mockApi(routes: Record<string, Route> = {}) {
  const calls: { key: string; url: string; body: unknown }[] = []
  const all: Record<string, Route> = {
    'GET /api/ai/status': () => [200, offline], 'GET /api/projects': () => [200, []],
    'GET /api/ai/local/status': () => [200, connected], 'GET /api/ai/local/tasks': () => [200, tasks],
    'POST /api/ai/local/test': () => [200, testOk], ...routes,
  }
  vi.stubGlobal('fetch', vi.fn(async (url: string, options: RequestInit = {}) => {
    const key = `${options.method ?? 'GET'} ${url}`
    const body = options.body ? JSON.parse(options.body as string) : undefined
    calls.push({ key, url, body })
    const [status, payload] = await (all[key] ?? (() => [404, { error: { message: 'no route', code: 'x' } }]))(body)
    return new Response(JSON.stringify(payload), { status })
  }))
  return calls
}

async function card() {
  return within(await screen.findByRole('region', { name: 'AI on this computer' }))
}
async function selectLocal() {
  const user = userEvent.setup()
  const area = await card()
  await user.click(area.getByRole('radio', { name: 'Local Qwen' }))
  return { user, area }
}
const localCalls = (calls: { key: string }[]) => calls.filter((c) => c.key.includes('/ai/local/'))

afterEach(() => {
  localStorage.clear()
  document.documentElement.classList.remove('dark')
})

describe('Local Qwen in Settings', () => {
  it('is offered, with offline as the default, and contacts nothing until selected', async () => {
    const calls = mockApi()
    renderApp('/app/settings')
    const area = await card()
    expect(area.getByRole('radio', { name: 'Offline' })).toBeChecked()
    expect(area.getByRole('radio', { name: 'Local Qwen' })).not.toBeChecked()
    expect(area.queryByRole('button', { name: 'Test prompt' })).not.toBeInTheDocument()
    expect(localCalls(calls)).toEqual([])
  })

  it('shows a successful connection with its address and model, and remembers the choice', async () => {
    const calls = mockApi()
    renderApp('/app/settings')
    const { area } = await selectLocal()
    expect(await area.findByText('Connected')).toBeInTheDocument()
    expect(area.getByText('Local Qwen3 (experimental)')).toBeInTheDocument()
    expect(area.getByText('http://127.0.0.1:8080')).toBeInTheDocument()
    expect(area.getByText('Qwen3-0.6B')).toBeInTheDocument()
    expect(area.getByText(/answered its health check/)).toBeInTheDocument()
    expect(localStorage.getItem('labmate-ai-assistance')).toBe('local_qwen')
    // the browser talks only to LabMate, never to the model server
    expect(calls.every((c) => c.url.startsWith('/api/'))).toBe(true)
    expect(calls.some((c) => c.key.startsWith('POST'))).toBe(false)
  })

  it.each([
    ['the server is down', (): [number, unknown] => [200, disconnected], /cannot be reached/],
    ['LabMate itself fails', (): [number, unknown] => [500, { error: { message: 'Something went wrong on the server.', code: 'internal_error' } }], /Something went wrong/],
  ])('shows Disconnected when %s, never a success', async (_name, route, message) => {
    mockApi({ 'GET /api/ai/local/status': route })
    renderApp('/app/settings')
    const { area } = await selectLocal()
    expect(await area.findByText('Disconnected')).toBeInTheDocument()
    expect(area.getByText(message)).toBeInTheDocument()
    expect(area.queryByText('Connected')).not.toBeInTheDocument()
  })

  it('checks again on request and drops an earlier success', async () => {
    let up = true
    mockApi({ 'GET /api/ai/local/status': () => [200, up ? connected : disconnected] })
    renderApp('/app/settings')
    const { user, area } = await selectLocal()
    await area.findByText('Connected')
    up = false
    await user.click(area.getByRole('button', { name: 'Check connection' }))
    expect(await area.findByText('Disconnected')).toBeInTheDocument()
    expect(area.queryByText('Connected')).not.toBeInTheDocument()
  })

  it('shows the generated reply to the test prompt, labelled as unchecked', async () => {
    const calls = mockApi()
    renderApp('/app/settings')
    const { user, area } = await selectLocal()
    await user.click(area.getByRole('button', { name: 'Test prompt' }))
    const reply = await area.findByRole('region', { name: 'Test reply' })
    expect(reply).toHaveTextContent('REPLY-MARKER ready to help.')
    expect(reply).toHaveTextContent('unchecked')
    expect(calls.filter((c) => c.key === 'POST /api/ai/local/test')).toHaveLength(1)
    expect(calls.find((c) => c.key === 'POST /api/ai/local/test')!.body).toBeUndefined()
  })

  it('reports an empty reply as a failure and shows no reply box', async () => {
    mockApi({ 'POST /api/ai/local/test': () => [200, { ok: false, reply: null, model: null, message: 'The local model produced no user-facing content.' }] })
    renderApp('/app/settings')
    const { user, area } = await selectLocal()
    await user.click(area.getByRole('button', { name: 'Test prompt' }))
    expect(await area.findByRole('alert')).toHaveTextContent('no user-facing content')
    expect(area.queryByRole('region', { name: 'Test reply' })).not.toBeInTheDocument()
  })

  it('shows a loading state and blocks repeated submissions', async () => {
    let finish: (value: [number, unknown]) => void = () => {}
    const calls = mockApi({ 'POST /api/ai/local/test': () => new Promise((resolve) => { finish = resolve }) })
    renderApp('/app/settings')
    const { user, area } = await selectLocal()
    const button = area.getByRole('button', { name: 'Test prompt' })
    await user.click(button)
    expect(button).toBeDisabled()
    expect(button).toHaveAttribute('aria-busy', 'true')
    expect(area.getByRole('button', { name: 'Explain' })).toBeDisabled()
    await user.type(area.getByLabelText('Your passage'), 'a sentence')
    expect(area.getByRole('button', { name: 'Suggest wording' })).toBeDisabled()
    await user.click(button)
    expect(calls.filter((c) => c.key === 'POST /api/ai/local/test')).toHaveLength(1)
    finish([200, testOk])
    await waitFor(() => expect(button).toBeEnabled())
  })

  it('sends only the chosen topic, then only the typed question', async () => {
    const calls = mockApi({ 'POST /api/ai/local/explain': () => [200, { text: 'EXPLANATION-MARKER', source: 'live_llm', notice: 'It can be wrong.', model: 'q' }] })
    renderApp('/app/settings')
    const { user, area } = await selectLocal()
    await waitFor(() => expect(area.getByRole('button', { name: 'Explain' })).toBeEnabled())
    await user.selectOptions(area.getByLabelText('Topic'), 'variable')
    await user.click(area.getByRole('button', { name: 'Explain' }))
    const answer = await area.findByRole('region', { name: 'Explanation' })
    expect(answer).toHaveTextContent('EXPLANATION-MARKER')
    expect(answer).toHaveTextContent('unchecked')
    expect(calls.at(-1)!.body).toEqual({ task: 'explain_term', topic: 'variable' })
    await user.selectOptions(area.getByLabelText('Kind of help'), 'explain_research_question')
    await user.type(area.getByLabelText('Research question to explain'), 'How does it cool?')
    await user.click(area.getByRole('button', { name: 'Explain' }))
    await waitFor(() => expect(calls.at(-1)!.body).toEqual({ task: 'explain_research_question', research_question: 'How does it cool?' }))
  })

  it('says when no model text is shown, and offers no way to insert a rewrite', async () => {
    mockApi({ 'POST /api/ai/local/wording': () => [200, { text: null, source: 'local_fallback', notice: 'DISCARD-MARKER', model: null }] })
    renderApp('/app/settings')
    const { user, area } = await selectLocal()
    await user.type(area.getByLabelText('Your passage'), 'my sentence')
    await user.click(area.getByRole('button', { name: 'Suggest wording' }))
    const answer = await area.findByRole('region', { name: 'Suggested wording' })
    expect(answer).toHaveTextContent('No model text shown')
    expect(answer).toHaveTextContent('DISCARD-MARKER')
    expect(area.queryByRole('button', { name: /insert|apply|use this/i })).not.toBeInTheDocument()
  })

  it('is labelled experimental, with the inaccuracy warning visible before it is selected', async () => {
    mockApi()
    renderApp('/app/settings')
    const area = await card()
    const option = area.getByRole('radio', { name: 'Local Qwen' })
    expect(option).toHaveAccessibleDescription(/Experimental.*answers may be inaccurate/i)
    expect(area.getByText('Experimental')).toBeVisible()
  })

  it('puts the warning before any generated text can appear', async () => {
    mockApi()
    renderApp('/app/settings')
    const { user, area } = await selectLocal()
    await user.click(area.getByRole('button', { name: 'Test prompt' }))
    const reply = await area.findByRole('region', { name: 'Test reply' })
    const warning = area.getByText(/This small model is often wrong/)
    expect(warning.compareDocumentPosition(reply) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    expect(warning.compareDocumentPosition(area.getByRole('button', { name: 'Test prompt' })) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('warns that the model is often wrong and gives no verdict', async () => {
    mockApi()
    renderApp('/app/settings')
    const { area } = await selectLocal()
    const text = area.getByText(/This small model is often wrong/).parentElement!
    expect(text).toHaveTextContent('no scientific verdict')
    expect(text).toHaveTextContent('has not been shown to be suitable for minors')
  })

  it('switches back to offline and stops contacting the local model', async () => {
    const calls = mockApi()
    renderApp('/app/settings')
    const { user, area } = await selectLocal()
    await area.findByText('Connected')
    await user.click(area.getByRole('radio', { name: 'Offline' }))
    expect(area.queryByRole('button', { name: 'Test prompt' })).not.toBeInTheDocument()
    expect(localStorage.getItem('labmate-ai-assistance')).toBe('offline')
    const before = localCalls(calls).length
    await new Promise((resolve) => setTimeout(resolve, 50))
    expect(localCalls(calls)).toHaveLength(before)
  })

  it.each(['light', 'dark'])('works in the %s theme using theme colours only', async (theme) => {
    localStorage.setItem('labmate-theme', theme)
    mockApi()
    renderApp('/app/settings')
    const { user, area } = await selectLocal()
    expect(await area.findByText('Connected')).toBeInTheDocument()
    await user.click(area.getByRole('button', { name: 'Test prompt' }))
    await area.findByRole('region', { name: 'Test reply' })
    const region = screen.getByRole('region', { name: 'AI on this computer' })
    // fixed colours would not follow the theme
    expect(region.innerHTML).not.toMatch(/(bg|text|border)-(white|black|gray|slate|zinc|red|green|blue)\b|#[0-9a-f]{6}/i)
  })
})
