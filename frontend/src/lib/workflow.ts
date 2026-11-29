import type { Project } from './types'

export type StageKey = 'question' | 'design' | 'data' | 'analysis' | 'interpretation' | 'report'

export interface Stage {
  key: StageKey
  label: string
  slug: string // project tab that works on this stage
  done: boolean
  available: string // what is recorded
  missing: string // what to do
  action: string
}

const count = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`

/** The research workflow, derived only from what is actually stored for the project. */
export function stages(p: Project): Stage[] {
  const question = Boolean(p.research_question.trim())
  const hypothesis = Boolean(p.hypothesis.trim())
  return [
    { key: 'question', label: 'Research question', slug: '', done: question && hypothesis,
      available: 'Question and hypothesis recorded.',
      missing: question ? 'Add a testable hypothesis.' : hypothesis ? 'Add your research question.' : 'Add your research question and hypothesis.',
      action: 'Complete the question' },
    { key: 'design', label: 'Planning', slug: 'experiment', done: p.experiment_count > 0,
      available: count(p.experiment_count, 'planning worksheet') + ' saved.', missing: 'Record variables, data to collect and questions for a qualified adult.', action: 'Start the worksheet' },
    { key: 'data', label: 'Data', slug: 'data', done: p.dataset_count > 0,
      available: count(p.dataset_count, 'dataset') + ' uploaded.', missing: 'Upload a CSV of your measurements.', action: 'Upload data' },
    { key: 'analysis', label: 'Analysis', slug: 'analysis', done: p.analysis_count > 0,
      available: count(p.analysis_count, 'analysis', 'analyses') + ' run.', missing: 'Calculate statistics, trends and models.', action: 'Run the analysis' },
    { key: 'interpretation', label: 'Interpretation', slug: 'interpretation', done: p.interpretation_count > 0,
      available: 'An interpretation is saved.', missing: 'Weigh the results and their limits.', action: 'Interpret the results' },
    { key: 'report', label: 'Report', slug: 'report', done: p.report_count > 0,
      available: count(p.report_count, 'report draft') + ' saved.', missing: 'Assemble an editable draft.', action: 'Write the report' },
  ]
}

/**
 * The most useful next step. A planning worksheet is never allowed to block someone who already has data:
 * it is still listed as missing, but the suggestion moves on.
 */
export function nextStage(project: Project): Stage | null {
  const all = stages(project)
  return all.find((s) => !s.done && !(s.key === 'design' && project.dataset_count > 0)) ?? all.find((s) => !s.done) ?? null
}

const TAB_STAGE: Record<string, StageKey> = {
  experiment: 'design', data: 'data', analysis: 'analysis', models: 'analysis', charts: 'analysis',
  interpretation: 'interpretation', report: 'report',
}

export const stageForTab = (slug: string): StageKey => TAB_STAGE[slug] ?? 'question'
