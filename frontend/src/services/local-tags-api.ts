import type { MetadataAlbumScope, MetadataSchedule } from "./metadata-api";

export type LocalTagDraft = {
  scope: {albums: MetadataAlbumScope[]};
  generalThreshold: number;
  characterThreshold: number;
  maxTags: number;
  reviewMode: "all_manual" | "auto_general";
  processNewUploads: boolean;
  schedule: MetadataSchedule;
  readyDelaySeconds: number;
  readyJitterSeconds: number;
};

export type LocalTagPolicy = {
  version: number;
  enabled: boolean;
  paused: boolean;
  activeVersion: number | null;
  needsConfirmation: boolean;
  draft: LocalTagDraft;
  active: LocalTagDraft | null;
  model: {id: string; sourceUrl: string; license: string; revision: string; release: string;
    device: string; status: "ready" | "unavailable"; error: string | null; modelSha256: string; labelsSha256: string};
  runtime: {timezone: string; nextWindowAt: string | null; nextRunAt: string | null; waitingReason: string | null};
  summary: {queued: number; running: number; review: number; failed: number; ready: number};
};

export type LocalTagPreview = {previewId: string; expiresAt: string; scope: LocalTagDraft["scope"];
  automaticWrites: string[]; newUploads: boolean; modelRevision: string};
export type LocalTagBackfillPreview = {previewId: string; expiresAt: string; readyCount: number;
  snapshotMaxMediaId: number; scope: LocalTagDraft["scope"]; modelRevision: string};
export type LocalTagBackfill = {id: string; status: string; total: number; queued: number;
  completed: number; failed: number; cursor: number};
export type LocalTagTask = {id: string; mediaId: number; mediaName: string; status: string;
  error: string | null; candidateCount: number; createdAt: string; modelRevision: string; durationMs: number | null};
export type LocalTagCandidate = {id: number; name: string; category: "general" | "character";
  score: number; modelRevision: string; status: string};
export type LocalTagMedia = {mediaId: number; tags: {tagId: number; name: string; categoryName: string}[];
  tasks: {id: string; status: string; error: string | null; modelRevision: string; durationMs: number | null}[];
  candidates: LocalTagCandidate[]};
