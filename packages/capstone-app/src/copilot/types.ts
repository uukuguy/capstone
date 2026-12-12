export interface CapstoneAppContext {
  schema?: 'capstone-app-context/1'
  source: string
  summary?: string
  data: Record<string, unknown>
}

export interface CapstoneActionProposal {
  schema: 'capstone-action-proposal/1'
  proposal_id: string
  action_type: string
  title: string
  summary?: string
  payload: Record<string, unknown>
  provenance_refs: string[]
  requires_confirmation: boolean
  status: 'pending' | 'applying' | 'applied' | 'dismissed'
  attempt_id?: string | null
  task_id?: string | null
  created_at?: string | null
  resolved_at?: string | null
  resolution_note?: string | null
}

export interface VerifiedGatewayCallTrace {
  event_seq?: number
  trace_index?: number
  tool_call_id: string
  attempt_id?: string | null
  task_id?: string | null
  registered_tool_name: string
  tool_name: string
  read_only_verified: boolean
  status: 'ok' | 'error'
  reused: boolean
  connection_id?: string | null
  instance_id?: string | null
  catalog_revision: string
  tool_contract_revision: string
  arguments?: Record<string, unknown> | null
  arguments_truncated?: boolean
  arguments_sha256: string
  output_sha256: string
  observed_at: string
  response_schema_summary?: {
    top_keys?: string[]
    status?: string
    columns?: string[]
    row_count?: number
  }
}

export interface CopilotQuickAction {
  id: string
  label: string
  prompt: string
  workMode?: 'standard' | 'aligned'
}

export interface CopilotMessage {
  id: string
  role: 'user' | 'assistant'
  content: string
  status: 'streaming' | 'done' | 'error' | 'aborted'
  errorMessage?: string
  proposal?: CapstoneActionProposal | null
}

export interface CapstoneCopilotClientConfig {
  apiBaseUrl?: string
  headers?: Record<string, string>
  fetchImpl?: typeof fetch
  workTargetId?: string
}

export interface SendCopilotTurnOptions {
  workMode?: 'standard' | 'aligned'
  appContext?: CapstoneAppContext | null
  signal?: AbortSignal
  onDelta?: (delta: string) => void
  onEvent?: (event: Record<string, unknown>) => void
}
