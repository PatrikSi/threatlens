export interface ResearchConnectionTool {
  id: string
  name: string
  description: string
  input_schema: Record<string, unknown>
  definition?: Record<string, unknown>
  schema_digest: string
  connector_revision: number
  approval_revision: number
  approved: boolean
  approved_by_user_id: string | null
  approved_at: string | null
  approval_block_reason: string | null
  read_only_hint: boolean
}

export interface ResearchConnection {
  id: string
  name: string
  endpoint: string
  protocol_version: '2026-07-28' | '2025-11-25'
  enabled: boolean
  revision: number
  allowed_label_ids: string[]
  result_handling_label_id: string
  credential_configured: boolean
  credential_error: string | null
  created_at: string
  updated_at: string
  tools: ResearchConnectionTool[]
}

export interface ResearchConnectionPage {
  items: ResearchConnection[]
  total: number
  limit: number
  offset: number
}

export interface ResearchConnectionWrite {
  name: string
  endpoint: string
  protocol_version: '2026-07-28' | '2025-11-25'
  enabled: boolean
  allowed_label_ids: string[]
  result_handling_label_id: string
  revision?: number
  credential?: string
  clear_credential?: boolean
}
