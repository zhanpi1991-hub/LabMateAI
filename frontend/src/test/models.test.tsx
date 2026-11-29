/** Models tab tests. models.fixture.json is real backend output for the SIMULATED demo dataset. */
import { screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { niceLimit, residualRows } from '../components/ModelCharts'
import type { Models } from '../lib/types'
import { renderApp } from './helpers'
import fixture from './models.fixture.json'

const models = fixture as unknown as Models

// jsdom has no layout engine: report a size so responsive charts draw their shapes
beforeEach(() => {
  vi.spyOn(HTMLElement.prototype, 'getBoundingClientRect').mockReturnValue(
    { width: 600, height: 300, top: 0, left: 0, right: 600, bottom: 300, x: 0, y: 0, toJSON: () => ({}) } as DOMRect,
  )
})
afterEach(() => vi.restoreAllMocks())

const project = {
  id: 1, title: 'Demo', research_question: 'q', field: '', description: '', hypothesis: 'h', status: 'analyzing',
  is_sample: true, created_at: '2026-11-27T10:00:00', updated_at: '2026-11-27T10:00:00',
  dataset_count: 1, analysis_count: 1, experiment_count: 0, report_count: 0, interpretation_count: 0,
}
const dataset = {
  id: 7, project_id: 1, filename: 'temperature_change_simulated.csv', is_sample: true, created_at: '2026-11-27T10:00:00',
  meta: { row_count: 21, column_count: 2, size_bytes: 1, duplicate_rows: 0, warnings: [], columns: [] },
}
const trend = { x: 'time_seconds', y: 'temperature_celsius', available: true, n: 21 }
const analysis = (value: Models | null | undefined, trendValue: object | null = trend) => ({
  id: 3, dataset_id: 7, created_at: '2026-11-27T10:00:00', statistics: {}, interpretation: null,
  results: { row_count: 21, trend: trendValue, ...(value === undefined ? {} : { models: value }) },
})

function open(initial: ReturnType<typeof analysis> | null) {
  let stored = initial
  const sent: unknown[] = []
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    const key = `${init?.method ?? 'GET'} ${url.split('?')[0]}`
    if (key === 'PUT /api/analyses/3/models') {
      const settings = JSON.parse(init!.body as string)
      sent.push(settings)
      stored = analysis({ ...models, settings })
      return new Response(JSON.stringify(stored))
    }
    const body: Record<string, unknown> = {
      'GET /api/projects/1': project,
      'GET /api/projects': [project],
      'GET /api/ai/status': { live: false },
      'GET /api/projects/1/datasets': [dataset],
      'GET /api/datasets/7/analyses': stored ? [stored] : [],
    }
    return new Response(JSON.stringify(body[key] ?? { error: { message: `No mock for ${key}` } }), { status: key in body ? 200 : 404 })
  }))
  const view = renderApp('/app/projects/1/models')
  return { ...view, sent, user: userEvent.setup() }
}

const loaded = () => screen.findByTestId('models')

describe('model comparison', () => {
  it('shows both fits with their parameters and diagnostics, labelled simulated and calculated', async () => {
    open(analysis(models))
    const view = await loaded()
    expect(within(view).getAllByText('Simulated sample data').length).toBeGreaterThan(0)
    expect(within(view).getByText('Calculated')).toBeInTheDocument()
    const linear = within(view).getByRole('region', { name: 'Linear model' })
    const exponential = within(view).getByRole('region', { name: 'Exponential decay model' })
    expect(linear).toHaveTextContent('RMSE2.19')
    expect(exponential).toHaveTextContent('RMSE0.1565')
    expect(exponential).toHaveTextContent('Decay rate k: 0.001075 per s')
    expect(exponential).toHaveTextContent('approx. 95% CI 0.001036 to 0.001114')
    expect(exponential).toHaveTextContent('Half-life (x units)644.8')
    expect(view).toHaveTextContent('A close fit is not proof of a sound experiment or a true model.')
    expect(view).toHaveTextContent('does not show that either model is correct')
    expect(view.textContent).not.toMatch(/best model|superior|better model|proves that/i)
  })

  it('lets the reader hide a fitted curve', async () => {
    const { user, container } = open(analysis(models))
    await loaded()
    const chart = () => screen.getByRole('group', { name: /^Observed temperature_celsius/ })
    await waitFor(() => expect(chart().querySelectorAll('.recharts-line')).toHaveLength(2))
    await user.click(screen.getByRole('checkbox', { name: 'Show linear fit' }))
    await waitFor(() => expect(chart().querySelectorAll('.recharts-line')).toHaveLength(1))
    expect(chart()).toHaveAccessibleName('Observed temperature_celsius with exponential fit')
    expect(container).toBeInTheDocument()
  })

  it('explains why the exponential fit is unavailable and still shows the line', async () => {
    const reason = 'A decay towards zero requires every y to be positive; 2 value(s) are zero or negative.'
    const { exponential: _unused, ...rest } = models.residuals
    open(analysis({ ...models, exponential: { available: false, reason } as Models['exponential'], residuals: rest }))
    const view = await loaded()
    expect(within(view).getByRole('region', { name: 'Exponential decay model' })).toHaveTextContent(reason)
    expect(within(view).getByRole('region', { name: 'Linear model' })).toHaveTextContent('RMSE2.19')
    expect(within(view).queryByRole('region', { name: 'Exponential residuals' })).not.toBeInTheDocument()
    expect(within(view).queryByRole('checkbox', { name: 'Show exponential fit' })).not.toBeInTheDocument()
  })
})

describe('residual analysis', () => {
  it('computes residuals as actual minus predicted', () => {
    const [first] = residualRows(models.points, 'linear')
    expect(first.residual).toBeCloseTo(79.8 - 75.1004329, 5)
  })

  // the tick labels themselves are checked in the browser test: jsdom cannot measure text
  it('rounds the shared residual scale up to a readable value', () => {
    expect([4.9455, 0.0123, 7.2, 100, 0].map(niceLimit)).toEqual([5, 0.02, 8, 100, 1])
  })

  it('explains residuals, flags the line and highlights its flagged points', async () => {
    const { user } = open(analysis(models))
    const view = await loaded()
    expect(view).toHaveTextContent('A residual is the actual value minus the model\'s prediction.')
    const linear = within(view).getByRole('region', { name: 'Linear residuals' })
    const exponential = within(view).getByRole('region', { name: 'Exponential residuals' })
    expect(linear).toHaveTextContent('Possible systematic pattern')
    expect(exponential).toHaveTextContent('No systematic pattern was flagged. This does not show that the model is correct.')
    const flagged = () => linear.querySelectorAll('.residual-flagged').length
    await waitFor(() => expect(flagged()).toBe(models.residuals.linear!.highlight_rows.length))
    expect(exponential.querySelectorAll('.residual-flagged')).toHaveLength(0)
    await user.click(within(view).getByRole('checkbox', { name: 'Highlight flagged points' }))
    await waitFor(() => expect(flagged()).toBe(0))
  })

  it('switches the horizontal axis and the plot type', async () => {
    const { user } = open(analysis(models))
    const view = await loaded()
    expect(within(view).getByRole('group', { name: /^Linear residuals against time_seconds/ })).toBeInTheDocument()
    await user.selectOptions(within(view).getByLabelText('Plot against'), 'predicted')
    expect(within(view).getByRole('group', { name: /^Linear residuals against predicted values/ })).toBeInTheDocument()
    await user.click(within(view).getByRole('button', { name: 'Actual vs predicted' }))
    expect(within(view).getByRole('group', { name: 'Exponential model: actual against predicted values' })).toBeInTheDocument()
    expect(view).toHaveTextContent('Points on the dashed line are predicted exactly.')
  })

  it('lists actual and predicted values page by page', async () => {
    const { user } = open(analysis(models))
    const view = await loaded()
    await user.click(within(view).getByText('Actual and predicted values'))
    const table = within(view).getByRole('region', { name: 'Actual and predicted values table' })
    expect(within(table).getAllByRole('row')).toHaveLength(11)
    expect(within(table).getByRole('cell', { name: '79.8' })).toBeInTheDocument()
    expect(view).toHaveTextContent('Showing 1–10 of 21')
    await user.click(within(view).getByRole('button', { name: 'Next' }))
    expect(view).toHaveTextContent('Showing 11–20 of 21')
  })
})

describe('rate comparison', () => {
  it('shows definitions, counts, units and intervals without claiming significance', async () => {
    open(analysis(models))
    const view = await loaded()
    const early = within(view).getByRole('region', { name: 'Early interval' })
    const late = within(view).getByRole('region', { name: 'Late interval' })
    expect(early).toHaveTextContent('Definition: x ≤ 600. Rows (n): 11. Observed x from 0 to 600')
    expect(late).toHaveTextContent('Definition: x > 600. Rows (n): 10. Observed x from 660 to 1200')
    expect(early).toHaveTextContent('-0.04644 °C per s')
    expect(late).toHaveTextContent('-0.02359 °C per s')
    expect(early).toHaveTextContent('95% CI -0.04973 to -0.04315')
    expect(view).toHaveTextContent('Estimated sample rates: early -0.04644, late -0.02359')
    expect(view).toHaveTextContent('LabMate does not compare the two rates')
    expect(view.textContent).not.toMatch(/larger in size|times (larger|faster)|1\.97/)
    expect(view).toHaveTextContent('No statistical test of the difference was performed')
    expect(view.textContent).not.toMatch(/(?<!called )statistically significant|significantly (faster|slower|different)/i)
  })

  it('explains an interval that is too small', async () => {
    const reason = 'A rate needs at least 3 rows with 3 different x values in the interval; this one has 2 row(s) with 2.'
    open(analysis({
      ...models,
      rates: { ...models.rates, available: false, reason, statements: [], early: { ...models.rates.early!, available: false, reason, n: 2, rate: null, ci95: null } },
    }))
    const view = await loaded()
    expect(within(view).getByRole('region', { name: 'Early interval' })).toHaveTextContent('this one has 2 row(s)')
  })
})

describe('settings and states', () => {
  it('sends changed settings and keeps the button disabled otherwise', async () => {
    const { user, sent } = open(analysis(models))
    await loaded()
    const apply = screen.getByRole('button', { name: 'Update comparison' })
    expect(apply).toBeDisabled()
    const split = screen.getByLabelText('Early / late split (x)')
    await user.type(split, 'abc')
    expect(screen.getByRole('alert')).toHaveTextContent('The split must be a number.')
    expect(apply).toBeDisabled()
    await user.clear(split)
    await user.type(split, '300')
    await user.selectOptions(screen.getByLabelText('Decay approaches'), 'zero')
    await user.type(screen.getByLabelText('Unit of y'), 'degC')
    await user.click(apply)
    await waitFor(() => expect(sent).toEqual([{ asymptote: 'zero', split: 300, x_unit: null, y_unit: 'degC' }]))
  })

  it('offers to compare models for an older saved analysis', async () => {
    const { user, sent } = open(analysis(undefined))
    await user.click(await screen.findByRole('button', { name: 'Compare models' }))
    expect(await loaded()).toBeInTheDocument()
    expect(sent).toEqual([{ asymptote: 'estimated', split: null, x_unit: null, y_unit: null }])
  })

  it('asks for an analysis first', async () => {
    open(null)
    expect(await screen.findByRole('heading', { name: 'Run the analysis first' })).toBeInTheDocument()
  })

  it('explains when there is no two-variable trend', async () => {
    open(analysis(null, null))
    expect(await screen.findByRole('heading', { name: 'No two-variable trend to model' })).toBeInTheDocument()
  })
})
