/** C6 Stage 0 in the interface: a worksheet with no procedure, safety wording, no self-approval and honest labels.
 *  Harmless synthetic records and a mocked API only. */
import { screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { EMERGENCY, SAFETY_NOTICES } from '../lib/safety'
import type { Experiment, Project, Report } from '../lib/types'
import { renderApp } from './helpers'

const project: Project = {
  id: 1, title: 'Paper planes', research_question: 'Does width change distance?', field: '', description: '',
  hypothesis: 'h', status: 'planning', is_sample: false, created_at: '2026-11-28T10:00:00',
  updated_at: '2026-11-28T10:00:00', dataset_count: 0, analysis_count: 0, experiment_count: 1, report_count: 1,
  interpretation_count: 0,
}
const limits = { max_upload_mb: 5, max_rows: 5, max_columns: 5 }
const offline = { live: false, live_result_text: false, provider: null, model: null, message: 'Live AI is off.', configuration_problem: null, limits }
const lockedStatus = { ...offline, live: true, provider: 'anthropic', model: 'm', message: 'Configured. Only the connection test can contact the provider.' }

const safety = (extra = {}) => ({
  notices: [...SAFETY_NOTICES], emergency: EMERGENCY, qualified_adult_review: false as const,
  review_status: 'No qualified adult review is recorded. LabMate cannot record or verify one.',
  required_review_questions: ['Should this activity be carried out at all, and by whom?'],
  saved_safety_notes: [], saved_error_sources: [], withheld_sections: [], ...extra,
})

const experiment = (read: string | null, extra = {}): Experiment => ({
  id: 5, project_id: 1, created_at: '2026-11-28T10:00:00', updated_at: '2026-11-28T10:00:00',
  inputs: { topic: 'Paper planes', research_question: 'q', field: '', expected_outcome: '' },
  plan: {
    research_question: 'Does width change distance?', hypothesis: 'It does.', independent_variables: ['width'],
    dependent_variables: ['distance'], data_to_collect: ['metres'], known_limitations: ['indoor only'],
    safety_concerns: ['ask about space'], review_questions: ['Is this suitable?'],
  },
  provenance: { source: 'local_fallback', provider: null, model: null, notice: 'LabMate does not generate practical procedures.',
    failure: null, warnings: [], generated_at: '2026-11-28T10:00:00Z', read_by_author_at: read },
  safety: safety(extra),
})

const report: Report = {
  id: 3, project_id: 1, created_at: '2026-11-28T10:00:00', updated_at: '2026-11-28T10:00:00',
  content: {
    title: 'Paper planes', figure: null, uses_sample_data: false, dataset_filename: null, generated_at: '2026-11-28T10:00:00Z',
    sections: [{ key: 'abstract', title: 'Abstract', content: 'a', sources: [], needs_input: false, edited: false }],
    safety: {
      notices: [...SAFETY_NOTICES], emergency: EMERGENCY, qualified_adult_review: false,
      review_status: 'No qualified adult review is recorded. LabMate cannot record or verify one.',
      required_review_questions: ['Should this activity be carried out at all, and by whom?'],
      concerns_caveat: 'An entry such as “none” does not mean there is no hazard.',
      warning: 'This report was first saved by an earlier version of LabMate.',
      worksheets: [{ topic: 'Paper planes', safety_concerns: ['CONCERN-MARKER'], known_limitations: ['LIMIT-MARKER'],
        saved_safety_notes: ['SAVED-NOTE-MARKER'], saved_error_sources: ['SAVED-ERROR-MARKER'],
        withheld_sections: ['Experimental methodology'], read_by_author: true }],
    },
  },
}

function mockApi(routes: Record<string, () => unknown>, status: unknown = offline) {
  const calls: { key: string; body: unknown }[] = []
  const all: Record<string, () => unknown> = {
    'GET /api/ai/status': () => status, 'GET /api/projects': () => [project], 'GET /api/projects/1': () => project,
    'GET /api/projects/1/experiments': () => [], 'GET /api/projects/1/reports': () => [report],
    'GET /api/projects/1/assistant/context': () => ({ context: {}, suggested_questions: [], max_characters: 1 }),
    ...routes,
  }
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    const key = `${init?.method ?? 'GET'} ${url.split('?')[0]}`
    calls.push({ key, body: init?.body ? JSON.parse(String(init.body)) : null })
    return new Response(JSON.stringify(all[key] ? all[key]() : []), { status: 200 })
  }))
  return calls
}

const noticeText = () => screen.getByRole('region', { name: 'Safety information' })

describe('the planning worksheet', () => {
  it('asks only for a brief, says procedures are not generated and shows the safety wording', async () => {
    mockApi({})
    renderApp('/app/projects/1/experiment')
    expect(await screen.findByRole('heading', { name: 'Planning worksheet' })).toBeInTheDocument()
    expect(screen.getByText(/does not generate practical procedures/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Create planning worksheet' })).toBeInTheDocument()
    expect(screen.queryByLabelText(/equipment|constraints/i)).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /generate experiment/i })).not.toBeInTheDocument()
    for (const line of [...SAFETY_NOTICES, EMERGENCY]) expect(noticeText()).toHaveTextContent(line)
  })

  it.each([offline, lockedStatus])('never offers a live procedure, whatever is configured', async (status) => {
    mockApi({}, status)
    renderApp('/app/projects/1/experiment')
    await screen.findByRole('heading', { name: 'Planning worksheet' })
    expect(screen.getByText(/no AI model is used for this worksheet/i)).toBeInTheDocument()
    expect(document.body.textContent).not.toMatch(/AI-generated, not yet reviewed|live AI will|Generate experiment/i)
  })

  it('has no procedure sections and shows what was kept from an earlier plan', async () => {
    mockApi({ 'GET /api/projects/1/experiments': () => [experiment(null, {
      saved_safety_notes: ['SAVED-NOTE-MARKER'], saved_error_sources: ['SAVED-ERROR-MARKER'],
      withheld_sections: ['Experimental methodology', 'Materials and equipment'] })] })
    renderApp('/app/projects/1/experiment')
    expect(await screen.findByRole('heading', { name: /Questions for review/ })).toBeInTheDocument()
    for (const gone of ['Experimental methodology', 'Materials and equipment', 'Data collection plan', 'Controlled variables']) {
      expect(screen.queryByRole('heading', { name: gone })).not.toBeInTheDocument()
    }
    expect(screen.getByText('SAVED-NOTE-MARKER')).toBeInTheDocument()
    expect(screen.getByText('SAVED-ERROR-MARKER')).toBeInTheDocument()
    expect(screen.getByText(/Withheld from an earlier plan: Experimental methodology, Materials and equipment/)).toBeInTheDocument()
    expect(screen.getByText('Should this activity be carried out at all, and by whom?')).toBeInTheDocument()
  })

  it('offers a read mark that is plainly not a review', async () => {
    let read: string | null = null
    const calls = mockApi({
      'GET /api/projects/1/experiments': () => [experiment(read)],
      'POST /api/experiments/5/mark-read': () => { read = '2026-11-28T11:00:00Z'; return experiment(read) },
    })
    renderApp('/app/projects/1/experiment')
    const state = await screen.findByTestId('review-state')
    expect(state).toHaveTextContent('No qualified adult review is recorded')
    await userEvent.click(screen.getByRole('button', { name: 'Mark that I have read it' }))
    expect(await within(await screen.findByTestId('review-state')).findByText(/You marked it as read/)).toBeInTheDocument()
    expect(screen.getByTestId('review-state')).toHaveTextContent('not a review or an approval')
    expect(screen.getByTestId('review-state')).toHaveTextContent('No qualified adult review is recorded')
    expect(document.body.textContent).not.toMatch(/Reviewed by you|Mark as reviewed|Approved/)
    expect(screen.queryByRole('checkbox', { name: /review|approv/i })).not.toBeInTheDocument()
    expect(calls.some((c) => c.key === 'POST /api/experiments/5/mark-read')).toBe(true)
  })
})

describe('reports', () => {
  it('shows all the safety information on screen and in print', async () => {
    mockApi({})
    renderApp('/app/projects/1/report')
    const block = await screen.findByRole('region', { name: 'Safety information' })
    for (const text of [...SAFETY_NOTICES, EMERGENCY, 'No qualified adult review is recorded',
      'first saved by an earlier version', 'does not mean there is no hazard']) {
      expect(block).toHaveTextContent(text)
    }
    const notes = screen.getByRole('region', { name: 'Unchecked author notes' })
    for (const text of ['CONCERN-MARKER', 'LIMIT-MARKER', 'SAVED-NOTE-MARKER', 'SAVED-ERROR-MARKER',
      'Withheld from an earlier plan']) {
      expect(notes).toHaveTextContent(text)
      expect(block).not.toHaveTextContent(text)
    }
    for (const part of [block, notes]) {
      expect(part.closest('[data-testid="report"]')).not.toBeNull() // part of the printed page
      expect(part.closest('.no-print')).toBeNull()
    }
  })

  it('keeps the safety information while the report is being edited', async () => {
    mockApi({})
    renderApp('/app/projects/1/report')
    await userEvent.click(await screen.findByRole('button', { name: 'Edit report' }))
    expect(screen.getByRole('region', { name: 'Safety information' })).toHaveTextContent(SAFETY_NOTICES[0])
    expect(screen.getByRole('region', { name: 'Unchecked author notes' })).toHaveTextContent('CONCERN-MARKER')
  })
})

describe('honest AI labels', () => {
  it('says live features are off when a provider is configured', async () => {
    mockApi({}, lockedStatus)
    renderApp('/app/projects/1')
    const card = (await screen.findAllByTestId('ai-status'))[0]
    expect(await within(card).findByText('Live AI features are off')).toBeInTheDocument()
    expect(card).toHaveTextContent('Only the connection test can contact the provider')
    expect(document.body.textContent).not.toContain('Live AI configured')
  })

  it('says live AI is off when nothing is configured', async () => {
    mockApi({}, offline)
    renderApp('/app/projects/1')
    expect(await within((await screen.findAllByTestId('ai-status'))[0]).findByText('Live AI is off')).toBeInTheDocument()
  })

  it('describes the settings page correctly when configured', async () => {
    mockApi({}, lockedStatus)
    renderApp('/app/settings')
    expect(await screen.findByText('Provider configured, AI features off')).toBeInTheDocument()
    expect(document.body.textContent).not.toMatch(/experiment designer \(your brief\)|designer sends your brief/i)
    expect(screen.getByText(/Only the connection test \(a fixed prompt\) can contact a provider/)).toBeInTheDocument()
  })

  it('does not advertise procedures or verdicts on the landing page', async () => {
    mockApi({})
    renderApp('/')
    expect(await screen.findByRole('heading', { name: 'Planning worksheet' })).toBeInTheDocument()
    expect(document.body.textContent).not.toMatch(/procedure, safety|materials, procedure|supported, contradicted|AI-powered|suggesting improvements/i)
    expect(screen.getByText(/does not generate practical procedures or judge safety/)).toBeInTheDocument()
  })
})

describe('the copilot', () => {
  it('always shows the emergency line and that it does not judge safety', async () => {
    mockApi({})
    renderApp('/app/projects/1')
    await userEvent.click(await screen.findByRole('button', { name: 'Ask assistant' }))
    const panel = screen.getByRole('complementary', { name: 'Research assistant' })
    expect(panel).toHaveTextContent(EMERGENCY)
    expect(panel).toHaveTextContent(SAFETY_NOTICES[0])
    expect(panel).toHaveTextContent(SAFETY_NOTICES[3])
  })
})
