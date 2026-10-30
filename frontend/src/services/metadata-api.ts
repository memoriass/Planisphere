export type MetadataProviderName = "filename" | "vision" | "danbooru" | "saucenao";
export type RemoteProviderName = Exclude<MetadataProviderName, "filename">;

export type MetadataProviderStatus = {
  provider: MetadataProviderName;
  version: number;
  enabled: boolean;
  state: "ready" | "disabled" | "unconfigured" | "cooldown" | "paused";
  authPaused?: boolean;
  reason?: string | null;
  baseUrl: string | null;
  model: string | null;
  apiKeyConfigured: boolean;
  minimumIntervalSeconds: number;
  randomExtraSeconds: number;
  shortWindowBudget: number;
  dailyBudget: number;
  timeoutSeconds: number;
  maxRetries: number;
  cooldownSeconds: number;
  allowedAlbumIds: number[];
  allowedUserIds: number[];
  localWindowUsed: number;
  localDailyUsed: number;
  nextAllowedAt: string | null;
  remoteRemaining: number | null;
  diagnostic?: {checkedAt: string | null; connection: string; capability: string; detail: string | null};
};

export type MetadataPreview = {
  previewId: string;
  expiresAt: string;
  mediaIds: number[];
  excluded: { mediaId: number; reason: string }[];
  transmissions: { provider: MetadataProviderName; destination: string; dataCategories: string[]; mediaCount: number }[];
  counts: { selected: number; eligible: number };
};

export type MetadataJob = {
  id: string;
  status: "queued" | "running" | "ready" | "partial" | "failed" | "cancelled";
  providers: MetadataProviderName[];
  mediaIds: number[];
  total: number;
  completed: number;
  failed: number;
  error: string | null;
  nextAllowedAt: string | null;
  createdAt: string;
  updatedAt: string;
};

export type MetadataCandidate = {
  id: string;
  provider: MetadataProviderName;
  matchedBy: "filename" | "md5" | "image" | "vision";
  score: number | null;
  title: string | null;
  creatorName: string | null;
  sourceProvider: string | null;
  sourceId: string | null;
  sourceUrl: string | null;
  tags: { name: string; category: string | null }[];
  fieldProvenance: Record<string, {provider: string; matchedBy: string}>;
  retrievedAt: string;
  status: string;
  mediaName?: string;
  current?: {title?: string | null; creatorName?: string | null; sourceProvider?: string | null; sourceId?: string | null; sourceUrl?: string | null; metadataVersion?: number};
};

export type MetadataAlbumScope = {albumId: number; includeDescendants: boolean};
export type MetadataSchedule = {
  mode: "anytime" | "daily" | "weekly";
  timezone: string;
  start: string | null;
  end: string | null;
  weekdays: number[];
};
export type MetadataAutomationDraft = {
  scope: {albums: MetadataAlbumScope[]};
  providers: MetadataProviderName[];
  processNewUploads: boolean;
  autoApply: {filenameFields: boolean; exactMd5Source: boolean; visionTags: boolean};
  schedule: MetadataSchedule;
  readyDelaySeconds: number;
  readyJitterSeconds: number;
  reviewMode: "all_manual" | "rules_auto";
};

export type MetadataAutomation = {
  version: number;
  enabled: boolean;
  paused: boolean;
  activeVersion: number | null;
  needsConfirmation: boolean;
  draft: MetadataAutomationDraft;
  active: (MetadataAutomationDraft & {providerConsentRevisions: Record<string, number>; activatedAt: string}) | null;
  summary: {queued: number; running: number; review: number; failed: number; empty: number; ready: number; backfillStatus: string | null};
  runtime?: {timezone: string; nextWindowAt: string | null; nextRunAt: string | null; waitingReason: string | null};
};

export type MetadataActivationPreview = {
  previewId: string;
  expiresAt: string;
  scope: MetadataAutomationDraft["scope"];
  transmissions: {provider: MetadataProviderName; destination: string; dataCategories: string[]}[];
  automaticWrites: string[];
  newUploads: boolean;
};

export type MetadataBackfillPreview = Omit<MetadataActivationPreview, "newUploads"> & {
  matchedCount: number;
  readyCount: number;
  snapshotMaxMediaId: number;
};

export type MetadataBackfill = {
  id: string;
  status: "queued" | "running" | "draining" | "paused" | "ready" | "failed" | "cancelled" | "completed";
  cursor: number;
  total: number;
  queued: number;
  completed: number;
  failed: number;
  empty: number;
};

export type MetadataActivity = {
  id: string;
  mediaId: number;
  jobId: string;
  provider: MetadataProviderName;
  status: string;
  error: string | null;
  candidateCount: number;
  createdAt: string;
  mediaName?: string;
  matchedBy?: string;
  fieldProvenance?: Record<string, {provider: string; matchedBy: string}>;
  current?: MetadataCandidate["current"];
};

export type MetadataReviewAction = {mediaId: number; candidateId: string; decision: "accept" | "reject"; version: number; fields?: string[]};
export type MetadataReviewResult = {candidateId: string; status: "applied" | "rejected" | "no_change" | "failed"; appliedFields?: string[]; skippedFields?: string[]; error?: string};
