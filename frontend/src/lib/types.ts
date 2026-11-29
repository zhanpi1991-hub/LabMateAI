export type Status = 'planning' | 'collecting' | 'analyzing' | 'reporting' | 'completed'

export interface ProjectInput {
  title: string
  research_question: string
  field: string
  description: string
  hypothesis: string
  status: Status
}

export interface Project extends ProjectInput {
  id: number
  is_sample: boolean
  created_at: string
  updated_at: string
  dataset_count: number
  analysis_count: number
  experiment_count: number
  report_count: number
  interpretation_count: number
}

export interface Column {
  name: string
  type: 'numeric' | 'text' | 'empty'
  missing: number
  unique: number
  identifier?: boolean
  /** A unit the user confirmed, and the guess from the column name (null when in doubt). */
  unit?: string
  inferred_unit?: string | null
  share_with_ai?: boolean
  description: string
}

export interface Dataset {
  id: number
  project_id: number
  filename: string
  is_sample: boolean
  created_at: string
  meta: {
    row_count: number
    column_count: number
    size_bytes: number
    columns: Column[]
    duplicate_rows: number
    warnings: string[]
    expectation?: Expectation | null
  }
}

export interface Preview {
  columns: string[]
  rows: Record<string, string | number | null>[]
  offset: number
  total: number
}

export interface Descriptives {
  count: number
  missing: number
  mean: number | null
  median: number | null
  std: number | null
  min: number | null
  max: number | null
  q1: number | null
  q3: number | null
  iqr: number | null
}

export interface Trend {
  x: string
  y: string
  n: number
  available: boolean
  reason?: string
  slope: number
  intercept: number
  slope_stderr: number
  /** Written by the server so that it reproduces the fit. Absent on older analyses. */
  equation?: string | null
  r_squared: number | null
  residual_std: number | null
  /** What the server allows to be said about this line. It never says a trend is real. */
  reading: { described: boolean; sample_direction: 'upward' | 'downward' | 'unchanged' | null; statement: string; reasons: string[] }
  x_min: number
  x_max: number
  notes: string[]
}

export interface CorrelationPair {
  a: string
  b: string
  n: number
  pearson: number | null
  spearman: number | null
}

export interface OutlierResult {
  evaluated: boolean
  reason?: string
  lower_fence?: number
  upper_fence?: number
  total?: number
  points: { row: number; value: number }[]
}

export interface InterpretationContent {
  summary: string
  observations: string[]
  possible_interpretation: string
  variable_relationships: string[]
  hypothesis_assessment: { verdict: 'supports' | 'contradicts' | 'inconclusive'; reasoning: string }
  alternative_explanations: string[]
  potential_experimental_errors: string[]
  limitations: string[]
  follow_up_experiments: string[]
  uncertainty: string
  model_and_residual_notes?: string[]
}

export interface Expectation {
  x: string
  y: string
  direction: 'increase' | 'decrease'
  /** True when results for the dataset already existed: not an independent prediction. */
  recorded_after_results: boolean
  recorded_at: string
}

/** The fixed rule's result for a live interpretation. */
export interface Screening {
  result: 'supports' | 'contradicts' | 'inconclusive'
  reasons: string[]
  /** A late-recording notice and what the recorded prediction is for. */
  note?: string
  /** What the fitted line looks like. Never a judgement about the prediction. */
  description?: string | null
  cautions?: string[]
  expectation: Expectation | null
}

export interface Provenance {
  source: 'live_llm' | 'local_fallback' | 'unknown'
  provider: string | null
  /** The model the provider reported. Null if it did not say. */
  model: string | null
  requested_model?: string | null
  fallback_used?: boolean
  notice: string
  failure: string | null
  warnings: string[]
  generated_at: string
  edited?: boolean
  /** A saved interpretation whose text the server does not serve. */
  withheld?: boolean
  /** The author's own read mark. It is not a review or an approval. */
  read_by_author_at?: string | null
}

export interface ModelParameter {
  name: string
  label: string
  value: number
  std_error: number | null
  ci95: [number, number] | null
  unit: string
}

export interface ModelFit {
  available: boolean
  reason?: string
  equation: string
  parameters: ModelParameter[]
  notes: string[]
  n: number
  parameter_count: number
  rmse: number
  residual_std_error: number | null
  r_squared: number | null
  aicc: number | null
  half_life?: number
}

export interface ResidualDiagnostic {
  screened: boolean
  reason?: string
  flags: { code: string; message: string }[]
  highlight_rows: number[]
  runs: number | null
  expected_runs: number | null
  lag1_correlation: number | null
}

export interface IntervalRate {
  label: string
  definition: string
  available: boolean
  reason?: string
  n: number
  distinct_x: number
  x_start: number | null
  x_end: number | null
  rate: number | null
  intercept: number | null
  std_error: number | null
  ci95: [number, number] | null
  ci_reason: string | null
}

export interface RateComparison {
  available: boolean
  reason?: string
  split: number
  split_source: string
  unit: string
  statements: string[]
  early?: IntervalRate
  late?: IntervalRate
}

export interface ModelSettings {
  asymptote: 'estimated' | 'zero'
  split: number | null
  x_unit: string | null
  y_unit: string | null
}

export type ModelName = 'linear' | 'exponential'

export interface ModelPoint {
  row: number
  x: number
  actual: number
  linear_predicted: number
  exponential_predicted?: number
}

export interface Models {
  available: boolean
  reason?: string
  x: string
  y: string
  n: number
  units: Record<'x' | 'y', { label: string; source: string }>
  titles?: Record<'x' | 'y', string>
  settings: ModelSettings
  methods: Record<string, string>
  x_min: number
  x_max: number
  linear: ModelFit
  exponential: ModelFit
  comparison: { available: boolean; statements: string[]; delta_aicc: number | null; rmse_ratio: number | null }
  residuals: Partial<Record<ModelName, ResidualDiagnostic>>
  rates: RateComparison
  points: ModelPoint[]
  points_shown: number
}

export interface Analysis {
  id: number
  dataset_id: number
  created_at: string
  statistics: Record<string, Descriptives>
  results: {
    row_count: number
    numeric_columns: string[]
    correlation: { columns: string[]; pairs: CorrelationPair[] } | null
    trend: Trend | null
    models?: Models | null
    outliers: Record<string, OutlierResult>
    quality: {
      missing_by_column: Record<string, number>
      duplicate_rows: number
      duplicate_row_numbers: number[]
      issues: string[]
    }
    methods: Record<string, string>
  }
  interpretation: { content: InterpretationContent; provenance: Provenance; screening?: Screening; stale?: boolean } | null
}

export type ChartType = 'line' | 'scatter' | 'bar' | 'histogram'

export interface ChartData {
  type: ChartType
  x: string
  y: string | null
  x_label: string
  y_label: string
  /** Axis titles with units, from the server. Absent on charts saved by older versions. */
  x_title?: string
  y_title?: string
  points: { x: number | string; y: number; n?: number }[]
  notes: string[]
  is_sample?: boolean
  title?: string
}

/** A planning worksheet. It has no place for a procedure. */
export interface Worksheet {
  research_question: string
  hypothesis: string
  independent_variables: string[]
  dependent_variables: string[]
  data_to_collect: string[]
  known_limitations: string[]
  safety_concerns: string[]
  review_questions: string[]
}

export type PlanKey = keyof Worksheet

interface SafetyCommon {
  notices: string[]
  emergency: string
  /** Always false: LabMate has no way to record or verify one. */
  qualified_adult_review: false
  review_status: string
  required_review_questions: string[]
}

export interface PreservedSafety {
  saved_safety_notes: string[]
  saved_error_sources: string[]
  withheld_sections: string[]
}

export type ExperimentSafety = SafetyCommon & PreservedSafety

export type ReportSafety = SafetyCommon & {
  warning?: string | null
  concerns_caveat: string
  worksheets: (PreservedSafety & { topic: string; safety_concerns: string[]; known_limitations: string[]; read_by_author: boolean })[]
}

export interface ExperimentInputs {
  topic: string
  research_question: string
  field: string
  expected_outcome: string
}

export interface Experiment {
  id: number
  project_id: number
  inputs: ExperimentInputs
  plan: Worksheet
  provenance: Provenance
  safety: ExperimentSafety
  created_at: string
  updated_at: string
}

export interface ReportSection {
  /** Set by the server. 'author' is typed text; 'withheld' means saved text that is not shown. */
  origin?: 'author' | 'assembled' | 'withheld'
  withheld?: boolean
  key: string
  title: string
  content: string
  sources: string[]
  needs_input: boolean
  edited: boolean
}

export interface Report {
  id: number
  project_id: number
  content: {
    title: string
    sections: ReportSection[]
    figure: ChartData | null
    uses_sample_data: boolean
    dataset_filename: string | null
    generated_at: string
    /** Saved by an earlier version: read-only. */
    legacy?: boolean
    safety?: ReportSafety
  }
  created_at: string
  updated_at: string
}

export interface AIStatus {
  /** False while live AI text is switched off for features that see results or the hypothesis. */
  live_result_text?: boolean
  live: boolean
  configuration_problem?: string | null
  provider: string | null
  model: string | null
  message: string
  limits: { max_upload_mb: number; max_rows: number; max_columns: number }
}

export interface ActionResult {
  summary?: string
  points?: string[]
  text?: string
  caveats?: string[]
  follow_up_questions?: string[]
}

export type ActionName = 'explain_chart' | 'explain_models' | 'error_sources' | 'improve_experiment' | 'draft_section'
export type DraftSectionKey = 'abstract' | 'discussion' | 'limitations' | 'conclusion' | 'future_work'

export interface ActionRequest {
  action: ActionName
  analysis_id?: number
  experiment_id?: number
  section?: DraftSectionKey
  chart?: { dataset_id: number; type: ChartType; x: string; y?: string }
}

export interface ActionResponse {
  action: ActionName
  content: ActionResult
  provenance: Provenance
}

export interface AssistantContext {
  context: Record<string, unknown>
  suggested_questions: string[]
  max_characters: number
}

export interface SampleInfo {
  key: string
  title: string
  summary: string
  simulated: boolean
}

export interface Dashboard {
  recent_datasets: {
    id: number; project_id: number; project_title: string; filename: string; is_sample: boolean
    row_count: number; column_count: number; created_at: string
  }[]
  totals: { projects: number; datasets: number; analyses: number; reports: number }
  by_status: Partial<Record<Status, number>>
  activity: { id: number; project_id: number; project_title: string; kind: string; message: string; created_at: string }[]
  recent_analyses: {
    id: number; project_id: number; project_title: string; filename: string; is_sample: boolean
    row_count: number; issue_count: number; created_at: string
  }[]
}

export interface LocalAIStatus {
  provider: 'local_qwen'
  name: string
  /** True only when the running server answered its health check just now. */
  connected: boolean
  address: string | null
  model: string | null
  message: string
}

export interface LocalAITest {
  ok: boolean
  reply: string | null
  model: string | null
  message: string
}

export interface LocalAIAnswer {
  text: string | null
  source: 'live_llm' | 'local_fallback'
  notice: string
  model: string | null
}

export interface LocalAITasks {
  topics: Record<string, string[]>
  max_question_characters: number
  max_passage_characters: number
}
