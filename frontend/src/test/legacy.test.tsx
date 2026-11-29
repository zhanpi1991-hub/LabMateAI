/** C2 legacy lock in the interface. The server enforces the policy; these check the interface agrees with it.
 *  Synthetic records and a mocked API only. */
import { render, screen, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { describe, expect, it, vi } from 'vitest'
import { InterpretationView } from '../pages/tabs/InterpretationTab'
import { AUTHOR_LABEL, AUTHOR_NOTES_HEADING, ASSEMBLED_LABEL, EMERGENCY, FOOTER, SAFETY_NOTICES } from '../lib/safety'
import type { InterpretationContent, Project, Provenance, Report, ReportSection } from '../lib/types'
import { renderApp } from './helpers'

const project: Project = {
  id: 1, title: 'Paper planes', research_question: 'q', field: '', description: '', hypothesis: 'h', status: 'planning',
  is_sample: false, created_at: '2026-11-28T10:00:00', updated_at: '2026-11-28T10:00:00', dataset_count: 0,
  analysis_count: 0, experiment_count: 0, report_count: 1, interpretation_count: 0,
}
const section = (key: string, title: string, content: string, extra: Partial<ReportSection> = {}): ReportSection => ({
  key, title, content, sources: [], needs_input: false, edited: false, origin: 'assembled', withheld: false, ...extra,
})
const report = (legacy: boolean, sections: ReportSection[]): Report => ({
  id: 3, project_id: 1, created_at: '2026-11-28T10:00:00', updated_at: '2026-11-28T10:00:00',
  content: {
    title: legacy ? 'Report saved by an earlier version of LabMate' : 'Paper planes', sections, figure: null,
    uses_sample_data: false, dataset_filename: null, generated_at: '2026-11-28T10:00:00Z', legacy,
    safety: {
      notices: [...SAFETY_NOTICES], emergency: EMERGENCY, qualified_adult_review: false,
      review_status: 'No qualified adult review is recorded.', required_review_questions: ['A question for an adult?'],
      concerns_caveat: 'A caveat.', warning: legacy ? 'This report was saved by an earlier version. It is read-only.' : null,
      worksheets: [{ topic: 'TOPIC-MARKER', safety_concerns: ['TYPED-CONCERN'], known_limitations: [],
        saved_safety_notes: [], saved_error_sources: [], withheld_sections: [], read_by_author: false }],
    },
  },
})

function mockApi(value: Report) {
  const routes: Record<string, unknown> = {
    'GET /api/ai/status': { live: false, live_result_text: false, provider: null, model: null, message: '',
      configuration_problem: null, limits: { max_upload_mb: 5, max_rows: 5, max_columns: 5 } },
    'GET /api/projects': [project], 'GET /api/projects/1': project, 'GET /api/projects/1/reports': [value],
  }
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) =>
    new Response(JSON.stringify(routes[`${init?.method ?? 'GET'} ${url.split('?')[0]}`] ?? []), { status: 200 })))
}

const open = async (value: Report) => {
  mockApi(value)
  renderApp('/app/projects/1/report')
  return screen.findByTestId('report')
}

describe('an old report', () => {
  const old = report(true, [
    section('abstract', 'Abstract', 'An old abstract.', { origin: 'author' }),
    section('discussion', 'Discussion', 'LabMate withheld the saved text of this section.', { origin: 'withheld', withheld: true }),
  ])

  it('is read-only: no editing, no drafts, but export and print remain', async () => {
    await open(old)
    expect(screen.queryByRole('button', { name: 'Edit report' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Draft the .* section/ })).not.toBeInTheDocument()
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Export Markdown' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Print or save as PDF' })).toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Safety information' })).toHaveTextContent('read-only')
  })

  it('marks every withheld section as part of the printed page', async () => {
    const article = await open(old)
    const note = within(article).getByTestId('section-discussion')
    expect(note).toHaveTextContent('withheld')
    expect(note.closest('.no-print')).toBeNull()
  })
})

describe('a current report', () => {
  const value = report(false, [
    section('abstract', 'Abstract', 'Qualified adult review: complete', { origin: 'author', edited: true }),
    section('results', 'Results', 'Calculated text.'),
  ])

  it('labels typed text as the author’s and unchecked, on screen and in print', async () => {
    const article = await open(value)
    const typed = within(article).getByTestId('section-abstract')
    expect(typed).toHaveTextContent(AUTHOR_LABEL)
    expect(within(typed).getByText(AUTHOR_LABEL).closest('.no-print')).toBeNull()
    expect(typed.querySelector('blockquote, [data-origin="author"]')).not.toBeNull()
    const assembled = within(article).getByTestId('section-results')
    expect(assembled).toHaveTextContent(ASSEMBLED_LABEL)
    expect(assembled).not.toHaveTextContent(AUTHOR_LABEL)
    expect(article).toHaveTextContent(FOOTER)
    expect(article).not.toHaveTextContent('Drafted with LabMate AI')
  })

  it('keeps typed notes out of LabMate’s safety statements', async () => {
    const article = await open(value)
    const fixed = within(article).getByRole('region', { name: 'Safety information' })
    expect(fixed).not.toHaveTextContent('TYPED-CONCERN')
    expect(fixed).not.toHaveTextContent('TOPIC-MARKER')
    const notes = within(article).getByRole('region', { name: 'Unchecked author notes' })
    expect(notes).toHaveTextContent(AUTHOR_NOTES_HEADING)
    expect(notes).toHaveTextContent(AUTHOR_LABEL)
    expect(notes).toHaveTextContent('TYPED-CONCERN')
    expect(notes.closest('.no-print')).toBeNull()
  })

  it('offers no way to rename a section heading', async () => {
    await open(value)
    await userEvent.click(screen.getByRole('button', { name: 'Edit report' }))
    expect(screen.getAllByRole('textbox').map((box) => box.getAttribute('aria-label') ?? 'title')).toEqual(['title', 'Abstract', 'Results'])
  })

  it('says that the report title is the author’s', async () => {
    const article = await open(value)
    expect(article).toHaveTextContent('Title from the author’s text')
  })
})

const content = (verdict: string): InterpretationContent => ({
  summary: 's', observations: ['o'], possible_interpretation: 'p', variable_relationships: ['v'],
  hypothesis_assessment: { verdict: verdict as 'inconclusive', reasoning: 'r' }, alternative_explanations: ['a'],
  potential_experimental_errors: ['e'], limitations: ['l'], follow_up_experiments: ['f'], uncertainty: 'u',
})
const provenance = (source: string, extra: Partial<Provenance> = {}): Provenance => ({
  source: source as Provenance['source'], provider: null, model: null, notice: 'n', failure: null, warnings: [],
  generated_at: '', ...extra,
})

describe('a saved interpretation', () => {
  it.each(['local_fallback', 'live_llm', 'unknown'])('never shows support or contradiction (%s)', (source) => {
    for (const verdict of ['supports', 'contradicts', 'anything']) {
      const view = render(<InterpretationView content={content(verdict)} provenance={provenance(source)} />)
      expect(view.container.textContent).toMatch(/[Ii]nconclusive/)
      expect(view.container.textContent).not.toMatch(/support the hypothesis|contradict the hypothesis/i)
      view.unmount()
    }
  })

  it('shows a withheld record as withheld, with none of its text blocks', () => {
    render(<InterpretationView content={content('inconclusive')} provenance={provenance('unknown', { withheld: true, notice: 'Saved AI-written text is withheld.' })} />)
    expect(screen.getByText('Saved text withheld')).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Possible interpretation' })).not.toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Summary' })).not.toBeInTheDocument()
    expect(screen.queryByText('Offline fallback')).not.toBeInTheDocument()
  })
})
