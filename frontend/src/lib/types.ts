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
  slope_stderr: number | null
  r_squared: number | null
  residual_std: number | null
  direction: string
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

export interface Provenance {
  source: 'live_llm' | 'local_fallback'
  provider: string | null
  model: string | null
  notice: string
  failure: string | null
  warnings: string[]
  generated_at: string
  edited?: boolean
  reviewed_at?: string | null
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
  interpretation: { content: InterpretationContent; provenance: Provenance; stale?: boolean } | null
}

export type ChartType = 'line' | 'scatter' | 'bar' | 'histogram'

export interface ChartData {
  type: ChartType
  x: string
  y: string | null
  x_label: string
  y_label: string
  points: { x: number | string; y: number; n?: number }[]
  notes: string[]
  is_sample?: boolean
  title?: string
}

export type PlanKey =
  | 'research_objective' | 'research_question' | 'hypothesis' | 'independent_variables'
  | 'dependent_variables' | 'controlled_variables' | 'materials_and_equipment' | 'methodology'
  | 'data_collection_plan' | 'potential_error_sources' | 'safety_considerations' | 'limitations'

export type ExperimentPlan = Record<PlanKey, string | string[]>

export interface ExperimentInputs {
  topic: string
  research_question: string
  field: string
  equipment: string
  constraints: string
  expected_outcome: string
}

export interface Experiment {
  id: number
  project_id: number
  inputs: ExperimentInputs
  plan: ExperimentPlan
  provenance: Provenance
  created_at: string
  updated_at: string
}

export interface ReportSection {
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
  }
  created_at: string
  updated_at: string
}

export interface AIStatus {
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
