import type {
  AuditListResponse,
  AuditVerifyResponse,
  DemoPersonasResponse,
  DocumentDetail,
  DocumentItem,
  HealthResponse,
  QueryResponse,
  TokenResponse,
} from "../types";

const BASE_URL = (import.meta.env.VITE_API_URL || "").replace(/\/$/, "");

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  token?: string | null
): Promise<T> {
  const headers = new Headers(options.headers);
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (!(options.body instanceof FormData) && options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const resp = await fetch(`${BASE_URL}${path}`, {
    ...options,
    headers,
  });

  if (resp.status === 204) {
    return undefined as T;
  }

  const contentType = resp.headers.get("content-type") || "";
  const isJson = contentType.includes("application/json");
  const payload = isJson ? await resp.json() : await resp.text();

  if (!resp.ok) {
    const detail =
      isJson && payload && typeof payload === "object" && "detail" in payload
        ? String((payload as { detail: unknown }).detail)
        : typeof payload === "string" && payload
          ? payload
          : `Request failed with status ${resp.status}`;
    throw new ApiError(resp.status, detail);
  }

  return payload as T;
}

export const api = {
  health: () => request<HealthResponse>("/api/health"),

  demoPersonas: () => request<DemoPersonasResponse>("/api/auth/demo-personas"),

  demoLogin: (email: string) =>
    request<TokenResponse>("/api/auth/demo-login", {
      method: "POST",
      body: JSON.stringify({ email }),
    }),

  login: (email: string, password: string) =>
    request<TokenResponse>("/api/auth/login", {
      method: "POST",
      body: JSON.stringify({ email, password }),
    }),

  listDocuments: (token: string) => request<DocumentItem[]>("/api/documents", {}, token),

  getDocument: (token: string, docId: string) =>
    request<DocumentDetail>(`/api/documents/${docId}`, {}, token),

  createTextDocument: (
    token: string,
    payload: {
      title: string;
      content: string;
      source_filename?: string;
      classification_level: number;
      allowed_roles: string[];
      allowed_departments: string[];
    }
  ) =>
    request<DocumentItem>(
      "/api/documents",
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
      token
    ),

  uploadDocument: (token: string, formData: FormData) =>
    request<DocumentItem>(
      "/api/documents/upload",
      {
        method: "POST",
        body: formData,
      },
      token
    ),

  updateDocumentAcl: (
    token: string,
    docId: string,
    payload: {
      title?: string;
      classification_level: number;
      allowed_roles: string[];
      allowed_departments: string[];
    }
  ) =>
    request<DocumentItem>(
      `/api/documents/${docId}/acl`,
      {
        method: "PATCH",
        body: JSON.stringify(payload),
      },
      token
    ),

  deleteDocument: (token: string, docId: string) =>
    request<void>(`/api/documents/${docId}`, { method: "DELETE" }, token),

  query: (
    token: string,
    payload: { query: string; top_k?: number; min_similarity?: number }
  ) =>
    request<QueryResponse>(
      "/api/query",
      {
        method: "POST",
        body: JSON.stringify(payload),
      },
      token
    ),

  listAudit: (
    token: string,
    params: { action?: string; search?: string; limit?: number; offset?: number } = {}
  ) => {
    const qs = new URLSearchParams();
    if (params.action) qs.set("action", params.action);
    if (params.search) qs.set("search", params.search);
    if (params.limit) qs.set("limit", String(params.limit));
    if (params.offset) qs.set("offset", String(params.offset));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<AuditListResponse>(`/api/audit${suffix}`, {}, token);
  },

  verifyAuditChain: (token: string) =>
    request<AuditVerifyResponse>("/api/audit/verify", {}, token),
};
