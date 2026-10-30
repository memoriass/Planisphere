import { t, tf } from "../locales/i18n";
export type User = { id: number; name: string; admin: boolean };
export type UploadFormat = "JPEG" | "PNG" | "WEBP" | "GIF" | "AVIF";
export const baseUploadFormats: UploadFormat[] = ["JPEG", "PNG", "WEBP", "GIF"];
export const uploadMimeByFormat: Record<UploadFormat, string> = {
  JPEG: "image/jpeg", PNG: "image/png", WEBP: "image/webp", GIF: "image/gif", AVIF: "image/avif",
};

export type Album = {
  id: number;
  name: string;
  parentId: number | null;
  visibility: string;
  version: number;
  childCount: number;
  photoCount: number;
  cover?: string | null;
  createdAt?: string;
};

export type Ancestor = {
  id: number;
  name: string;
  parent_id: number | null;
  visibility: string;
  version: number;
};

export type AlbumPage = {
  items: Album[];
  next: number | null;
  path: Ancestor[];
  canEdit: boolean;
  effectivePublic: boolean;
};

export type Photo = {
  id: number;
  albumId: number;
  albumName?: string;
  albumPath?: string;
  ownerName?: string;
  tags?: string[];
  mime?: string;
  name: string;
  createdAt?: string;
  displayTitle?: string;
  uploadOwner?: { id: number; name: string };
  canEdit?: boolean;
  title?: string | null;
  creatorName?: string | null;
  sourceProvider?: "pixiv" | "url" | "other" | null;
  sourceId?: string | null;
  sourceUrl?: string | null;
  pageIndex?: number | null;
  sourcePublishedAt?: string | null;
  metadataVersion?: number;
  metadataStatus?: "unparsed" | "parsed" | "ambiguous" | "reviewed";
  metadataOrigin?: "filename" | "sidecar" | "manual" | "fallback";
  hasAlpha?: boolean | null;
  alphaState?: "unprocessed" | "known" | "unknown" | "failed";
  alphaError?: string | null;
  animated?: boolean | null;
  animationStatus?: "none" | "ready" | "static_only";
  animationReason?: string | null;
  animationPreview?: string | null;
  width: number;
  height: number;
  status: string;
  error: string | null;
  thumbnail: string | null;
  preview: string | null;
  original: string;
};

export type PhotoPage = { items: Photo[]; next: number | null; previous?: number | null };

export type SiteAppearance = { color: string; image: string | null };

export type TransparencyValues = {
  mode: "checker" | "light" | "dark" | "custom";
  color: string;
  checkerLight: string;
  checkerDark: string;
  size: number;
  thumbnails: boolean;
};
export type TransparencySettings = { version: number; values: TransparencyValues };
export type TransparencyPreference = TransparencySettings & { source: "user" | "site" };

export type HomepageSettings = {
  headline: string;
  primaryLabel: string;
  primaryAction: "upload" | "explore" | "public";
  secondaryLabel: string;
  secondaryAction: "upload" | "explore" | "public";
  sourceAlbumId: number | null;
  includeDescendants: boolean;
  photoCount: number;
  speedPixelsPerSecond: number;
  autoplay: boolean;
};

export type ProxySettings = {
  externalBaseUrl: string | null;
  allowedHosts: string[];
  trustedProxyCidrs: string[];
  forwardedFor: "ignore" | "one";
  forwardedProto: "ignore" | "one";
  forwardedHost: "ignore" | "one";
  requireHttps: boolean;
  secureCookie: boolean;
};

export type ProxyDiagnostics = {
  currentHost: string;
  scheme: string;
  remoteAddress: string;
  tcpPeer?: string;
  trustedProxy?: boolean;
  secureCookieEffective: boolean;
  applicationUploadRequestLimitBytes?: number;
  externalProxyStatus?: "not_detected";
  transportValuesSource?: "generated_snippet_example";
  maxUploadBytesTransport: number;
  clientBodyTimeoutSeconds?: number;
  proxyReadTimeoutSeconds?: number;
};

export type ProxySettingsSection = SettingsSection<ProxySettings> & {
  diagnostics: ProxyDiagnostics;
  effectiveValues?: ProxySettings;
};
export type ProxySnippets = { nginx: string; openresty: string; environment: string };

export type UploadSettings = {
  enabled: boolean;
  allowedFormats: UploadFormat[];
  maxPixels: number;
  thumbnailEdge: number;
  previewEdge: number;
  webpQuality: number;
  defaultVisibility: "private" | "public";
  listPageSize: number;
  maxBatchFiles?: number;
  maxBatchBytes?: number;
};

export type BrandingSettings = {
  defaultLocale: string;
  timeZone: string;
  overlayOpacity: number;
  logo: string | null;
  favicon: string | null;
};

export type EmailSettings = {
  enabled: boolean;
  host: string | null;
  port: number;
  security: "none" | "starttls" | "ssl";
  username: string | null;
  fromName: string;
  fromEmail: string | null;
  contactEmail: string | null;
  timeoutSeconds: number;
};

export type EmailSettingsSection = SettingsSection<EmailSettings> & { hasPassword: boolean };

export type SettingsSection<T> = {
  version: number;
  values: T;
  fieldState: Record<keyof T, { source: "database" | "environment"; effective: "immediate" | "restart" | "new_variants" | "new_albums" }>;
};

export type AlphaBackfillCapabilities = {version: number; subtree: boolean; cursor: boolean; resume: boolean; explicitUnknownRetry: boolean};
export type SiteInfo = {
  name: string;
  description: string;
  siteContent?: {
    keywords: string;
    filingNumber: string;
    footerLink: { label: string; url: string } | null;
    announcement: { html: string } | null;
  };
  registrationMode: "closed" | "invite" | "open";
  maxUploadBytes: number;
  appearance: SiteAppearance;
  homepage?: HomepageSettings;
  upload?: UploadSettings;
  uploadCapabilities?: { formats: UploadFormat[]; animationPreview?: { format: string; maxFrames: number; maxDurationSeconds: number; maxDecodedPixels: number } };
  branding?: BrandingSettings;
  transparency?: TransparencyValues;
  alphaBackfillCapabilities?: AlphaBackfillCapabilities;
};

export type SessionInfo = {
  user: User | null;
  csrf: string;
  needsSetup?: boolean;
};

export type BootstrapCheck = { status: string; message?: string };
export type BootstrapStatus = {
  needsSetup: boolean;
  authorizationRequired: boolean;
  database: BootstrapCheck;
  storage: BootstrapCheck;
  model: BootstrapCheck;
};
export type ResourceCheck = BootstrapCheck & { path?: string; freeBytes?: number };
export type QueueHealthItem = {
  id: string; status: string; activeGroups: string[]; heartbeatAt: string | null;
  pendingCount: number; oldestPendingAt: string | null; oldestPendingAgeSeconds: number | null;
  failedCount: number; lastSuccessfulAt: string | null; successSource: string; restartQueue: string;
};
export type QueueHealth = {heartbeatExpirySeconds: number;
  groups: {id: string; queues: string[]; status: string; heartbeatAt: string | null}[]; items: QueueHealthItem[]}
  | {status: "unavailable"; errorType?: string};
export type AdminResourcesStatus = {
  database: ResourceCheck;
  web: ResourceCheck;
  worker: ResourceCheck;
  storage: ResourceCheck;
  model: ResourceCheck;
  instance: ResourceCheck;
  directories: Record<string, ResourceCheck>;
  queues?: QueueHealth;
};

export type MeInfo = {
  user: User;
  usedBytes: number;
  quotaBytes: number | null;
  photoCount: number;
  albumCount: number;
};

export type MediaDetails = Omit<Photo, "albumPath"> & {
  id: number;
  name: string;
  width: number;
  height: number;
  sizeBytes: number;
  mime: string;
  createdAt: string;
  albumId: number;
  ownerName: string;
  albumPath: { id: number; name: string }[];
  source: string | null;
  tags: string[];
  tagIds?: number[];
};

export type AdminSettings = {
  name: string;
  description: string;
  registrationMode: "closed" | "invite" | "open";
  defaultQuotaBytes: number | null;
  maxUploadBytes: number;
};

export type SiteContentValues = {
  keywords: string;
  filingNumber: string;
  footerLinkLabel: string;
  footerLinkUrl: string;
  announcementEnabled: boolean;
  announcementMarkdown: string;
};

export type SiteContentSettings = SettingsSection<SiteContentValues> & { previewHtml: string };

export type AdminUser = {
  id: number;
  name: string;
  admin: boolean;
  enabled: boolean;
  usedBytes: number;
  quotaBytes: number | null;
  quotaInherited: boolean;
  quotaOverrideBytes: number | null;
  groupId: number;
  storageLocationId: number | null;
};

export type UploadRateLimits = { minute: number | null; hour: number | null; day: number | null; week: number | null; month: number | null };
export type GroupValues = {
  name: string; quotaMode: "inherit" | "fixed" | "unlimited"; quotaBytes: number | null;
  maxUploadBytes: number | null; maxConcurrentUploads: number | null;
  uploadRateLimits: UploadRateLimits;
  allowedFormats: UploadFormat[];
  storageLocationIds: number[]; defaultStorageLocationId: number | null;
};
export type UploadGroup = { id: number; version: number; values: GroupValues; fieldState: Record<keyof GroupValues, { source: string; effective: string }> };
export type GroupSettings = { version: number; defaultGroupId: number; guestGroupId: number; groups: UploadGroup[] };

export type UploadPreferencesValues = {
  defaultAlbumId: number | null; defaultStorageLocationId: number | null;
  defaultVisibility: "private" | "public" | null;
  pasteMode: "wait" | "direct"; clearPreviewAfterUpload: boolean;
};
export type UploadPreferences = {
  version: number; values: UploadPreferencesValues;
  effective: { defaultAlbumId: number | null; defaultStorageLocationId: number; defaultVisibility: "private" | "public" };
  invalidFields: string[];
  availableStorageLocations: { id: number; name: string; kind: "local" | "s3" }[];
  effectiveUploadLimits: {
    groupId: number; groupName: string; maxUploadBytes: number;
    allowedFormats: GroupValues["allowedFormats"];
    quotaBytes: number | null; usedBytes: number;
    maxConcurrentUploads: number | null; uploadRateLimits: UploadRateLimits;
  };
  fieldState: Record<keyof UploadPreferencesValues, { source: string; effective: string }>;
};

export type StorageLocation = {
  id: number; version: number; name: string; kind: "local" | "s3"; enabled: boolean;
  description: string; capacityBytes: number | null; mediaCount: number; usedBytes: number;
  endpointUrl: string | null; region: string | null; bucket: string | null; prefix: string | null;
  accessKey: string | null; hasSecret: boolean; lastTestedAt: string | null;
};

export type StorageLocationImpact = {
  id: number; version: number; mediaCount: number; usedBytes: number;
  groupIds: number[]; groupDefaultIds: number[]; userOverrideCount: number;
  userPreferenceCount: number; isSiteDefault: boolean; canDelete: boolean;
};

export type StorageSettings = {
  version: number; defaultLocationId: number;
  fieldState: { defaultLocationId: { source: string; effective: string } };
  locations: StorageLocation[];
};

export type AdminUserPage = {
  items: AdminUser[];
  next: number | null;
};

let csrf = "";

export class ApiError extends Error {
  constructor(message: string, public status: number, public fields: Record<string, string> = {}, public body: Record<string, unknown> = {}) {
    super(message);
    this.name = "ApiError";
  }
}

/** V1 compatibility only; filename parsing belongs to the server. */
export function photoTitle(photo: Photo) { return photo.displayTitle || photo.name; }

export async function api<T>(
  path: string,
  method = "GET",
  data?: unknown,
  signal?: AbortSignal,
  extraHeaders?: Record<string, string>,
): Promise<T> {
  const form = data instanceof FormData;
  const response = await fetch("/api/gallery" + path, {
    method,
    signal,
    credentials: "same-origin",
    cache: "no-store",
    headers:
      method === "GET"
        ? {}
        : {
            "X-CSRF-Token": csrf,
            ...(!form ? { "Content-Type": "application/json" } : {}),
            ...extraHeaders,
          },
    body: data === undefined ? undefined : form ? data : JSON.stringify(data),
  });
  // Proxies may return HTML or an empty body on 413/502. Preserve the HTTP
  // status and structured JSON errors (including duplicate-upload candidates).
  const body = await response.json().catch(error => {
    if (error?.name === "AbortError") throw error;
    if (response.ok) throw new ApiError(t("服务响应格式异常，请稍后重试。"), response.status);
    return null;
  });
  if (!response.ok)
    throw new ApiError(
      response.status >= 500
        ? t("服务暂时无法完成请求，请稍后重试。")
        : typeof body?.error === "string" ? t(body.error) : tf("请求失败 ({0})", response.status),
      response.status,
      body?.fields,
      body,
    );
  if (body && typeof body === "object" && body.csrf) csrf = body.csrf;
  return body;
}

export async function apiBlob(path: string, data: FormData): Promise<Blob> {
  const response = await fetch("/api/gallery" + path, {
    method: "POST", credentials: "same-origin", cache: "no-store",
    headers: { "X-CSRF-Token": csrf }, body: data,
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({})) as { error?: string };
    throw new ApiError(typeof body.error === "string" ? t(body.error) : tf("请求失败 ({0})", response.status), response.status);
  }
  return response.blob();
}

export function albumsUrl(
  parent: number | null,
  scope: string,
  after: number | null = null,
  limit = 24,
) {
  return `/albums?scope=${scope}&limit=${limit}${parent ? `&parent=${parent}` : ""}${after ? `&after=${after}` : ""}`;
}

export function formatBytes(bytes: number | null | undefined): string {
  if (bytes === null || bytes === undefined) return t("不限容量");
  if (bytes === 0) return "0 B";
  const units = ["B", "KiB", "MiB", "GiB", "TiB"];
  let num = bytes;
  let idx = 0;
  while (num >= 1024 && idx < units.length - 1) {
    num /= 1024;
    idx++;
  }
  return `${num.toFixed(idx === 0 ? 0 : 1)} ${units[idx]}`;
}
