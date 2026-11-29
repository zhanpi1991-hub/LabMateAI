import type {
  ActionRequest, ActionResponse, AIStatus, AssistantContext, SampleInfo, Analysis, ChartData, ChartType, Dashboard, Dataset, Experiment, ExperimentInputs,
  Worksheet, ModelSettings, Preview, Project, ProjectInput, Provenance, Report, ReportSection,
  LocalAIAnswer, LocalAIStatus, LocalAITasks, LocalAITest,
} from './types'

const BASE = (import.meta.env.VITE_API_URL ?? '').replace(/\/$/, '') + '/api'

export class ApiError extends Error {
  status: number
  code: string
  details: unknown

  constructor(message: string, status: number, code: string, details?: unknown) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.details = details
  }
}

/** The exact text a live AI request would send, returned by the server before it sends anything. */
export interface SharingPreview {
  token: string
  destination: string
  requested_model: string
  instructions: string
  messages: { role: string; content: string }[]
}

type Confirmer = (preview: SharingPreview) => Promise<boolean>
let confirmSharing: Confirmer | null = null
export const setSharingConfirmer = (confirmer: Confirmer | null) => { confirmSharing = confirmer }

async function request<T>(path: string, options: RequestInit = {}): Promise<T> {
  let response: Response
  try {
    response = await fetch(BASE + path, options)
  } catch {
    throw new ApiError('Cannot reach the LabMate server. Check that the backend is running on port 8000.', 0, 'network')
  }
  if (response.status === 204) return undefined as T
  const body = await response.json().catch(() => null)
  if (!response.ok || body === null) {
    throw new ApiError(
      body?.error?.message ??
        (response.status >= 500
          ? 'The LabMate server is not responding. Check that the backend is running.'
          : `Request failed (HTTP ${response.status}).`),
      response.status,
      body?.error?.code ?? 'unknown',
      body?.error?.details,
    )
  }
  return body as T
}

async function send<T>(method: string, path: string, body?: unknown): Promise<T> {
  const attempt = (consent?: string) => request<T>(path, {
    method,
    headers: body === undefined ? undefined
      : { 'Content-Type': 'application/json', ...(consent ? { 'X-AI-Consent': consent } : {}) },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  try {
    return await attempt()
  } catch (error) {
    if (!(error instanceof ApiError) || error.code !== 'sharing_confirmation_required') throw error
    const preview = error.details as SharingPreview
    // without a visible preview there is no approval
    if (!(confirmSharing && await confirmSharing(preview))) {
      throw new ApiError('Nothing was sent to the AI provider.', 0, 'sharing_declined')
    }
    return attempt(preview.token) // if the content changed meanwhile, the server refuses again
  }
}

export const api = {
  aiStatus: () => request<AIStatus>('/ai/status'),
  dashboard: () => request<Dashboard>('/dashboard'),

  projects: () => request<Project[]>('/projects'),
  project: (id: number) => request<Project>(`/projects/${id}`),
  createProject: (body: ProjectInput) => send<Project>('POST', '/projects', body),
  updateProject: (id: number, body: Partial<ProjectInput>) => send<Project>('PATCH', `/projects/${id}`, body),
  deleteProject: (id: number) => send<void>('DELETE', `/projects/${id}`),
  createDemo: (sample = 'cooling') => send<Project>('POST', `/demo?sample=${encodeURIComponent(sample)}`),
  samples: () => request<SampleInfo[]>('/demo/samples'),
  testAI: () => send<{ ok: boolean; message: string }>('POST', '/ai/test'),
  // the browser never contacts the model server: LabMate's backend does
  localStatus: () => request<LocalAIStatus>('/ai/local/status'),
  localTasks: () => request<LocalAITasks>('/ai/local/tasks'),
  localTest: () => send<LocalAITest>('POST', '/ai/local/test'),
  localExplain: (body: { task: string; topic?: string; research_question?: string }) =>
    send<LocalAIAnswer>('POST', '/ai/local/explain', body),
  localWording: (passage: string) => send<LocalAIAnswer>('POST', '/ai/local/wording', { passage }),
  setExpectation: (datasetId: number, body: { x: string; y: string; direction: 'increase' | 'decrease' }) =>
    send<Dataset>('PUT', `/datasets/${datasetId}/expectation`, body),
  clearExpectation: (datasetId: number) => send<Dataset>('DELETE', `/datasets/${datasetId}/expectation`),
  setAISharing: (datasetId: number, columns: string[]) =>
    send<Dataset>('PUT', `/datasets/${datasetId}/ai-sharing`, { columns }),
  runAction: (projectId: number, body: ActionRequest) =>
    send<ActionResponse>('POST', `/projects/${projectId}/ai/actions`, body),
  assistantContext: (projectId: number) => request<AssistantContext>(`/projects/${projectId}/assistant/context`),

  datasets: (projectId: number) => request<Dataset[]>(`/projects/${projectId}/datasets`),
  upload: (projectId: number, file: File) => {
    const form = new FormData()
    form.append('file', file)
    return request<Dataset>(`/projects/${projectId}/datasets`, { method: 'POST', body: form })
  },
  deleteDataset: (id: number) => send<void>('DELETE', `/datasets/${id}`),
  preview: (id: number, offset: number, limit: number) =>
    request<Preview>(`/datasets/${id}/preview?offset=${offset}&limit=${limit}`),
  describeColumns: (id: number, descriptions: Record<string, string>, units: Record<string, string>) =>
    send<Dataset>('PATCH', `/datasets/${id}/columns`, { descriptions, units }),
  chart: (id: number, params: { type: ChartType; x: string; y?: string; bins?: number }) => {
    const query = new URLSearchParams({ type: params.type, x: params.x })
    if (params.y) query.set('y', params.y)
    if (params.bins) query.set('bins', String(params.bins))
    return request<ChartData>(`/datasets/${id}/chart?${query}`)
  },

  analyses: (datasetId: number) => request<Analysis[]>(`/datasets/${datasetId}/analyses`),
  analyze: (datasetId: number, body: { columns?: string[]; x?: string; y?: string; include_identifiers?: string[] }) =>
    send<Analysis>('POST', `/datasets/${datasetId}/analyses`, body),
  updateModels: (analysisId: number, settings: ModelSettings) =>
    send<Analysis>('PUT', `/analyses/${analysisId}/models`, settings),
  interpret: (analysisId: number, chartContext: string) =>
    send<Analysis>('POST', `/analyses/${analysisId}/interpret`, { chart_context: chartContext }),

  experiments: (projectId: number) => request<Experiment[]>(`/projects/${projectId}/experiments`),
  generateExperiment: (projectId: number, body: ExperimentInputs) =>
    send<Experiment>('POST', `/projects/${projectId}/experiments`, body),
  saveExperiment: (id: number, plan: Worksheet) => send<Experiment>('PUT', `/experiments/${id}`, { plan }),
  markExperimentRead: (id: number) => send<Experiment>('POST', `/experiments/${id}/mark-read`),
  deleteExperiment: (id: number) => send<void>('DELETE', `/experiments/${id}`),

  reports: (projectId: number) => request<Report[]>(`/projects/${projectId}/reports`),
  generateReport: (projectId: number) => send<Report>('POST', `/projects/${projectId}/reports`),
  saveReport: (id: number, title: string, sections: ReportSection[]) =>
    send<Report>('PUT', `/reports/${id}`, { title, sections }),
  deleteReport: (id: number) => send<void>('DELETE', `/reports/${id}`),
  reportMarkdownUrl: (id: number) => `${BASE}/reports/${id}/export.md`,

  ask: (projectId: number, message: string, history: { role: 'user' | 'assistant'; content: string }[]) =>
    send<{ answer: string; follow_up_questions?: string[]; provenance: Provenance }>('POST', `/projects/${projectId}/assistant`, { message, history }),
}
