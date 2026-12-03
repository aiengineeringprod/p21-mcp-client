export type RunStatus =
  | "queued"
  | "running"
  | "completed"
  | "budget_exhausted"
  | "timed_out"
  | "cancelled"
  | "failed"
  | "unknown_outcome";

export interface Session {
  tenant_id: string;
  caller_id: string;
  role: "reader" | "operator" | "steward";
  servers: string[];
  policy_version: string;
  model_provider: "fixture" | "azure";
}

export interface ToolView {
  server: string;
  name: string;
  title: string | null;
  description: string;
  read_only: boolean;
  allowed: boolean;
  quarantined: boolean;
  reasons: string[];
  input_schema: Record<string, unknown>;
}

export interface ServerError {
  server: string;
  code: string;
  message: string;
}

export interface ToolCatalog {
  policy_version: string;
  tools: ToolView[];
  server_errors: ServerError[];
}

export interface RunEvent {
  seq: number;
  kind: string;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface Run {
  id: string;
  tenant_id: string;
  caller_id: string;
  purpose: string;
  goal: string;
  status: RunStatus;
  servers: string[];
  steps: number;
  max_steps: number;
  final_answer: string;
  error_code: string | null;
  policy_version: string;
  created_at: string;
  updated_at: string;
  finished_at: string | null;
}

export interface RunDetail extends Run {
  events: RunEvent[];
}

export interface AuditEvent {
  id: number;
  action: string;
  resource: string;
  outcome: string;
  policy_version: string;
  detail: Record<string, unknown>;
  created_at: string;
}

export interface ApiOperation {
  path: string;
  method: string;
  summary: string;
}
