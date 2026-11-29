/** Audit finding C2 in the interface: recording an expectation and showing a screened verdict. */
import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { InterpretationView } from '../pages/tabs/InterpretationTab'
import type { Column, Dataset, InterpretationContent, Project, Provenance, Screening } from '../lib/types'
import { renderApp } from './helpers'

const content = (verdict: 'supports' | 'contradicts' | 'inconclusive'): InterpretationContent => ({
  summary: 's', observations: ['o'], possible_interpretation: 'p', variable_relationships: ['v'],
  hypothesis_assessment: { verdict, reasoning: 'Written by the screening rule.' }, alternative_explanations: ['a'],
  potential_experimental_errors: ['e'], limitations: ['l'], follow_up_experiments: ['f'], uncertainty: 'u',
})
const provenance = (source: 'live_llm' | 'local_fallback'): Provenance => ({
  source, provider: null, model: null, notice: 'n', failure: null, warnings: [], generated_at: '2026-11-27T10:00:00Z',
})
const screening = (result: Screening['result'], reasons: string[] = []): Screening => ({
  result, reasons, expectation: { x: 'time_s', y: 'height_cm', direction: 'increase', recorded_after_results: false, recorded_at: 'x' },
})

describe('no verdict is ever shown', () => {
  it.each(['supports', 'contradicts'] as const)(
    'shows Inconclusive even if a record says %s', (claimed) => {
      render(<InterpretationView content={content(claimed)} provenance={provenance('live_llm')} screening={screening(claimed)} />)
      expect(screen.getByRole('heading', { name: 'No verdict: inconclusive' })).toBeInTheDocument()
      expect(document.body.textContent).not.toMatch(/Consistent with your|Against your|support the hypothesis|contradict the hypothesis/i)
    })

  it('shows the policy, the descriptive trend and the cautions, each once', () => {
    render(<InterpretationView content={content('inconclusive')} provenance={provenance('live_llm')}
      screening={{ ...screening('inconclusive', ['LabMate gives no verdict at present.']), description: 'Descriptive only: the line slopes downward.', cautions: ['A caution.'], note: 'Limits.' }} />)
    expect(screen.getAllByText(/gives no verdict at present/)).toHaveLength(1)
    expect(screen.getByText('Descriptive only: the line slopes downward.')).toBeInTheDocument()
    expect(screen.getByRole('list', { name: 'Cautions' })).toHaveTextContent('A caution.')
    expect(screen.getByText(/wording filter, which can miss/)).toBeInTheDocument()
  })

  it('does not repeat an unscreened record’s own reasoning', () => {
    render(<InterpretationView content={content('supports')} provenance={provenance('live_llm')} />)
    expect(screen.getByRole('heading', { name: 'No verdict: inconclusive' })).toBeInTheDocument()
    expect(screen.queryByText('Written by the screening rule.')).not.toBeInTheDocument()
  })

  it('keeps the offline assessment as it was', () => {
    render(<InterpretationView content={content('inconclusive')} provenance={provenance('local_fallback')} />)
    expect(screen.getByRole('heading', { name: 'Hypothesis assessment: Inconclusive' })).toBeInTheDocument()
  })
})

const project: Project = {
  id: 1, title: 'Growth', research_question: 'q', field: '', description: '', hypothesis: 'Height increases.',
  status: 'planning', is_sample: false, created_at: '2026-11-27T10:00:00', updated_at: '2026-11-27T10:00:00',
  dataset_count: 1, analysis_count: 0, experiment_count: 0, report_count: 0, interpretation_count: 0,
}
const column = (name: string, type: Column['type'] = 'numeric') => ({
  name, type, missing: 0, unique: 9, description: '', identifier: false, share_with_ai: false,
}) as Column
const dataset = (meta: Partial<Dataset['meta']> = {}): Dataset => ({
  id: 7, project_id: 1, filename: 'run.csv', is_sample: false, created_at: '2026-11-27T10:00:00',
  meta: { row_count: 9, column_count: 3, size_bytes: 9, duplicate_rows: 0, warnings: [],
    columns: [column('time_s'), column('height_cm'), column('label', 'text')], ...meta },
})

function mockApi(data: Dataset) {
  const calls: { key: string; body: unknown }[] = []
  const routes: Record<string, () => [number, unknown]> = {
    'GET /api/ai/status': () => [200, { live: false, provider: null, model: null, message: '', configuration_problem: null, limits: { max_upload_mb: 5, max_rows: 5, max_columns: 5 } }],
    'GET /api/projects': () => [200, [project]],
    'GET /api/projects/1': () => [200, project],
    'GET /api/projects/1/datasets': () => [200, [data]],
    'GET /api/datasets/7/preview': () => [200, { columns: ['time_s'], rows: [{ time_s: 1 }], offset: 0, total: 1 }],
    'GET /api/datasets/7/analyses': () => [200, []],
    'PUT /api/datasets/7/expectation': () => [200, data],
    'DELETE /api/datasets/7/expectation': () => [200, data],
  }
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    const key = `${init?.method ?? 'GET'} ${url.split('?')[0]}`
    calls.push({ key, body: typeof init?.body === 'string' ? JSON.parse(init.body) : undefined })
    const [status, payload] = routes[key]?.() ?? [404, { error: { message: `No mock for ${key}` } }]
    return new Response(JSON.stringify(payload), { status })
  }))
  return calls
}

describe('recording the expected direction', () => {
  it('says that the prediction is kept but no verdict follows from it', async () => {
    mockApi(dataset())
    renderApp('/app/projects/1/data')
    const region = await screen.findByRole('region', { name: 'Expected direction' })
    expect(region).toHaveTextContent('LabMate gives no verdict')
    expect(region).not.toHaveTextContent(/consistent|against/i)
  })

  it('saves the two measurements and the direction from the Data page', async () => {
    const calls = mockApi(dataset())
    const user = userEvent.setup()
    renderApp('/app/projects/1/data')
    const region = await screen.findByRole('region', { name: 'Expected direction' })
    const save = within(region).getByRole('button', { name: 'Record expectation' })
    expect(save).toBeDisabled()
    expect(within(region).queryByRole('option', { name: 'label' })).not.toBeInTheDocument()
    await user.selectOptions(within(region).getByRole('combobox', { name: 'As this increases (X)' }), 'time_s')
    await user.selectOptions(within(region).getByRole('combobox', { name: 'This measurement (Y)' }), 'height_cm')
    await user.selectOptions(within(region).getByRole('combobox', { name: 'I expect Y to' }), 'increase')
    await user.click(save)
    await waitFor(() => expect(calls.find((c) => c.key === 'PUT /api/datasets/7/expectation')?.body)
      .toEqual({ x: 'time_s', y: 'height_cm', direction: 'increase' }))
  })

  it('shows what is recorded, says when it was recorded late, and can clear it', async () => {
    const calls = mockApi(dataset({ expectation: { x: 'time_s', y: 'height_cm', direction: 'decrease', recorded_after_results: true, recorded_at: 'x' } }))
    const user = userEvent.setup()
    renderApp('/app/projects/1/data')
    const region = await screen.findByRole('region', { name: 'Expected direction' })
    expect(region).toHaveTextContent('height_cm decreases as time_s increases')
    expect(region).toHaveTextContent('recorded after results')
    await user.click(within(region).getByRole('button', { name: 'Clear' }))
    await waitFor(() => expect(calls.some((c) => c.key === 'DELETE /api/datasets/7/expectation')).toBe(true))
  })
})

describe('features that see results while live AI is configured', () => {
  const locked = { live: true, live_result_text: false, provider: 'anthropic', model: 'm', message: 'Configured.', configuration_problem: null, limits: { max_upload_mb: 5, max_rows: 5, max_columns: 5 } }

  it('say that nothing is sent', async () => {
    vi.stubGlobal('fetch', vi.fn(async (url: string) => new Response(JSON.stringify(
      url.startsWith('/api/ai/status') ? locked : url === '/api/projects/1' ? project : url === '/api/projects' ? [project] : []), { status: 200 })))
    renderApp('/app/projects/1')
    expect(await screen.findByText('Live AI text is switched off here: offline fallback, nothing is sent.')).toBeInTheDocument()
    expect(screen.queryByText(/You confirm what is shared/)).not.toBeInTheDocument()
  })
})
