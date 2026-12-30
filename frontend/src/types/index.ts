export interface UserProfile {
  id: string;
  tenant_id: string;
  tenant_name: string;
  email: string;
  full_name: string;
  roles: string[];
  department: string;
  clearance_level: number;
  clearance_label: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: UserProfile;
}

export interface DemoPersonasResponse {
  demo_mode: boolean;
  personas: UserProfile[];
}

export interface DocumentItem {
  id: string;
  tenant_id: string;
  owner_id: string;
  title: string;
  source_filename: string;
  content_type: string;
  raw_size_bytes: number;
  chunk_count: number;
  classification_level: number;
  classification_label: string;
  allowed_roles: string[];
  allowed_departments: string[];
  created_at: string;
  updated_at: string;
  can_manage: boolean;
}

export interface DocumentChunk {
  id: string;
  chunk_index: number;
  content: string;
  token_count: number;
  classification_level: number;
  classification_label: string;
  allowed_roles: string[];
  allowed_departments: string[];
}

export interface DocumentDetail extends DocumentItem {
  chunks: DocumentChunk[];
}

export interface CitedChunk {
  citation: string;
  chunk_id: string;
  document_id: string;
  document_title: string;
  source_filename: string;
  chunk_index: number;
  content: string;
  similarity: number;
  classification_level: number;
  classification_label: string;
  allowed_roles: string[];
  allowed_departments: string[];
}

export interface QueryResponse {
  request_id: string;
  audit_event_id: string;
  query: string;
  answer: string;
  citations: CitedChunk[];
  total_returned: number;
  filtered_out_count: number | null;
  filter_stats_note: string | null;
  provider_used: string;
  embedding_model: string;
  latency_ms: number;
  security_context: {
    tenant_id: string;
    roles: string[];
    department: string;
    clearance_level: number;
    clearance_label: string;
    rls_enforced: boolean;
  };
}

export interface AuditLogEntry {
  id: number;
  event_id: string;
  tenant_id: string;
  user_id: string | null;
  user_email: string | null;
  roles_snapshot: string[];
  department_snapshot: string;
  clearance_snapshot: number;
  action: string;
  status: string;
  resource_type: string | null;
  resource_id: string | null;
  query_text: string | null;
  retrieved_chunk_ids: string[];
  retrieved_document_ids: string[];
  similarity_scores: number[];
  denied_candidates_count: number;
  provider_used: string | null;
  latency_ms: number | null;
  request_id: string | null;
  metadata: Record<string, unknown>;
  prev_hash: string;
  row_hash: string;
  created_at: string;
}

export interface AuditListResponse {
  items: AuditLogEntry[];
  total: number;
  limit: number;
  offset: number;
}

export interface AuditVerifyResponse {
  tenant_id: string;
  verified: boolean;
  checked_entries: number;
  broken_at_id: number | null;
  message: string;
}

export interface HealthResponse {
  status: string;
  database: string;
  rls_role: string;
  rls_bypass_disabled: boolean;
  embedding_provider: string;
  llm_provider: string;
  demo_mode: boolean;
}

export const CLASSIFICATION_OPTIONS = [
  { level: 1, label: "public", title: "L1 Public" },
  { level: 2, label: "internal", title: "L2 Internal" },
  { level: 3, label: "confidential", title: "L3 Confidential" },
  { level: 4, label: "restricted", title: "L4 Restricted" },
] as const;

export const ROLE_OPTIONS = [
  "admin",
  "executive",
  "engineer",
  "hr",
  "finance",
  "viewer",
] as const;

export const DEPT_OPTIONS = [
  "executive",
  "engineering",
  "hr",
  "finance",
  "sales",
  "general",
] as const;
