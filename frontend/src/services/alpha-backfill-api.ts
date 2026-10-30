import { api } from "./api";

export type AlphaScopeCounts = {known: number; unprocessed: number; unknown: number; failed: number};
export type AlphaPreview = {
  previewId: string; expiresAt: string; mediaCount: number; mediaIds: number[]; remainingUnknown: number;
  nextAfter?: number | null; scopeCounts?: AlphaScopeCounts; albumId?: number | null; mediaId?: number | null;
  after?: number | null; includeUnknown?: boolean; includeFailed?: boolean;
};
export type AlphaJob = {
  id: string; status: string; total: number; completed: number; failed: number; pending: number; createdAt: string;
  unknown?: number; cancelled?: number; albumId?: number | null; mediaId?: number | null;
  after?: number | null; nextAfter?: number | null; batchLimit?: number;
  includeUnknown?: boolean; includeFailed?: boolean; scopeCountsAtPreview?: AlphaScopeCounts | null;
  errors?: {mediaId: number; message: string | null}[];
};
export type AlphaItem = {mediaId: number; status: string; error: string | null};
export type AlphaPreviewRequest = {limit: number; albumId?: number; mediaId?: number; after?: number;
  includeUnknown?: boolean; includeFailed?: boolean};
const root = "/me/alpha-backfill";
const jobPath = (id: string) => `${root}/jobs/${encodeURIComponent(id)}`;

export const alphaBackfillApi = {
  preview: (request: AlphaPreviewRequest) => api<AlphaPreview>(`${root}/preview`, "POST", request),
  confirm: (previewId: string) => api<AlphaJob & {jobId: string}>(root, "POST", {previewId, confirm: true}),
  jobs: (after: string | null = null) => api<{items: AlphaJob[]; next: string | null}>(`${root}/jobs?limit=10${after ? `&after=${encodeURIComponent(after)}` : ""}`),
  detail: (id: string) => api<AlphaJob>(jobPath(id)),
  items: (id: string, after: number | null, status: "" | "unknown" | "failed") =>
    api<{items: AlphaItem[]; next: number | null}>(`${jobPath(id)}/items?limit=50${after !== null ? `&after=${after}` : ""}${status ? `&status=${status}` : ""}`),
  action: (id: string, action: "cancel" | "resume") =>
    api<AlphaJob>(`${jobPath(id)}/${action}`, "POST", {confirm: true}),
};
