import { api } from "./api";

export type BackgroundRemovalStatus = {available: boolean; model?: string | null; reason?: string | null};
export type BackgroundRemovalJob = {id: string; status: "queued" | "processing" | "ready" | "failed" | "expired"; error?: string | null; expiresAt?: string | null; savedMediaId?: number | null};
const root = "/background-removal";
const jobPath = (id: string) => `${root}/jobs/${encodeURIComponent(id)}`;
export const backgroundRemovalApi = {
  status: () => api<BackgroundRemovalStatus>(`${root}/status`),
  start: (mediaId: number) => api<{jobId: string; status: string}>(`/media/${mediaId}/background-removal`, "POST", {confirm: true}),
  recent: (mediaId: number) => api<{items: BackgroundRemovalJob[]}>(`/media/${mediaId}/background-removal/jobs`),
  job: (id: string) => api<BackgroundRemovalJob>(jobPath(id)),
  save: (id: string, albumId: number) => api<{mediaId: number}>(`${jobPath(id)}/save`, "POST", {albumId, confirm: true}),
  preview: (id: string) => `/api/gallery${jobPath(id)}/preview`,
  download: (id: string) => `/api/gallery${jobPath(id)}/download`,
};
