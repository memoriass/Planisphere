import { api } from "./api";

export type DirectoryImportJob = {
  id: string;
  source: string;
  parentId: number;
  parentPath: {id: number; version: number; visibility: string}[];
  visibility: "private" | "public";
  effectivePublic: boolean;
  rootFileCount: number;
  rootEffectivePublic: boolean;
  subfolderEffectivePublic: boolean;
  duplicatePolicy: "keep" | "skip";
  status: string;
  files: Record<string, number>;
  folders: Record<string, number>;
  bytes: number;
  ignoredFiles: number;
  skippedLinks: number;
  duplicateOwnerCount: number;
  duplicateEarlierCount: number;
  createdAt: string;
  updatedAt: string;
};

export type DirectoryImportItem = {
  cursor: number;
  path: string;
  size: number | null;
  sha256: string | null;
  duplicateOwner: boolean;
  duplicateEarlier: boolean;
  status: string;
  mediaId: number | null;
  attempts: number;
  error: string | null;
};

export type DirectoryImportFolder = {
  path: string;
  parentPath: string;
  name: string;
  depth: number;
  status: string;
  albumId: number | null;
  error: string | null;
};

export type DirectoryImportPage<T, Cursor> = {items: T[]; next: Cursor | null};
const root = "/admin/directory-imports";
const jobPath = (id: string) => `${root}/${encodeURIComponent(id)}`;

export const directoryImportApi = {
  list: () => api<{items: DirectoryImportJob[]}>(root),
  preview: (source: string, parentId: number, visibility: "private" | "public", duplicatePolicy: "keep" | "skip") =>
    api<DirectoryImportJob>(`${root}/preview`, "POST", {source, parentId, visibility, duplicatePolicy}),
  detail: (id: string) => api<DirectoryImportJob>(jobPath(id)),
  items: (id: string, after: number | null, failedOnly: boolean) => api<DirectoryImportPage<DirectoryImportItem, number>>(
    `${jobPath(id)}/items?limit=50${after !== null ? `&after=${after}` : ""}${failedOnly ? "&status=failed" : ""}`),
  folders: (id: string, after: string | null, failedOnly: boolean) => api<DirectoryImportPage<DirectoryImportFolder, string>>(
    `${jobPath(id)}/folders?limit=50${after !== null ? `&after=${encodeURIComponent(after)}` : ""}${failedOnly ? "&status=failed" : ""}`),
  confirm: (job: DirectoryImportJob) => api<DirectoryImportJob>(`${jobPath(job.id)}/confirm`, "POST",
    {confirm: true, visibility: job.visibility}),
  action: (id: string, action: "pause" | "resume" | "retry" | "cancel") =>
    api<DirectoryImportJob>(`${jobPath(id)}/${action}`, "POST", {confirm: true}),
  retryItem: (id: string, cursor: number) =>
    api<DirectoryImportJob>(`${jobPath(id)}/items/${cursor}/retry`, "POST", {confirm: true}),
};
