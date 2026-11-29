/** S1 to S5 in the interface. The server decides the wording; the interface must show it and add no claim.
 *  Synthetic records and a mocked API only. */
import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { chartExportTitle } from '../pages/tabs/ChartsTab'
import type { Analysis, Project } from '../lib/types'
import { renderApp } from './helpers'

beforeEach(() => {
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockReturnValue(
    { width: 600, height: 300, top: 0, left: 0, right: 600, bottom: 300, x: 0, y: 0, toJSON: () => ({}) } as DOMRect,
  )
})
afterEach(() => vi.restoreAllMocks())

const project: Project = {
  id: 1, title: 'Study', research_question: 'q', field: '', description: '', hypothesis: 'h', status: 'analyzing',
  is_sample: false, created_at: '2026-11-28T10:00:00', updated_at: '2026-11-28T10:00:00', dataset_count: 1,
  analysis_count: 1, experiment_count: 0, report_count: 0, interpretation_count: 0,
}
const column = (name: string) => ({ name, type: 'numeric', missing: 0, unique: 9, description: '', identifier: false, share_with_ai: false })
const dataset = {
  id: 7, project_id: 1, filename: 'd.csv', is_sample: false, created_at: '2026-11-28T10:00:00',
  meta: { row_count: 9, column_count: 2, size_bytes: 9, duplicate_rows: 0, warnings: [], columns: [column('x'), column('y')] },
}
const WITHHELD = 'No overall direction is described for y against x. REASON-MARKER The calculated slope is a number for these rows only.'
const DESCRIBED = 'Sample description only: in these 9 rows, the straight line fitted to y against x slopes upward. It is not evidence of a real trend.'
const PLACEHOLDER = "Possible placeholder: 'y' contains -999 in 2 row(s) (row(s) 3, 4). What does it mean? LabMate has not changed it."

const analysis = (described: boolean, issues: string[] = []) => ({
  id: 3, dataset_id: 7, created_at: '2026-11-28T10:00:00', interpretation: null, statistics: {},
  results: {
    row_count: 9, numeric_columns: ['x', 'y'], correlation: null, outliers: {}, methods: {}, identifier_overrides: [],
    quality: { missing_by_column: {}, duplicate_rows: 0, duplicate_row_numbers: [], issues },
    trend: {
      x: 'x', y: 'y', n: 9, distinct_pairs: 9, available: true, slope: 2, intercept: 1, slope_stderr: 0.1,
      r_squared: 0.9, residual_std: 0.1, x_min: 0, x_max: 8, weak_fit: false, notes: ['NOTE-MARKER'], auto_axes: false,
      reading: { described, sample_direction: described ? 'upward' : null, statement: described ? DESCRIBED : WITHHELD, reasons: [] },
    },
    models: null,
  },
} as unknown as Analysis)

function mockApi(value: Analysis) {
  const chart = { type: 'line', x: 'x', y: 'y', x_label: 'x', y_label: 'y', points: [{ x: 0, y: 1 }, { x: 1, y: 3 }], notes: ['CHART-WARNING'] }
  vi.stubGlobal('fetch', vi.fn(async (url: string) => {
    const path = url.split('?')[0]
    const routes: Record<string, unknown> = {
      '/api/ai/status': { live: false, live_result_text: false }, '/api/projects': [project], '/api/projects/1': project,
      '/api/projects/1/datasets': [dataset], '/api/datasets/7/analyses': [value], '/api/datasets/7/chart': chart,
    }
    return new Response(JSON.stringify(routes[path] ?? []), { status: 200 })
  }))
}

describe('the Analysis page', () => {
  it.each([true, false])('shows the server’s reading and no direction label of its own (described: %s)', async (described) => {
    mockApi(analysis(described))
    renderApp('/app/projects/1/analysis')
    const results = await screen.findByTestId('analysis-results')
    const reading = within(results).getByRole('region', { name: 'What this fit can tell you' })
    expect(reading).toHaveTextContent(described ? DESCRIBED : WITHHELD)
    expect(within(results).queryByText('Direction')).not.toBeInTheDocument()
    expect(results.textContent).not.toMatch(/\b(increasing|decreasing)\b/i)
  })

  it('puts possible placeholder values first, in their own region', async () => {
    mockApi(analysis(false, [PLACEHOLDER, 'Small dataset.']))
    renderApp('/app/projects/1/analysis')
    const results = await screen.findByTestId('analysis-results')
    const box = within(results).getByRole('region', { name: 'Check these values first' })
    expect(box).toHaveTextContent('What does it mean?')
    expect(box).not.toHaveTextContent('Small dataset.')
    const statistics = within(results).getByRole('table')
    expect(box.compareDocumentPosition(statistics) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
  })

  it('shows no such region when nothing was flagged', async () => {
    mockApi(analysis(true, ['Small dataset.']))
    renderApp('/app/projects/1/analysis')
    await screen.findByTestId('analysis-results')
    expect(screen.queryByRole('region', { name: 'Check these values first' })).not.toBeInTheDocument()
  })
})

describe('charts', () => {
  it('show the reading with the fitted line and the chart’s own warnings', async () => {
    mockApi(analysis(false))
    renderApp('/app/projects/1/charts')
    expect(await screen.findByText('CHART-WARNING')).toBeInTheDocument()
    expect(await screen.findByText(WITHHELD)).toBeInTheDocument()
  })

  it('warn beside the correlation matrix when it includes possible placeholder values', async () => {
    const value = analysis(false, [PLACEHOLDER, 'Small dataset.'])
    value.results.correlation = { columns: ['x', 'y'], pairs: [{ a: 'x', b: 'y', n: 9, pearson: -0.9, spearman: -0.8 }] }
    mockApi(value)
    renderApp('/app/projects/1/charts')
    await userEvent.click(await screen.findByRole('button', { name: 'Correlation' }))
    const box = await screen.findByRole('region', { name: 'Check these values first' })
    expect(box).toHaveTextContent('What does it mean?')
    expect(box).not.toHaveTextContent('Small dataset.')
  })

  it('carry a short warning into an exported image title', () => {
    const trend = analysis(false).results.trend!
    expect(chartExportTitle('Chart', false, [], trend, true)).toBe('Chart (no overall direction described)')
    expect(chartExportTitle('Chart', true, [PLACEHOLDER], trend, true))
      .toBe('Chart (simulated sample data) (includes possible placeholder values) (no overall direction described)')
    expect(chartExportTitle('Chart', false, ['A curved (quadratic) fit … may be non-linear …'], null, false))
      .toBe('Chart (curved: one line does not describe it)')
    const described = analysis(true).results.trend!
    expect(chartExportTitle('Chart', false, [], described, true)).toBe('Chart (fitted line describes this sample only)')
    expect(chartExportTitle('Chart', false, [], described, false)).toBe('Chart')
  })
})
