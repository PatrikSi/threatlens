export interface ResearchBudget {
  max_steps: number
  max_sources: number
  max_tokens: number
  max_elapsed_seconds: number
}

export interface ResearchScope {
  q?: string | null
  feed_ids?: string[]
  item_ids?: string[]
  since?: string | null
  until?: string | null
}

export interface ResearchTool {
  id: string
  name: string
  description: string
  external: boolean
  result_handling_label_id?: string | null
  result_handling_label_name?: string | null
}

export interface ResearchCapabilities {
  enabled: boolean
  ai_configured: boolean
  can_write: boolean
  limits: ResearchBudget
  tools: ResearchTool[]
  feeds?: Array<{ id: string; name: string }> | null
  feeds_truncated?: boolean
}

export type ResearchRunStatus = 'queued' | 'running' | 'ready' | 'error' | 'blocked' | 'canceled'

export interface ResearchEvidence {
  key: string
  title: string
  url: string | null
  item_id?: string | null
  report_id?: string | null
  quote: string
  source_revision: string
  published_at?: string | null
  source_kind: string
}

export interface ResearchStep {
  id: string
  position: number
  tool: string
  status: string
  input_summary?: string | null
  output_summary?: string | null
  error_code?: string | null
  elapsed_ms?: number | null
}

export interface ResearchRun {
  id: string
  session_id: string
  revision: number
  status: ResearchRunStatus
  question: string
  scope: ResearchScope
  external_tool_ids: string[]
  baseline_report_id: string | null
  answer_markdown: string | null
  accepted_article_count?: number
  evidence: ResearchEvidence[]
  steps: ResearchStep[]
  budget: ResearchBudget
  usage: { tool_calls: number; tokens_reserved: number; elapsed_ms: number }
  cancel_requested: boolean
  error_code?: string | null
  error_message?: string | null
  report_id?: string | null
  created_at: string
  updated_at: string
  warnings?: string[]
}

export type ResearchRunStatusView = Pick<
  ResearchRun,
  'id' | 'session_id' | 'revision' | 'status' | 'cancel_requested'
>
export type ResearchRunSummary = Pick<
  ResearchRun,
  | 'id'
  | 'session_id'
  | 'revision'
  | 'status'
  | 'question'
  | 'created_at'
  | 'updated_at'
  | 'cancel_requested'
>

export interface ResearchSessionSummary {
  id: string
  title: string
  revision: number
  created_at: string
  updated_at: string
  latest_run_status: ResearchRunStatus | null
}

export interface ResearchSessionDetail extends ResearchSessionSummary {
  runs: ResearchRunSummary[]
  next_run_cursor?: string | null
}

export interface ResearchSessionPage {
  items: ResearchSessionSummary[]
  next_cursor: string | null
}

export interface ResearchRunRequest {
  question: string
  expected_revision: number
  scope: ResearchScope
  budget: ResearchBudget
  external_tool_ids: string[]
  baseline_report_id?: string
}
