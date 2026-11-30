/**
 * The Game Editor's API client. Every call has a deadline and an author-readable error:
 * the server's own `detail` when it sent one, a plain explanation when it did not.
 */

import { API_BASE, API_PREFIX } from "../config";
import type { Asset, AssetCategory, Issue, Project, Stats } from "./model";

export const EDITOR_URL = `${API_BASE}${API_PREFIX}/editor`;

export class EditorError extends Error {
  status: number;
  constructor(message: string, status: number) { super(message); this.status = status; }
}

export interface ProjectRecord {
  id: string; revision: number; data: Project; stats: Stats; issues: Issue[]; storage: string; files: string;
  updatedAt: string; updatedBy: string;
}
export type SaveResult = Omit<ProjectRecord, "data">;
export interface Head { revision: number; updatedAt: string; updatedBy: string; pendingProposals: number }
export interface Op { tool: string; args: Record<string, unknown> }
export interface OpResult { index: number; tool: string; ok: boolean; error: string; result: Record<string, unknown> }
export interface FieldChange { field: string; before: unknown; after: unknown }
export interface Diff {
  scenes: { id: string; name: string; change: "added" | "removed" | "modified"; fields?: FieldChange[];
    events: { id: string; type: string; change: "added" | "removed" | "modified"; before: string | null; after: string | null }[] }[];
  characters: { id: string; name: string; change: string; fields?: FieldChange[] }[];
  variables: { id: string; name: string; change: string; fields?: FieldChange[] }[];
  assets: { id: string; name: string; change: string; fields?: FieldChange[] }[];
  templates: { id: string; name: string; change: string }[];
  settings: FieldChange[];
  counts: Record<string, number>;
}
export interface Proposal {
  id: string; status: "pending" | "applied" | "rejected"; actor: string; source: string; instruction: string;
  summary: string; steps: string[]; references: string[]; warnings: string[]; created_at: string; updated_at?: string;
  history_id: string | null; provider?: string; ops: Op[];
  lines?: string[]; diff?: Diff; results?: OpResult[]; applicable?: number; issues?: Issue[]; stats?: Stats; after?: Project;
}
export interface HistoryEntry {
  id: string; seq: number; actor: string; source: string; summary: string; lines: string[]; references: string[];
  created_at: string; revision: number; reverted: boolean; operations: number; touched: string[]; diff?: Diff;
}
export interface Activity { created_at: string; actor: string; action: string; summary: string; status: string }
export interface Template { id: string; name: string; genre: string; description: string }
export interface EditorStatus { storage: string; agent: boolean; mcp: boolean; files: string; templates: Template[] }
export interface McpToken { token: string | null; created_at: string | null }
export interface Excerpt { source: string; path: string; section: string; text: string }
export type AgentResult =
  | { kind: "proposal"; proposal: Proposal; provider: string }
  | { kind: "message"; summary: string; steps: string[]; warnings: string[]; references: string[]; provider: string }
  | { kind: "analysis"; summary: string; findings: { severity: "info" | "warning" | "error"; message: string; references: string[] }[];
      facts: Record<string, unknown>; provider: string };
export interface BuildResult {
  ok: boolean; id?: string; target?: string; url?: string; download?: string; filename?: string;
  steps: { name: string; ok: boolean; detail: string }[]; warnings?: string[]; issues?: Issue[];
}

async function request<T>(path: string, init: RequestInit & { deadline?: number; raw?: boolean } = {}): Promise<T> {
  const controller = new AbortController();
  const outer = init.signal;
  const abort = () => controller.abort();
  outer?.addEventListener("abort", abort, { once: true });
  if (outer?.aborted) controller.abort();
  const timer = setTimeout(abort, init.deadline ?? 20000);
  try {
    const response = await fetch(`${EDITOR_URL}${path}`, { ...init, signal: controller.signal });
    if (!response.ok) {
      const body = await response.json().catch(() => null) as { detail?: unknown } | null;
      const detail = typeof body?.detail === "string" ? body.detail : response.status === 404
        ? "This project could not be found. Check the link." : response.status === 503
          ? "The editor's storage is unreachable. Your edits are kept in this browser; retry in a moment."
          : `The request failed (${response.status}).`;
      throw new EditorError(detail, response.status);
    }
    if (init.raw) return await response.blob() as T;
    return await response.json() as T;
  } catch (failure) {
    if (failure instanceof EditorError) throw failure;
    if (outer?.aborted) throw failure;
    throw new EditorError(controller.signal.aborted ? "The editor took too long to answer. Retry in a moment."
      : "Cannot reach the DecaLove server. Your edits are kept in this browser.", 0);
  } finally {
    clearTimeout(timer);
    outer?.removeEventListener("abort", abort);
  }
}

const json = (method: string, body: unknown, extra: RequestInit & { deadline?: number } = {}) => ({
  ...extra, method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
});

export const editorApi = {
  status: (signal?: AbortSignal) => request<EditorStatus>("/status", { signal, deadline: 8000 }),
  create: (template: string, title: string, author = "") => request<ProjectRecord>("/projects", json("POST", { template, title, author })),
  open: (id: string, signal?: AbortSignal) => request<ProjectRecord>(`/projects/${id}`, { signal }),
  save: (id: string, revision: number, data: Project) => request<SaveResult>(`/projects/${id}`, json("PUT", { revision, data })),
  head: (id: string, signal?: AbortSignal) => request<Head>(`/projects/${id}/head`, { signal, deadline: 8000 }),
  duplicate: (id: string) => request<ProjectRecord>(`/projects/${id}/duplicate`, { method: "POST" }),
  exportZip: (id: string) => request<Blob>(`/projects/${id}/export`, { raw: true, deadline: 60000 }),
  importFile: (file: File) => request<ProjectRecord & { warnings: string[] }>("/projects/import", {
    method: "POST", body: file, headers: { "Content-Type": file.type || "application/octet-stream" }, deadline: 60000 }),
  upload: (id: string, file: File, category: AssetCategory) => request<{ asset: Asset; duplicate: boolean }>(
    `/projects/${id}/assets?name=${encodeURIComponent(file.name)}&category=${category}`,
    { method: "POST", body: file, headers: { "Content-Type": file.type || "application/octet-stream" }, deadline: 60000 }),
  assetUrl: (id: string, assetId: string) => `${EDITOR_URL}/projects/${id}/assets/${assetId}`,
  buildAssetUrl: (buildId: string, assetId: string) => `${EDITOR_URL}/builds/${buildId}/assets/${assetId}`,
  importDocument: (id: string, body: { text: string; path: string; source_id: string; role: "story" | "character"; truth?: string[]; chapter?: string; sync?: boolean }) =>
    request<Proposal>(`/projects/${id}/import-document`, json("POST", body, { deadline: 30000 })),
  propose: (id: string, body: { summary: string; ops: Op[]; source?: "editor" | "import" | "sync"; references?: string[]; warnings?: string[] }) =>
    request<Proposal>(`/projects/${id}/proposals`, json("POST", body)),
  proposals: (id: string, status = "pending", signal?: AbortSignal) => request<{ proposals: Proposal[] }>(`/projects/${id}/proposals?status=${status}`, { signal }),
  proposal: (id: string, proposalId: string) => request<Proposal>(`/projects/${id}/proposals/${proposalId}`),
  apply: (id: string, proposalId: string, revision: number, include: number[] | null) =>
    request<ProjectRecord & { history: HistoryEntry; results: OpResult[] }>(`/projects/${id}/proposals/${proposalId}/apply`, json("POST", { revision, include })),
  reject: (id: string, proposalId: string) => request<{ status: string }>(`/projects/${id}/proposals/${proposalId}/reject`, { method: "POST" }),
  history: (id: string) => request<{ history: HistoryEntry[] }>(`/projects/${id}/history`),
  historyEntry: (id: string, historyId: string) => request<HistoryEntry & { diff: Diff }>(`/projects/${id}/history/${historyId}`),
  revert: (id: string, historyId: string, revision: number, force = false, latestOnly = false) =>
    request<ProjectRecord & { history: HistoryEntry }>(`/projects/${id}/history/${historyId}/revert`, json("POST", { revision, force, latest_only: latestOnly })),
  activity: (id: string, signal?: AbortSignal) => request<{ activity: Activity[] }>(`/projects/${id}/activity`, { signal }),
  record: (id: string, entries: { action: string; summary: string }[]) =>
    request<{ recorded: number }>(`/projects/${id}/activity`, json("POST", { entries })),
  tool: <T,>(id: string, name: string, args: Record<string, unknown> = {}) => request<T>(`/projects/${id}/tools/${name}`, json("POST", { args })),
  agent: (id: string, body: { instruction: string; mode: "plan" | "analyze"; excerpts: Excerpt[]; scene_id?: string | null; event_id?: string | null }, signal?: AbortSignal) =>
    request<AgentResult>(`/projects/${id}/agent`, json("POST", body, { signal, deadline: 400000 })),
  build: (id: string, body: { target: "web" | "renpy"; configuration: "release" | "debug"; optimize_assets: boolean; validate_story: boolean; include_debug: boolean }) =>
    request<BuildResult>(`/projects/${id}/builds`, json("POST", body, { deadline: 120000 })),
  published: (buildId: string, signal?: AbortSignal) =>
    request<{ id: string; title: string; version: string; debug: boolean; created_at: string; project: Project }>(`/builds/${buildId}`, { signal }),
  downloadUrl: (path: string) => `${API_BASE}${API_PREFIX}${path}`,
  mcpToken: (id: string) => request<McpToken>(`/projects/${id}/mcp-token`),
  issueMcpToken: (id: string) => request<McpToken>(`/projects/${id}/mcp-token`, { method: "POST" }),
  revokeMcpToken: (id: string) => request<McpToken>(`/projects/${id}/mcp-token`, { method: "DELETE" }),
  /** Agents get a revocable token address, never the project link. */
  mcpUrl: (token: string) => `${API_BASE || window.location.origin}${API_PREFIX}/editor/mcp/${token}`,
};
