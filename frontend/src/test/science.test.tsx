/** Audit findings C5, C1 and C3 in the interface. The API is mocked. */
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { DataChart } from '../components/DataChart'
import type { Analysis, ChartData, Column, Dataset, Project } from '../lib/types'
import { renderApp } from './helpers'

const project: Project = {
  id: 1, title: 'Growth study', research_question: 'How does it grow?', field: 'Biology', description: '',
  hypothesis: 'It grows.', status: 'planning', is_sample: false, created_at: '2026-11-27T10:00:00',
  updated_at: '2026-11-27T10:00:00', dataset_count: 1, analysis_count: 0, experiment_count: 0, report_count: 0,
  interpretation_count: 0,
}
const column = (name: string, extra: Partial<Column> = {}) => ({
  name, type: 'numeric', missing: 0, unique: 10, description: '', identifier: false, share_with_ai: false, ...extra,
}) as Column
const dataset = (...columns: Column[]): Dataset => ({
  id: 7, project_id: 1, filename: 'run.csv', is_sample: false, created_at: '2026-11-27T10:00:00',
  meta: { row_count: 10, column_count: columns.length, size_bytes: 90, duplicate_rows: 0, warnings: [], columns },
})
const growth = dataset(column('day'), column('population', { identifier: true }))

type Call = { key: string; body: unknown }

function mockApi(data: Dataset, analyses: unknown[] = []) {
  const calls: Call[] = []
  const routes: Record<string, () => [number, unknown]> = {
    'GET /api/ai/status': () => [200, { live: false, provider: null, model: null, message: '', configuration_problem: null, limits: { max_upload_mb: 5, max_rows: 50000, max_columns: 100 } }],
    'GET /api/projects': () => [200, [project]],
    'GET /api/projects/1': () => [200, project],
    'GET /api/projects/1/datasets': () => [200, [data]],
    'GET /api/datasets/7/analyses': () => [200, analyses],
    'GET /api/datasets/7/preview': () => [200, { columns: ['day'], rows: [{ day: 1 }], offset: 0, total: 1 }],
    'POST /api/datasets/7/analyses': () => [422, { error: { code: 'stop', message: 'stop here' } }],
    'PATCH /api/datasets/7/columns': () => [200, data],
  }
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    const key = `${init?.method ?? 'GET'} ${url.split('?')[0]}`
    calls.push({ key, body: typeof init?.body === 'string' ? JSON.parse(init.body) : undefined })
    const [status, payload] = routes[key]?.() ?? [404, { error: { message: `No mock for ${key}` } }]
    return new Response(JSON.stringify(payload), { status })
  }))
  return calls
}

const sent = (calls: Call[], key: string) => calls.filter((c) => c.key === key).map((c) => c.body)
const ANALYZE = 'POST /api/datasets/7/analyses'

describe('C5: suspected identifier columns on the Analysis page', () => {
  it('shows them unticked with the reason, and leaves them out unless ticked', async () => {
    const calls = mockApi(growth)
    const user = userEvent.setup()
    renderApp('/app/projects/1/analysis')
    const suspected = await screen.findByRole('checkbox', { name: /population.*looks like an identifier/ })
    expect(suspected).not.toBeChecked()
    expect(screen.getByText(/Tick it only if it is a measurement/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Run analysis' }))
    await waitFor(() => expect(sent(calls, ANALYZE)).toEqual([{ columns: ['day'] }]))
  })

  it('includes one the user ticks, stating that this was their choice', async () => {
    const calls = mockApi(growth)
    const user = userEvent.setup()
    renderApp('/app/projects/1/analysis')
    await user.click(await screen.findByRole('checkbox', { name: /population/ }))
    await user.click(screen.getByRole('button', { name: 'Run analysis' }))
    await waitFor(() => expect(sent(calls, ANALYZE)).toEqual(
      [{ columns: ['day', 'population'], include_identifiers: ['population'] }]))
  })

  it('still offers the choice when every numeric column looks like an identifier', async () => {
    mockApi(dataset(column('population', { identifier: true })))
    renderApp('/app/projects/1/analysis')
    expect(await screen.findByRole('checkbox', { name: /population/ })).not.toBeChecked()
    expect(screen.getByRole('button', { name: 'Run analysis' })).toBeDisabled()
  })
})

describe('C1: units', () => {
  it('lets the user confirm a unit once, next to the column description', async () => {
    const calls = mockApi(dataset(column('speed_m_s')))
    const user = userEvent.setup()
    renderApp('/app/projects/1/data')
    await user.type(await screen.findByRole('textbox', { name: 'Unit of speed_m_s' }), 'm/s')
    await user.click(screen.getByRole('button', { name: 'Save descriptions and units' }))
    await waitFor(() => expect(sent(calls, 'PATCH /api/datasets/7/columns')).toEqual(
      [{ descriptions: { speed_m_s: '' }, units: { speed_m_s: 'm/s' } }]))
  })

  const chart: ChartData = {
    type: 'scatter', x: 'time_s', y: 'speed_m_s', x_label: 'time_s', y_label: 'speed_m_s', x_title: 'Time (s)',
    y_title: 'Speed (m/s)', notes: [], points: [{ x: 0, y: 20 }, { x: 1, y: 18 }],
  }

  it('draws axis titles supplied by the server', () => {
    render(<DataChart data={chart} width={600} />)
    expect(screen.getByText('Speed (m/s)')).toBeInTheDocument()
    expect(screen.getByText('Time (s)')).toBeInTheDocument()
  })

  it('does not guess a unit when the server gives no title', () => {
    render(<DataChart data={{ ...chart, x_title: undefined, y_title: undefined }} width={600} />)
    expect(screen.getByText('speed_m_s')).toBeInTheDocument()
    expect(screen.queryByText(/\(s\)/)).not.toBeInTheDocument()
  })
})

describe('C3: the Analysis page shows the equation the server calculated', () => {
  it('prints the centred equation', async () => {
    const equation = 'y = 22.85 + (0.01)·(x − 1795000000)'
    const analysis = {
      id: 3, dataset_id: 7, created_at: '2026-11-27T10:00:00', interpretation: null,
      statistics: {},
      results: {
        row_count: 10, numeric_columns: [], correlation: null, outliers: {}, methods: {}, identifier_overrides: [],
        quality: { missing_by_column: {}, duplicate_rows: 0, duplicate_row_numbers: [], issues: [] },
        trend: {
          x: 'time_s', y: 'temp', n: 10, distinct_pairs: 10, available: true, slope: 0.01, intercept: -17949977.15,
          slope_stderr: 0.001, r_squared: 0.9, residual_std: 0.1, x_min: 1795000000,
          reading: { described: false, sample_direction: null, statement: 'No overall direction is described.', reasons: [] },
          x_max: 1795000270, weak_fit: false, notes: [], auto_axes: true, equation,
        },
        models: null,
      },
    } as unknown as Analysis
    mockApi(dataset(column('time_s'), column('temp')), [analysis])
    renderApp('/app/projects/1/analysis')
    const results = await screen.findByTestId('analysis-results')
    expect(within(results).getByText(equation)).toBeInTheDocument()
  })
})
