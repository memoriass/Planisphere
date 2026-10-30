import { api, type MediaDetails, type Photo } from "../services/api";

export function cursors(params: URLSearchParams, key: string) {
  return (params.get(key) || "0")
    .split(",")
    .map(Number)
    .filter((value) => Number.isInteger(value) && value >= 0);
}

export async function metadataQuery(scope: string, albumId: number | null,
  photoId: number | null, viewerPhoto: Photo | null) {
  const target = new URLSearchParams({ scope: "metadata" });
  if ((scope === "mine" || scope === "public") && albumId) target.set("album", String(albumId));
  if (photoId) {
    target.set("media", String(photoId));
    if (!target.has("album")) {
      const opened = viewerPhoto?.id === photoId ? viewerPhoto : null;
      if (opened?.albumId) target.set("album", String(opened.albumId));
      else {
        try {
          const details = await api<MediaDetails>(`/media/${photoId}/details?scope=public`);
          target.set("album", String(details.albumId));
        } catch { /* The workspace will show that the selected media cannot be resolved. */ }
      }
    }
  }
  return target.toString();
}
