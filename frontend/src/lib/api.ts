/**
 * Zydrakon AI - Frontend API Client & Typed Contracts
 * Connects Next.js to FastAPI Backend (REST & SSE)
 */

import { takeSseEvents } from "@/lib/sse";

export interface User {
  id: string;
  email: string;
  name: string;
  role: "employee" | "unit_admin" | "super_admin" | "tech_admin";
  unit_id: string;
  status: string;
}

export interface ColumnProfile {
  name: string;
  inferred_type: string;
  role?: string;
  null_count: number;
  unique_count: number;
  sample_values: string[];
  min?: number | null;
  max?: number | null;
  mean?: number | null;
  top_values?: Record<string, number>;
  earliest?: string;
  latest?: string;
}

export interface SchemaProfile {
  sheets?: string[];
  row_count?: number;
  column_count?: number;
  columns?: ColumnProfile[];
  error?: string;
}

export interface StoredFile {
  id: string;
  original_name: string;
  content_type: string;
  size_bytes: number;
  status: "pending_upload" | "uploaded" | "scanning" | "ingesting" | "ready" | "needs_mapping" | "error";
  schema_profile?: SchemaProfile;
  created_at: string;
}

export interface ChatSession {
  id: string;
  user_id: string;
  unit_id: string;
  title: string;
  created_at: string;
  updated_at: string;
}

/** One thing the analyst did while answering, as reported by the backend. */
export interface ActivityStep {
  key: string;
  title: string;
  state: "running" | "done" | "warning" | "failed";
  started_at: string;
  duration_ms?: number;
  detail?: string;
  data?: { sql?: string | null };
}

export interface HealthStatus {
  status: string;
  brand?: { name: string; creator: string };
  database: { connected: boolean; engine?: string };
  /** Only sent to signed-in people. */
  services?: { analysis_engine: string; orchestration: string; ai_provider: string; last_provider?: string | null };
}

export interface ChatMessage {
  id: string;
  chat_id: string;
  user_id?: string;
  role: "user" | "assistant" | "system";
  content: string;
  attachments?: string[];
  file_ids?: string[];
  analysis_id?: string;
  created_at: string;
  metadata?: {
    result?: {
      columns: string[];
      rows: Record<string, any>[];
      duration_ms?: number;
      row_count?: number;
    };
    verification?: any;
    provenance?: any;
    activity?: ActivityStep[];
    error_code?: string;
  };
}

export interface PolicyRule {
  rule_id: string;
  description: string;
  condition: {
    field: string;
    operator: string;
    value?: any;
    value_source?: string;
  };
  severity: "low" | "medium" | "high" | "critical";
}

export interface Policy {
  id: string;
  policy_code: string;
  title: string;
  department: string;
  unit_ids: string[];
  version: number;
  effective_from: string;
  effective_to?: string | null;
  description: string;
  rules: PolicyRule[];
  status: string;
}

export interface InterruptOption {
  id: string;
  label: string;
  value?: string;
}

export interface PendingInterruptPayload {
  interrupt_id: string;
  type: "choice" | "confirmation" | "free_text";
  reason: string;
  question: string;
  options: InterruptOption[];
  placeholder?: string;
  context?: Record<string, any>;
}

export interface PendingInterruptState {
  pending: boolean;
  analysis_id: string | null;
  thread_id?: string | null;
  interrupt: PendingInterruptPayload | null;
}

export interface AnalysisProvenance {
  source_files?: string[];
  source_sheets?: string[];
  evidence_rows?: number[];
  policy_code?: string;
  policy_version?: number;
  query_hash?: string;
  result_hash?: string;
  verification_status?: string;
}

export interface AnalysisResult {
  id: string;
  chat_id: string;
  message_id?: string;
  user_id: string;
  status: string;
  thread_id?: string | null;
  intent: string;
  question: string;
  plan?: any;
  pending_interrupt?: PendingInterruptPayload | null;
  resolved_bindings?: Record<string, unknown>[];
  result?: {
    engine?: string;
    columns?: string[];
    rows?: Record<string, any>[];
    total_violations?: number;
    evidence_rows?: number[];
    violations?: any[];
    rule_summaries?: any[];
    [key: string]: any;
  };
  verification?: {
    passed: boolean;
    checks: Record<string, boolean>;
    warnings?: string[];
  };
  provenance?: AnalysisProvenance;
  activity?: ActivityStep[];
  error?: string | null;
  created_at: string;
  completed_at?: string;
}

export interface SourceRowsPage {
  columns: { name: string; type: string; used: boolean }[];
  rows: unknown[][];
  row_numbers: number[];
  total: number;
  offset: number;
  file_names: string[];
  /** False when the query was too unusual to trace, so the whole file is shown. */
  exact: boolean;
  narrowed: boolean;
  conditions: string[];
  grouped_by: string[];
  groups: { index: number; values: unknown[] }[];
}

export interface ResumeAnalysisResponse {
  analysis_id: string;
  status: string;
  interrupt?: PendingInterruptPayload | null;
  idempotent_replay?: boolean;
  explanation?: string;
  result?: AnalysisResult["result"] | null;
  verification?: AnalysisResult["verification"] | null;
  provenance?: AnalysisProvenance | null;
  error?: string;
}

export class ApiError extends Error {
  status: number;
  code?: string;

  constructor(message: string, status: number, code?: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.code = code;
  }
}

const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
const LOGIN_ENDPOINT = "/api/v1/auth/login";
const TOKEN_KEY = "universal_analyst_token";

let inMemoryToken: string | null = null;
let inMemoryCsrf: string | null = null;

function getCookie(name: string): string | null {
  if (typeof document === "undefined") return null;
  const match = document.cookie.match(new RegExp(`(^| )${name}=([^;]+)`));
  return match ? decodeURIComponent(match[2]) : null;
}

/** The cookie when this page can read it, else the copy the server sent in a header. */
function csrfHeader(): Record<string, string> {
  const token = getCookie("csrf_token") ?? inMemoryCsrf;
  return token ? { "X-CSRF-Token": token } : {};
}

export function getStoredToken(): string | null {
  return inMemoryToken;
}

export function setStoredToken(token: string): void {
  // Keep bearer tokens in memory only; browser sessions rely on the httpOnly SameSite=Lax cookie.
  inMemoryToken = token;
}

export function clearStoredToken(): void {
  inMemoryToken = null;
  inMemoryCsrf = null;
  if (typeof window !== "undefined") {
    sessionStorage.removeItem(TOKEN_KEY);
    localStorage.removeItem(TOKEN_KEY);
  }
}

/** Pull a readable message out of either error shape the backend uses. */
function readError(body: any, status: number): { message: string; code?: string } {
  if (body?.error?.message) return { message: body.error.message, code: body.error.code };
  if (typeof body?.detail === "string") return { message: body.detail };
  if (Array.isArray(body?.detail) && body.detail[0]?.msg) {
    const issue = body.detail[0];
    // Pydantic prefixes messages written by the server with "Value error, ".
    issue.msg = String(issue.msg).replace(/^Value error, /, "");
    const field = String(issue.loc?.at(-1) ?? "").replace(/_/g, " ");
    return { message: field ? `${field.charAt(0).toUpperCase()}${field.slice(1)}: ${issue.msg}` : issue.msg };
  }
  return { message: `The server returned an error (${status}).` };
}

async function fetchWithAuth(endpoint: string, options: RequestInit = {}): Promise<any> {
  const token = getStoredToken();
  const headers = new Headers(options.headers || {});

  if (!headers.has("Content-Type") && !(options.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }

  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  for (const [name, value] of Object.entries(csrfHeader())) headers.set(name, value);

  const url = `${API_BASE_URL}${endpoint}`;
  let response: Response;
  try {
    response = await fetch(url, {
      ...options,
      headers,
      credentials: "include", // Send secure HttpOnly cookies across requests
    });
  } catch (err) {
    if (err instanceof DOMException && err.name === "AbortError") throw err;
    throw new ApiError("Can't reach the analysis server. Check that the backend is running.", 0);
  }

  inMemoryCsrf = response.headers.get("X-CSRF-Token") ?? inMemoryCsrf;

  // On sign-in itself a 401 means wrong details, not an expired session.
  if (response.status === 401 && endpoint !== LOGIN_ENDPOINT) {
    clearStoredToken();
    if (typeof window !== "undefined" && !window.location.pathname.startsWith("/login")) {
      window.location.replace("/login");
    }
    throw new ApiError("Your session has expired. Sign in again.", 401);
  }

  if (!response.ok) {
    const { message: errorMsg, code: errorCode } = readError(
      await response.json().catch(() => null),
      response.status,
    );
    throw new ApiError(errorMsg, response.status, errorCode);
  }

  if (response.status === 204) return null;
  return response.json();
}

export const api = {
  // Authentication
  async login(email: string, password: string): Promise<{ access_token: string; user: User }> {
    const res = await fetchWithAuth(LOGIN_ENDPOINT, {
      method: "POST",
      body: JSON.stringify({ email, password }),
    });
    if (res.access_token) {
      setStoredToken(res.access_token);
    }
    return res;
  },

  async devQuickLoginRoles(): Promise<string[]> {
    try {
      const res = await fetchWithAuth("/api/v1/auth/dev-quick-login");
      return res?.enabled ? res.roles : [];
    } catch {
      return [];
    }
  },

  async devQuickLogin(role: string): Promise<{ access_token: string; user: User }> {
    const res = await fetchWithAuth(`/api/v1/auth/dev-quick-login?role=${encodeURIComponent(role)}`, { method: "POST" });
    if (res.access_token) setStoredToken(res.access_token);
    return res;
  },

  async register(data: { email: string; password: string; name: string }): Promise<User> {
    return fetchWithAuth("/api/v1/auth/register", {
      method: "POST",
      body: JSON.stringify(data),
    });
  },

  async getMe(): Promise<User> {
    return fetchWithAuth("/api/v1/auth/me");
  },

  async listUsers(): Promise<User[]> {
    return fetchWithAuth("/api/v1/auth/admin/users");
  },

  async setAccess(userId: string, role: User["role"], unitId: string): Promise<User> {
    return fetchWithAuth("/api/v1/auth/admin/role-grants", {
      method: "POST",
      body: JSON.stringify({ user_id: userId, new_role: role, unit_id: unitId, reason: "Changed in account settings" }),
    });
  },

  async logout(): Promise<void> {
    try {
      await fetchWithAuth("/api/v1/auth/logout", { method: "POST" });
    } catch {}
    clearStoredToken();
  },

  // Files & Datasets
  /** XMLHttpRequest rather than fetch, because only it reports upload progress. */
  uploadFile(file: File, onProgress?: (fraction: number) => void): Promise<StoredFile> {
    return new Promise((resolve, reject) => {
      const request = new XMLHttpRequest();
      request.open("POST", `${API_BASE_URL}/api/v1/files`);
      request.withCredentials = true;
      const token = getStoredToken();
      if (token) request.setRequestHeader("Authorization", `Bearer ${token}`);
      for (const [name, value] of Object.entries(csrfHeader())) request.setRequestHeader(name, value);
      request.upload.onprogress = (event) => {
        if (event.lengthComputable) onProgress?.(event.loaded / event.total);
      };
      request.onerror = () => reject(new ApiError("The upload was interrupted. Try again.", 0));
      request.onload = () => {
        let body: any = null;
        try {
          body = JSON.parse(request.responseText);
        } catch {
          /* handled by the status check below */
        }
        if (request.status >= 200 && request.status < 300 && body) {
          resolve(body);
          return;
        }
        const { message, code } = readError(body, request.status);
        reject(new ApiError(message, request.status, code));
      };
      const form = new FormData();
      form.append("file", file);
      request.send(form);
    });
  },

  async listFiles(): Promise<StoredFile[]> {
    return fetchWithAuth("/api/v1/files");
  },

  async getFile(fileId: string): Promise<StoredFile> {
    return fetchWithAuth(`/api/v1/files/${fileId}`);
  },

  async previewFile(fileId: string): Promise<{ columns: string[]; rows: Record<string, unknown>[]; total_rows: number }> {
    return fetchWithAuth(`/api/v1/files/${fileId}/preview`);
  },

  async deleteFile(fileId: string): Promise<{ status: string; id: string }> {
    return fetchWithAuth(`/api/v1/files/${fileId}`, {
      method: "DELETE",
    });
  },

  // Chats & Conversations
  async createChat(title: string = "New Analysis"): Promise<ChatSession> {
    return fetchWithAuth("/api/v1/chats", {
      method: "POST",
      body: JSON.stringify({ title }),
    });
  },

  async listChats(): Promise<ChatSession[]> {
    return fetchWithAuth("/api/v1/chats");
  },

  async getChat(chatId: string): Promise<ChatSession> {
    return fetchWithAuth(`/api/v1/chats/${chatId}`);
  },

  async deleteChat(chatId: string): Promise<{ status: string; id: string }> {
    return fetchWithAuth(`/api/v1/chats/${chatId}`, {
      method: "DELETE",
    });
  },

  async renameChat(chatId: string, title: string): Promise<ChatSession> {
    return fetchWithAuth(`/api/v1/chats/${chatId}`, { method: "PATCH", body: JSON.stringify({ title }) });
  },

  async getActiveAnalysis(chatId: string): Promise<{ analysis_id: string | null; status: string | null }> {
    return fetchWithAuth(`/api/v1/chats/${chatId}/active-analysis`);
  },

  async getHealth(): Promise<HealthStatus> {
    return fetchWithAuth("/api/v1/health");
  },

  async getMessages(chatId: string): Promise<ChatMessage[]> {
    return fetchWithAuth(`/api/v1/chats/${chatId}/messages`);
  },

  async sendMessage(
    chatId: string,
    content: string,
    fileIds: string[] = [],
    aiTier: "low" | "pro" = "low",
    skipRewrite: boolean = false
  ): Promise<{ message_id: string; analysis_id: string; status: string }> {
    return fetchWithAuth(`/api/v1/chats/${chatId}/messages`, {
      method: "POST",
      body: JSON.stringify({ content, file_ids: fileIds, ai_tier: aiTier, skip_rewrite: skipRewrite }),
    });
  },

  // Policies
  async listPolicies(): Promise<Policy[]> {
    return fetchWithAuth("/api/v1/policies");
  },

  async getPolicy(policyId: string): Promise<Policy> {
    return fetchWithAuth(`/api/v1/policies/${policyId}`);
  },

  // Analysis & Verification
  async getAnalysis(analysisId: string): Promise<AnalysisResult> {
    return fetchWithAuth(`/api/v1/analysis/${analysisId}`);
  },

  /** A page of the file's own rows that the answer was worked out from. */
  async getSourceRows(
    analysisId: string,
    options: { offset: number; limit: number; search?: string; sort?: number; descending?: boolean; group?: number | null },
  ): Promise<SourceRowsPage> {
    const query = new URLSearchParams();
    for (const [name, value] of Object.entries(options)) {
      if (value !== undefined && value !== null && value !== "") query.set(name, String(value));
    }
    return fetchWithAuth(`/api/v1/analysis/${analysisId}/rows?${query}`);
  },

  async getPendingInterrupt(chatId: string): Promise<PendingInterruptState> {
    return fetchWithAuth(`/api/v1/chats/${chatId}/pending-interrupt`);
  },

  async resumeAnalysis(
    analysisId: string,
    interruptId: string,
    response: unknown
  ): Promise<ResumeAnalysisResponse> {
    return fetchWithAuth(`/api/v1/analysis/${analysisId}/resume`, {
      method: "POST",
      body: JSON.stringify({ interrupt_id: interruptId, response }),
    });
  },

  async cancelAnalysis(analysisId: string): Promise<{ analysis_id: string; status: string }> {
    return fetchWithAuth(`/api/v1/analysis/${analysisId}/cancel`, {
      method: "POST",
    });
  },

  async submitAnalysisFeedback(
    analysisId: string,
    category: string,
    comment?: string,
    correction?: Record<string, any>
  ): Promise<any> {
    return fetchWithAuth(`/api/v1/analysis/${analysisId}/feedback`, {
      method: "POST",
      body: JSON.stringify({ category, comment, correction }),
    });
  },

  /**
   * Follow a run's live events until the server closes the stream.
   * Uses fetch instead of EventSource so the request carries the sign-in token.
   */
  async streamEvents(
    analysisId: string,
    onEvent: (type: string, data: any) => void,
    signal: AbortSignal,
  ): Promise<void> {
    const token = getStoredToken();
    const response = await fetch(`${API_BASE_URL}/api/v1/analysis/${analysisId}/events`, {
      headers: { Accept: "text/event-stream", ...(token ? { Authorization: `Bearer ${token}` } : {}) },
      credentials: "include",
      signal,
    });
    if (!response.ok || !response.body) {
      throw new ApiError(readError(await response.json().catch(() => null), response.status).message, response.status);
    }
    const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
    let buffer = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) return;
      buffer = takeSseEvents(buffer + value, onEvent);
    }
  },
};
