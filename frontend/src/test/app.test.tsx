/** UI tests against a mocked HTTP API. The real API is covered by pytest and the Playwright test. */
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { DataChart } from '../components/DataChart'
import { SafeMarkdown } from '../components/SafeMarkdown'
import { leastSquares } from '../components/HeroPlot'
import { csvCell } from '../lib/export'
import { formatNumber } from '../lib/format'
import type { Analysis, ChartData, Dataset, Project } from '../lib/types'
import { renderApp } from './helpers'

const project: Project = {
  id: 1, title: 'Cooling study', research_question: 'How does water cool?', field: 'Physics', description: '',
  hypothesis: 'It cools.', status: 'planning', is_sample: false, created_at: '2026-11-26T10:00:00',
  updated_at: '2026-11-26T10:00:00', dataset_count: 0, analysis_count: 0, experiment_count: 0, report_count: 0, interpretation_count: 0,
}
const column = (name: string) => ({ name, type: 'numeric' as const, missing: 0, unique: 3, description: '' })
const dataset: Dataset = {
  id: 7, project_id: 1, filename: 'run.csv', is_sample: false, created_at: '2026-11-26T10:00:00',
  meta: { row_count: 3, column_count: 2, size_bytes: 20, columns: [column('t'), column('temp')], duplicate_rows: 0, warnings: [] },
}
const stats = { count: 3, missing: 0, mean: 61.5, median: 62, std: 9.5, min: 52, max: 70.5, q1: 57, q3: 66, iqr: 9 }
const analysis: Analysis = {
  id: 3, dataset_id: 7, created_at: '2026-11-26T10:05:00', statistics: { t: stats, temp: stats }, interpretation: null,
  results: {
    row_count: 3, numeric_columns: ['t', 'temp'], correlation: null, trend: null,
    outliers: { t: { evaluated: false, reason: 'Fewer than 4 values.', points: [] } },
    quality: { missing_by_column: {}, duplicate_rows: 0, duplicate_row_numbers: [], issues: ['Small dataset (3 rows).'] },
    methods: { significance: 'No hypothesis tests.' },
  },
}
const chart: ChartData = {
  type: 'line', x: 't', y: 'temp', x_label: 't', y_label: 'temp', notes: [],
  points: [{ x: 0, y: 70.5 }, { x: 1, y: 62 }, { x: 2, y: 52 }],
}

type Handler = (init?: RequestInit) => [number, unknown]

function mockApi(routes: Record<string, Handler>) {
  const calls: { key: string; body: unknown }[] = []
  const defaults: Record<string, Handler> = {
    'GET /api/ai/status': () => [200, { live: false, provider: null, model: null, message: '', limits: { max_upload_mb: 5, max_rows: 50000, max_columns: 100 } }],
    'GET /api/dashboard': () => [200, { totals: { projects: 1, datasets: 0, analyses: 0, reports: 0 }, by_status: {}, activity: [], recent_analyses: [], recent_datasets: [] }],
    'GET /api/demo/samples': () => [200, []],
    'GET /api/projects/1/assistant/context': () => [200, { context: {}, suggested_questions: [], max_characters: 24000 }],
    'GET /api/projects': () => [200, [project]],
    'GET /api/projects/1': () => [200, project],
  }
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    const key = `${init?.method ?? 'GET'} ${url.split('?')[0]}`
    calls.push({ key, body: init?.body })
    const handler = routes[key] ?? defaults[key]
    if (!handler) return new Response(JSON.stringify({ error: { code: 'not_found', message: `No mock for ${key}` } }), { status: 404 })
    const [status, body] = handler(init)
    return new Response(JSON.stringify(body), { status })
  }))
  return calls
}

const open = (path: string) => renderApp(path)

describe('navigation', () => {
  it('goes from the landing page to the dashboard and into a project', async () => {
    mockApi({})
    const user = userEvent.setup()
    open('/')
    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent('Your Research. Your Data. Your Discovery.')
    expect(screen.getByRole('link', { name: 'Explore Features' })).toHaveAttribute('href', '#features')
    await user.click(screen.getAllByRole('link', { name: 'Start Research' })[0])
    expect(await screen.findByRole('heading', { name: 'Welcome to your lab' })).toBeInTheDocument()
    const list = await screen.findByRole('list', { name: 'Recent research projects' })
    await user.click(await within(list).findByRole('link', { name: 'Cooling study' }))
    const tabs = await screen.findByRole('navigation', { name: 'Project sections' })
    expect(within(tabs).getAllByRole('link').map((l) => l.textContent)).toEqual(
      ['Overview', 'Experiment', 'Data', 'Analysis', 'Models', 'Charts', 'Interpretation', 'Report'])
  })

  it('states clearly that live AI is unavailable', async () => {
    mockApi({})
    open('/app')
    expect(await screen.findByText('Live AI unavailable')).toBeInTheDocument()
  })

  it('shows a not-found page for unknown addresses', () => {
    mockApi({})
    open('/nope')
    expect(screen.getByRole('heading', { name: 'Page not found' })).toBeInTheDocument()
  })
})

describe('project creation', () => {
  it('requires a title and sends the form to the API', async () => {
    const calls = mockApi({
      'GET /api/projects': () => [200, []],
      'POST /api/projects': () => [201, project],
    })
    const user = userEvent.setup()
    open('/app')
    await user.click((await screen.findAllByRole('button', { name: 'Create New Research' }))[0])
    const dialog = await screen.findByRole('dialog')
    await user.click(within(dialog).getByRole('button', { name: 'Create project' }))
    expect(within(dialog).getByRole('alert')).toHaveTextContent('Enter a title')
    expect(calls.some((c) => c.key === 'POST /api/projects')).toBe(false)

    await user.type(within(dialog).getByLabelText(/Research title/), 'Cooling study')
    await user.type(within(dialog).getByLabelText('Hypothesis'), 'It cools.')
    await user.click(within(dialog).getByRole('button', { name: 'Create project' }))
    await waitFor(() => expect(screen.getByRole('heading', { level: 1, name: 'Cooling study' })).toBeInTheDocument())
    const sent = JSON.parse(calls.find((c) => c.key === 'POST /api/projects')!.body as string)
    expect(sent).toMatchObject({ title: 'Cooling study', hypothesis: 'It cools.', status: 'planning' })
  })
})

describe('dataset upload', () => {
  const preview: Handler = () => [200, { columns: ['t', 'temp'], rows: [{ t: 0, temp: 70.5 }, { t: 1, temp: null }], offset: 0, total: 2 }]

  it('uploads a CSV and previews its values', async () => {
    let uploaded = false
    const calls = mockApi({
      'GET /api/projects/1/datasets': () => [200, uploaded ? [dataset] : []],
      'POST /api/projects/1/datasets': () => { uploaded = true; return [201, dataset] },
      'GET /api/datasets/7/preview': preview,
    })
    const user = userEvent.setup()
    open('/app/projects/1/data')
    await user.upload(await screen.findByLabelText('Upload CSV file'), new File(['t,temp\n0,70.5\n'], 'run.csv', { type: 'text/csv' }))
    expect(await screen.findByRole('cell', { name: '70.5' })).toBeInTheDocument()
    expect(screen.getByRole('cell', { name: 'missing' })).toBeInTheDocument()
    expect(calls.find((c) => c.key === 'POST /api/projects/1/datasets')!.body).toBeInstanceOf(FormData)
  })

  it('rejects non-CSV files before uploading', async () => {
    const calls = mockApi({ 'GET /api/projects/1/datasets': () => [200, []] })
    const user = userEvent.setup({ applyAccept: false })
    open('/app/projects/1/data')
    await user.upload(await screen.findByLabelText('Upload CSV file'), new File(['x'], 'photo.png'))
    expect(await screen.findByRole('alert')).toHaveTextContent('Only .csv files are supported.')
    expect(calls.some((c) => c.key.startsWith('POST'))).toBe(false)
  })

  it('shows the server message for a malformed CSV', async () => {
    mockApi({
      'GET /api/projects/1/datasets': () => [200, []],
      'POST /api/projects/1/datasets': () => [422, { error: { code: 'invalid_csv', message: 'Line 3 has 3 fields but the header has 2.' } }],
    })
    const user = userEvent.setup()
    open('/app/projects/1/data')
    await user.upload(await screen.findByLabelText('Upload CSV file'), new File(['a,b\n'], 'bad.csv', { type: 'text/csv' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Line 3 has 3 fields')
  })
})

describe('analysis', () => {
  it('runs an analysis and displays the calculated statistics', async () => {
    let done = false
    mockApi({
      'GET /api/projects/1/datasets': () => [200, [dataset]],
      'GET /api/datasets/7/analyses': () => [200, done ? [analysis] : []],
      'POST /api/datasets/7/analyses': () => { done = true; return [201, analysis] },
    })
    const user = userEvent.setup()
    open('/app/projects/1/analysis')
    await user.click(await screen.findByRole('button', { name: 'Run analysis' }))
    const results = await screen.findByTestId('analysis-results')
    expect(within(results).getByRole('row', { name: /temp 3 0 61.5 62 9.5 52 57 66 70.5/ })).toBeInTheDocument()
    expect(within(results).getByText('Small dataset (3 rows).')).toBeInTheDocument()
    expect(within(results).getByText('Calculated')).toBeInTheDocument()
  })

  it('disables the run button when no column is selected', async () => {
    mockApi({ 'GET /api/projects/1/datasets': () => [200, [dataset]], 'GET /api/datasets/7/analyses': () => [200, []] })
    const user = userEvent.setup()
    open('/app/projects/1/analysis')
    await user.click(await screen.findByRole('checkbox', { name: 't' }))
    await user.click(screen.getByRole('checkbox', { name: 'temp' }))
    expect(screen.getByRole('button', { name: 'Run analysis' })).toBeDisabled()
  })

  it('asks for data first on analysis-dependent tabs', async () => {
    mockApi({ 'GET /api/projects/1/datasets': () => [200, []] })
    open('/app/projects/1/charts')
    expect(await screen.findByRole('link', { name: 'Upload a CSV file' })).toBeInTheDocument()
  })

  it('labels an offline summary as not AI-written', async () => {
    const interpretation: Analysis['interpretation'] = {
      provenance: { source: 'local_fallback', provider: null, model: null, notice: 'NOT written by a language model.', failure: null, warnings: [], generated_at: '2026-11-26T10:00:00Z' },
      content: {
        summary: 'Summary text.', observations: ['o'], possible_interpretation: 'p', variable_relationships: ['r'],
        hypothesis_assessment: { verdict: 'inconclusive', reasoning: 'why' }, alternative_explanations: ['a'],
        potential_experimental_errors: ['e'], limitations: ['l'], follow_up_experiments: ['f'], uncertainty: 'High.',
      },
    }
    mockApi({ 'GET /api/projects/1/datasets': () => [200, [dataset]], 'GET /api/datasets/7/analyses': () => [200, [{ ...analysis, interpretation }]] })
    open('/app/projects/1/interpretation')
    const view = await screen.findByTestId('interpretation')
    expect(within(view).getByText('NOT written by a language model.')).toBeInTheDocument()
    expect(within(view).getByRole('heading', { name: 'Hypothesis assessment: Inconclusive' })).toBeInTheDocument()
    expect(within(view).queryByText('AI interpretation')).not.toBeInTheDocument()
  })
})

describe('charts', () => {
  it('draws one mark per uploaded point', () => {
    const { container } = render(<DataChart data={chart} width={500} />)
    expect(screen.getByRole('group', { name: 'line chart of temp against t, 3 points' })).toBeInTheDocument()
    expect(container.querySelectorAll('.recharts-line-dot')).toHaveLength(3)
  })

  it('requests chart data for the selected dataset and renders it', async () => {
    mockApi({
      'GET /api/projects/1/datasets': () => [200, [dataset]],
      'GET /api/datasets/7/analyses': () => [200, []],
      'GET /api/datasets/7/chart': () => [200, chart],
    })
    open('/app/projects/1/charts')
    expect(await screen.findByRole('group', { name: /line chart of temp against t/ })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'PNG' })).toBeInTheDocument()
  })
})

describe('error handling', () => {
  it('explains when the backend cannot be reached and offers retry', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => { throw new TypeError('offline') }))
    open('/app')
    expect((await screen.findAllByRole('alert'))[0]).toHaveTextContent('Cannot reach the LabMate server')
    expect(screen.getAllByRole('button', { name: 'Try again' }).length).toBeGreaterThan(0)
  })

  it('shows a missing project message', async () => {
    mockApi({ 'GET /api/projects/99': () => [404, { error: { code: 'not_found', message: 'Project not found.' } }] })
    open('/app/projects/99')
    expect(await screen.findByRole('alert')).toHaveTextContent('Project not found.')
  })
})

describe('helpers', () => {
  it('formats numbers and protects CSV exports from formula injection', () => {
    expect(formatNumber(null)).toBe('—')
    expect(formatNumber(-0.035123456)).toBe('-0.03512')
    expect(formatNumber(1200)).toBe('1200')
    expect(csvCell('=HYPERLINK("x")')).toBe('"\'=HYPERLINK(""x"")"')
    expect(csvCell(-4.5)).toBe('-4.5')
  })

  it('computes the hero fit with ordinary least squares', () => {
    const fit = leastSquares([0, 1, 2], [1, 3, 5])
    expect(fit).toEqual({ slope: 2, intercept: 1, r2: 1 })
  })
})

describe('audit regressions', () => {
  const content = {
    summary: 'Old summary.', observations: ['o'], possible_interpretation: 'p', variable_relationships: ['r'],
    hypothesis_assessment: { verdict: 'supports' as const, reasoning: 'why' }, alternative_explanations: ['a'],
    potential_experimental_errors: ['e'], limitations: ['l'], follow_up_experiments: ['f'], uncertainty: 'High.',
  }
  const provenance = { source: 'live_llm' as const, provider: 'x', model: 'm', notice: 'n', failure: null, warnings: [], generated_at: '2026-11-27T00:00:00Z' }

  it.each([true, false])('marks an outdated interpretation (stale=%s)', async (stale) => {
    mockApi({
      'GET /api/projects/1/datasets': () => [200, [dataset]],
      'GET /api/datasets/7/analyses': () => [200, [{ ...analysis, interpretation: { content, provenance, stale } }]],
    })
    open('/app/projects/1/interpretation')
    await screen.findByTestId('interpretation')
    expect(Boolean(screen.queryByText('This interpretation is out of date.'))).toBe(stale)
  })

  it('never loads images or makes links from report or AI text', () => {
    const { container } = render(
      <SafeMarkdown>{'![chart](https://evil.example/?d=secret) and [safe](https://evil.example/x) <img src=y>'}</SafeMarkdown>,
    )
    expect(container.querySelector('img, a')).toBeNull()
    expect(container).toHaveTextContent('image not loaded: chart')
    expect(container).toHaveTextContent('safe <https://evil.example/x>')
  })

  it('shows observed values exactly in the preview', async () => {
    mockApi({
      'GET /api/projects/1/datasets': () => [200, [dataset]],
      'GET /api/datasets/7/preview': () => [200, { columns: ['t', 'temp'], rows: [{ t: 1795000000123, temp: 101.32512345678 }], offset: 0, total: 1 }],
    })
    open('/app/projects/1/data')
    expect(await screen.findByRole('cell', { name: '1795000000123' })).toBeInTheDocument()
    expect(screen.getByRole('cell', { name: '101.32512345678' })).toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Data preview table' })).toHaveAttribute('tabindex', '0')
  })

  it('keeps large calculated values distinguishable', () => {
    expect(formatNumber(1795000000000)).toBe('1795000000000')
    expect(formatNumber(1795000000400.25)).toBe('1795000000400.25')
    expect(formatNumber(12345678.9)).toBe('12345678.9')
    expect(formatNumber(2e18)).toBe('2.000e+18')
  })

  it('asks before leaving with unsaved column notes', async () => {
    mockApi({
      'GET /api/projects/1/datasets': () => [200, [dataset]],
      'GET /api/datasets/7/preview': () => [200, { columns: ['t'], rows: [], offset: 0, total: 0 }],
      'GET /api/datasets/7/analyses': () => [200, []],
    })
    const confirm = vi.fn(() => false)
    vi.stubGlobal('confirm', confirm)
    const user = userEvent.setup()
    open('/app/projects/1/data')
    const note = await screen.findByLabelText('Description of t')
    await user.type(note, 'seconds')
    const tabs = screen.getByRole('navigation', { name: 'Project sections' })
    await user.click(within(tabs).getByRole('link', { name: 'Analysis' }))
    expect(confirm).toHaveBeenCalledOnce()
    expect(screen.getByLabelText('Description of t')).toHaveValue('seconds')
    confirm.mockReturnValue(true)
    await user.click(within(tabs).getByRole('link', { name: 'Analysis' }))
    expect(await screen.findByRole('button', { name: 'Run analysis' })).toBeInTheDocument()
  })
})
