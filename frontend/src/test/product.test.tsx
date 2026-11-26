/** Themes, workflow guidance, AI actions, the copilot, settings and accidental-loss protection. */
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { act } from 'react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { EXPONENTIAL, HeroPlot, MODELS, rmseOf, SAMPLE_TEMPS, TIMES } from '../components/HeroPlot'
import { inlineThemeColours } from '../lib/export'
import { applyTheme, setTheme, THEME_KEY } from '../lib/theme'
import type { Project, Report } from '../lib/types'
import { axisTitle } from '../lib/units'
import { nextStage, stages } from '../lib/workflow'
import { renderApp } from './helpers'
import fixture from './models.fixture.json'

const project: Project = {
  id: 1, title: 'Cooling study', research_question: 'How does water cool?', field: 'Physics', description: '',
  hypothesis: 'It cools.', status: 'planning', is_sample: false, created_at: '2026-11-27T10:00:00',
  updated_at: '2026-11-27T10:00:00', dataset_count: 0, analysis_count: 0, experiment_count: 0, report_count: 0,
  interpretation_count: 0,
}
const offline = { live: false, provider: null, model: null, message: 'Offline.', configuration_problem: null, limits: { max_upload_mb: 5, max_rows: 50000, max_columns: 100 } }
const live = { ...offline, live: true, provider: 'anthropic', model: 'claude-test', message: 'Configured.' }
const provenance = {
  source: 'local_fallback' as const, provider: null, model: null, notice: 'It was NOT written by a language model.',
  failure: null, warnings: [] as string[], generated_at: '2026-11-27T10:00:00Z',
}

type Reply = [number, unknown] | Promise<[number, unknown]>

function mockApi(routes: Record<string, (body: unknown) => Reply> = {}) {
  const calls: { key: string; body: unknown }[] = []
  const defaults: Record<string, () => Reply> = {
    'GET /api/ai/status': () => [200, offline],
    'GET /api/projects': () => [200, [project]],
    'GET /api/projects/1': () => [200, project],
    'GET /api/demo/samples': () => [200, [
      { key: 'cooling', title: 'Cooling sample', summary: 's', simulated: true },
      { key: 'spring', title: 'Spring sample', summary: 's', simulated: true },
    ]],
    'GET /api/dashboard': () => [200, { totals: { projects: 1, datasets: 1, analyses: 0, reports: 0 }, by_status: {}, activity: [], recent_analyses: [], recent_datasets: [
      { id: 7, project_id: 1, project_title: 'Cooling study', filename: 'run.csv', is_sample: true, row_count: 21, column_count: 2, created_at: '2026-11-27T10:00:00' }] }],
    'GET /api/projects/1/assistant/context': () => [200, { context: { project: { title: 'Cooling study' } }, suggested_questions: ['How do I make my hypothesis testable?'], max_characters: 24000 }],
    'GET /api/projects/1/experiments': () => [200, []],
  }
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    const key = `${init?.method ?? 'GET'} ${url.split('?')[0]}`
    const body = typeof init?.body === 'string' ? JSON.parse(init.body) : init?.body
    calls.push({ key: `${init?.method ?? 'GET'} ${url}`, body })
    const handler = routes[key] ?? defaults[key]
    if (!handler) return new Response(JSON.stringify({ error: { message: `No mock for ${key}` } }), { status: 404 })
    const [status, payload] = await handler(body)
    return new Response(JSON.stringify(payload), { status })
  }))
  return calls
}

const posts = (calls: { key: string; body: unknown }[]) => calls.filter((c) => !c.key.startsWith('GET'))

beforeEach(() => {
  localStorage.clear()
  document.documentElement.dataset.theme = 'light'
})

describe('theme', () => {
  it('is light by default, persists the choice and restores it', async () => {
    applyTheme()
    expect(document.documentElement.dataset.theme).toBe('light')
    mockApi()
    const user = userEvent.setup()
    renderApp('/')
    await user.click(screen.getByRole('button', { name: 'Switch to dark theme' }))
    expect(document.documentElement.dataset.theme).toBe('dark')
    expect(localStorage.getItem(THEME_KEY)).toBe('dark')
    document.documentElement.dataset.theme = 'light'
    applyTheme() // what happens on the next visit
    expect(document.documentElement.dataset.theme).toBe('dark')
    expect(screen.getByRole('button', { name: 'Switch to light theme' })).toBeInTheDocument()
  })

  it('survives unavailable storage', () => {
    const broken = vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => { throw new Error('blocked') })
    expect(() => applyTheme()).not.toThrow()
    broken.mockRestore()
  })

  it('can be chosen in settings', async () => {
    mockApi()
    const user = userEvent.setup()
    renderApp('/app/settings')
    await user.click(await screen.findByRole('radio', { name: /Dark/ }))
    expect(document.documentElement.dataset.theme).toBe('dark')
    act(() => setTheme('light'))
    expect(screen.getByRole('radio', { name: /Light/ })).toBeChecked()
  })

  it('replaces CSS variables before a chart is exported', () => {
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg')
    svg.innerHTML = '<path stroke="var(--color-chart-data)" style="fill: var(--color-text)"></path>'
    inlineThemeColours(svg)
    expect(svg.innerHTML).not.toContain('var(')
  })
})

describe('landing figure', () => {
  it('uses parameters that match the backend fit of the same simulated data', () => {
    const values = Object.fromEntries(fixture.exponential.parameters.map((p) => [p.name, p.value]))
    expect(EXPONENTIAL.C).toBeCloseTo(values.C, 3)
    expect(EXPONENTIAL.A).toBeCloseTo(values.A, 3)
    expect(EXPONENTIAL.k).toBeCloseTo(values.k, 7)
    expect(SAMPLE_TEMPS).toEqual(fixture.points.map((p) => p.actual))
    expect(TIMES).toEqual(fixture.points.map((p) => p.x))
    expect(rmseOf('linear')).toBeCloseTo(fixture.linear.rmse, 4)
    expect(rmseOf('exponential')).toBeCloseTo(fixture.exponential.rmse, 4)
    expect(MODELS.exponential.predict(0)).toBeCloseTo(79.83, 1)
  })

  it('switches the model and its residual explanation, and stays labelled simulated', async () => {
    const user = userEvent.setup()
    render(<HeroPlot />)
    expect(screen.getByText('Simulated sample data')).toBeInTheDocument()
    expect(screen.getByText(/yet the errors form a U shape/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Exponential decay' }))
    expect(screen.getByText(/it does not prove the model true/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Exponential decay' })).toHaveAttribute('aria-pressed', 'true')
  })
})

describe('research workflow', () => {
  it('derives stages only from stored records', () => {
    expect(stages(project).map((s) => s.done)).toEqual([true, false, false, false, false, false])
    expect(nextStage({ ...project, hypothesis: '' })!.key).toBe('question')
    expect(nextStage(project)!.key).toBe('design')
    expect(nextStage({ ...project, dataset_count: 1 })!.key).toBe('analysis') // a missing plan never blocks existing data
    const complete = { ...project, dataset_count: 1, analysis_count: 1, interpretation_count: 1, report_count: 1 }
    expect(nextStage(complete)!.key).toBe('design')
    expect(nextStage({ ...complete, experiment_count: 1 })).toBeNull()
  })

  it('shows what is recorded, what is missing and what to do next', async () => {
    mockApi({ 'GET /api/projects/1': () => [200, { ...project, dataset_count: 2 }] })
    renderApp('/app/projects/1')
    expect(await screen.findByText('2 of 6 stages recorded')).toBeInTheDocument()
    expect(screen.getByText('2 datasets uploaded.')).toBeInTheDocument()
    expect(screen.getByText('Next: Run the analysis')).toBeInTheDocument()
    expect(screen.getByRole('navigation', { name: 'Breadcrumb' })).toHaveTextContent('ProjectsCooling study')
  })

  it('onboards a new workspace without inventing activity', async () => {
    mockApi({ 'GET /api/projects': () => [200, []] })
    renderApp('/app')
    expect(await screen.findByRole('heading', { name: 'Start your first research project' })).toBeInTheDocument()
    expect(await screen.findByRole('button', { name: 'Load demo project' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Load spring sample' })).toBeInTheDocument()
    expect(screen.getByText(/not experimental evidence/)).toBeInTheDocument()
    expect(screen.queryByText('Recent activity')).not.toBeInTheDocument()
  })

  it('lists recent datasets and labels simulated ones', async () => {
    mockApi()
    renderApp('/app')
    expect(await screen.findByRole('link', { name: 'run.csv' })).toHaveAttribute('href', '/app/projects/1/data?dataset=7')
    expect(screen.getByText('21 rows, 2 columns (simulated)')).toBeInTheDocument()
  })

  it('filters and sorts the projects page', async () => {
    mockApi({ 'GET /api/projects': () => [200, [project, { ...project, id: 2, title: 'Alpha spring', field: 'Chemistry' }]] })
    const user = userEvent.setup()
    renderApp('/app/projects')
    const list = await screen.findByRole('list', { name: 'Projects' })
    await user.selectOptions(screen.getByRole('combobox', { name: 'Sort projects' }), 'title')
    expect(within(list).getAllByRole('link', { name: /Cooling study|Alpha spring/ })[0]).toHaveTextContent('Alpha spring')
    await user.type(screen.getByRole('searchbox', { name: 'Search projects' }), 'chemistry')
    expect(screen.getByText('Showing 1 of 2')).toBeInTheDocument()
  })

  it('switches project from the sidebar selector', async () => {
    mockApi()
    const user = userEvent.setup()
    const { router } = renderApp('/app')
    await screen.findByRole('option', { name: 'Cooling study' })
    await user.selectOptions(screen.getByRole('combobox', { name: 'Current project' }), '1')
    await waitFor(() => expect(router.state.location.pathname).toBe('/app/projects/1'))
  })
})

describe('AI actions', () => {
  const result = {
    action: 'error_sources',
    content: { summary: 'Possible sources.', points: ['Calibration offset.'], caveats: ['Cannot be detected from a file.'], follow_up_questions: ['What is systematic error?'] },
    provenance,
  }

  it('runs only when pressed, shows loading, then a labelled result', async () => {
    let release!: (value: [number, unknown]) => void
    const calls = mockApi({ 'POST /api/projects/1/ai/actions': () => new Promise((resolve) => { release = resolve }) })
    const user = userEvent.setup()
    renderApp('/app/projects/1')
    const button = await screen.findByRole('button', { name: 'Identify experimental limitations' })
    expect(await screen.findByText('Offline mode: rule-based result, nothing is sent.')).toBeInTheDocument()
    expect(posts(calls)).toEqual([]) // opening the page never calls the AI
    await user.click(button)
    expect(screen.getByText(/Working\. A live request/)).toBeInTheDocument()
    expect(button).toBeDisabled()
    await user.click(button)
    expect(posts(calls)).toHaveLength(1) // no duplicate request
    release([200, result])
    const region = await screen.findByRole('region', { name: 'Identify experimental limitations result' })
    expect(region).toHaveTextContent('Offline rule-based')
    expect(region).toHaveTextContent('NOT written by a language model')
    expect(region).toHaveTextContent('Calibration offset.')
    expect(posts(calls)[0].body).toEqual({ action: 'error_sources' })
  })

  it('says before sending that a live provider may cost money', async () => {
    mockApi({ 'GET /api/ai/status': () => [200, live] })
    renderApp('/app/projects/1')
    expect(await screen.findByText('Sends a project summary to your AI provider (may cost money).')).toBeInTheDocument()
  })

  it('shows an error with retry', async () => {
    let attempts = 0
    mockApi({
      'POST /api/projects/1/ai/actions': () =>
        ++attempts === 1 ? [429, { error: { code: 'rate_limited', message: 'Too many AI requests. Please wait a minute and try again.' } }] : [200, result],
    })
    const user = userEvent.setup()
    renderApp('/app/projects/1')
    await user.click(await screen.findByRole('button', { name: 'Identify experimental limitations' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Too many AI requests')
    await user.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByText('Calibration offset.')).toBeInTheDocument()
  })

  it('a follow-up fills the copilot question but does not send it', async () => {
    const calls = mockApi({ 'POST /api/projects/1/ai/actions': () => [200, result] })
    const user = userEvent.setup()
    renderApp('/app/projects/1')
    await user.click(await screen.findByRole('button', { name: 'Identify experimental limitations' }))
    await user.click(await screen.findByRole('button', { name: 'What is systematic error?' }))
    expect(await screen.findByRole('textbox', { name: 'Your question' })).toHaveValue('What is systematic error?')
    expect(posts(calls)).toHaveLength(1)
  })

  it('inserts a report draft only when the author chooses to, labelled and unsaved', async () => {
    const report: Report = {
      id: 4, project_id: 1, created_at: '2026-11-27T10:00:00', updated_at: '2026-11-27T10:00:00',
      content: { title: 'R', figure: null, uses_sample_data: false, dataset_filename: null, generated_at: '2026-11-27T10:00:00Z',
        sections: [{ key: 'discussion', title: 'Discussion', content: 'My own text.', sources: [], needs_input: false, edited: false }] },
    }
    const calls = mockApi({
      'GET /api/projects/1/reports': () => [200, [report]],
      'POST /api/projects/1/ai/actions': () => [200, { action: 'draft_section', content: { text: 'Drafted words.' }, provenance: { ...provenance, source: 'live_llm', model: 'claude-test', warnings: ['Check 12.5'] } }],
    })
    vi.stubGlobal('confirm', vi.fn(() => true))
    const user = userEvent.setup()
    renderApp('/app/projects/1/report')
    await user.click(await screen.findByRole('button', { name: 'Draft the discussion section' }))
    await screen.findByText('Drafted words.')
    expect(screen.queryByRole('textbox', { name: 'Discussion' })).not.toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Insert into section' }))
    const box = screen.getByRole('textbox', { name: 'Discussion' }) as HTMLTextAreaElement
    expect(box.value).toMatch(/^My own text\.\n\n\*\[AI-generated draft \(claude-test\).*\n\nDrafted words\./s)
    expect(box.value).toContain('Check 12.5')
    expect(calls.filter((c) => c.key.startsWith('PUT'))).toEqual([])
    expect(posts(calls)[0].body).toEqual({ action: 'draft_section', section: 'discussion' })
  })
})

describe('research copilot', () => {
  it('shows its context and suggestions without calling the AI, then answers with follow-ups', async () => {
    const calls = mockApi({
      'POST /api/projects/1/assistant': () => [200, { answer: 'Because it can be tested.', follow_up_questions: ['What would count against it?'], provenance }],
    })
    const user = userEvent.setup()
    renderApp('/app/projects/1')
    await user.click(await screen.findByRole('button', { name: 'Ask assistant' }))
    const panel = screen.getByRole('complementary', { name: 'Research assistant' })
    expect(await within(panel).findByText('What the copilot can see')).toBeInTheDocument()
    expect(within(panel).getByText('Offline mode')).toBeInTheDocument()
    expect(posts(calls)).toEqual([])
    await user.click(within(panel).getByRole('button', { name: 'How do I make my hypothesis testable?' }))
    expect(await within(panel).findByText('Because it can be tested.')).toBeInTheDocument()
    expect(within(panel).getByRole('button', { name: 'What would count against it?' })).toBeInTheDocument()
    await user.click(within(panel).getByRole('button', { name: 'Clear conversation' }))
    expect(within(panel).queryByText('Because it can be tested.')).not.toBeInTheDocument()
  })

  it('keeps the question and offers retry after a failure', async () => {
    let attempts = 0
    mockApi({
      'POST /api/projects/1/assistant': () => (++attempts === 1 ? [500, { error: { message: 'Something went wrong on the server.' } }] : [200, { answer: 'Recovered.', provenance }]),
    })
    const user = userEvent.setup()
    renderApp('/app/projects/1')
    await user.click(await screen.findByRole('button', { name: 'Ask assistant' }))
    await user.type(screen.getByRole('textbox', { name: 'Your question' }), 'Why?{Enter}')
    expect(await screen.findByRole('alert')).toHaveTextContent('Something went wrong')
    await user.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByText('Recovered.')).toBeInTheDocument()
  })

  it('closes with Escape and returns focus to its button', async () => {
    mockApi()
    const user = userEvent.setup()
    renderApp('/app/projects/1')
    await user.click(await screen.findByRole('button', { name: 'Ask assistant' }))
    await waitFor(() => expect(screen.getByRole('textbox', { name: 'Your question' })).toHaveFocus())
    await user.keyboard('{Escape}')
    await waitFor(() => expect(screen.getByRole('button', { name: 'Ask assistant' })).toHaveFocus())
  })
})

describe('settings', () => {
  it('never asks for a key and only tests a configured provider on request', async () => {
    const calls = mockApi({ 'GET /api/ai/status': () => [200, live], 'POST /api/ai/test': () => [200, { ok: false, message: 'The Anthropic API key was rejected.' }] })
    const user = userEvent.setup()
    const { container } = renderApp('/app/settings')
    const button = await screen.findByRole('button', { name: 'Test connection' })
    await waitFor(() => expect(button).toBeEnabled())
    expect(container.querySelector('input[type="password"], input[type="text"]')).toBeNull()
    expect(posts(calls)).toEqual([])
    await user.click(button)
    expect(await screen.findByText('The Anthropic API key was rejected.')).toBeInTheDocument()
  })

  it('explains offline mode and configuration problems', async () => {
    mockApi({ 'GET /api/ai/status': () => [200, { ...offline, configuration_problem: 'An OpenAI-compatible provider needs LLM_MODEL to be set.' }] })
    renderApp('/app/settings')
    expect(await screen.findByText(/needs LLM_MODEL/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Test connection' })).toBeDisabled()
  })
})

describe('no accidental loss', () => {
  it('asks before the create dialog throws away typed text', async () => {
    mockApi()
    const confirm = vi.fn(() => false)
    vi.stubGlobal('confirm', confirm)
    const user = userEvent.setup()
    renderApp('/app/projects')
    await user.click(await screen.findByRole('button', { name: 'Create New Research' }))
    await user.keyboard('{Escape}')
    expect(confirm).not.toHaveBeenCalled() // nothing typed
    await user.click(screen.getByRole('button', { name: 'Create New Research' }))
    await user.type(screen.getByLabelText(/Research title/), 'Draft')
    await user.keyboard('{Escape}')
    expect(confirm).toHaveBeenCalledOnce()
    expect(screen.getByRole('dialog')).toBeInTheDocument()
    confirm.mockReturnValue(true)
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  it('blocks Back navigation while a report edit is unsaved', async () => {
    const report = {
      id: 4, project_id: 1, created_at: '2026-11-27T10:00:00', updated_at: '2026-11-27T10:00:00',
      content: { title: 'R', figure: null, uses_sample_data: false, dataset_filename: null, generated_at: '2026-11-27T10:00:00Z',
        sections: [{ key: 'results', title: 'Results', content: 'x', sources: [], needs_input: false, edited: false }] },
    }
    mockApi({ 'GET /api/projects/1/reports': () => [200, [report]] })
    const confirm = vi.fn(() => false)
    vi.stubGlobal('confirm', confirm)
    const user = userEvent.setup()
    const { router } = renderApp('/app/projects/1')
    await screen.findByRole('heading', { name: 'Research workflow' })
    await user.click(within(screen.getByRole('navigation', { name: 'Project sections' })).getByRole('link', { name: 'Report' }))
    await user.click(await screen.findByRole('button', { name: 'Edit report' }))
    await user.type(screen.getByRole('textbox', { name: 'Results' }), ' changed')
    await act(() => router.navigate(-1))
    await waitFor(() => expect(confirm).toHaveBeenCalledOnce())
    expect(router.state.location.pathname).toBe('/app/projects/1/report')
    expect(screen.getByRole('textbox', { name: 'Results' })).toHaveValue('x changed')
    confirm.mockReturnValue(true)
    await act(() => router.navigate(-1))
    await waitFor(() => expect(router.state.location.pathname).toBe('/app/projects/1'))
  })
})

describe('chart labels', () => {
  it('adds units only for recognised suffixes', () => {
    expect(axisTitle('temperature_celsius')).toBe('Temperature (°C)')
    expect(axisTitle('time_seconds')).toBe('Time (s)')
    expect(axisTitle('group_a')).toBe('group_a')
    expect(axisTitle('response')).toBe('response')
  })
})

describe('experiment review', () => {
  const plan = Object.fromEntries(['research_objective', 'research_question', 'hypothesis'].map((k) => [k, 'x']).concat(
    ['independent_variables', 'dependent_variables', 'controlled_variables', 'materials_and_equipment', 'methodology',
      'data_collection_plan', 'potential_error_sources', 'safety_considerations', 'limitations'].map((k) => [k, ['y']] as never)))
  const experiment = (reviewed_at: string | null) => ({
    id: 5, project_id: 1, created_at: '2026-11-27T10:00:00', updated_at: reviewed_at ?? '2026-11-27T10:00:00', plan,
    inputs: { topic: 't', research_question: 'q', field: '', equipment: '', constraints: '', expected_outcome: '' },
    provenance: { ...provenance, source: 'live_llm' as const, model: 'claude-test', reviewed_at },
  })

  it('labels a live plan as AI-generated until the author marks it reviewed', async () => {
    let reviewed: string | null = null
    mockApi({
      'GET /api/projects/1/experiments': () => [200, [experiment(reviewed)]],
      'POST /api/experiments/5/review': () => { reviewed = '2026-11-27T11:00:00Z'; return [200, experiment(reviewed)] },
    })
    const user = userEvent.setup()
    renderApp('/app/projects/1/experiment')
    expect(await screen.findByTestId('review-state')).toHaveTextContent('AI-generated, not yet reviewed.')
    await user.click(screen.getByRole('button', { name: 'Mark as reviewed' }))
    await waitFor(() => expect(screen.getByTestId('review-state')).toHaveTextContent('Reviewed by you on'))
    expect(screen.getByTestId('review-state')).toHaveTextContent('Reviewing is not scientific validation.')
    expect(screen.getByText('AI-generated (claude-test)')).toBeInTheDocument() // origin stays visible
  })
})
