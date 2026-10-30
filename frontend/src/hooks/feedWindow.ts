import type { Photo, PhotoPage } from "../services/api";

export const MAX_FEED_BATCHES = 12;
export const MAX_FEED_CACHE_KEYS = 4;
const MAX_CURSOR_HISTORY = 4096;
const MAX_ARCHIVED_FEEDS = 12;

export type Batch = PhotoPage & {before: number | null; after?: number};
export type FeedWindow = {
  batches: Batch[];
  history: CursorPage[];
  startIndex: number;
  baseHeights: number[];
  baseWidth: number;
  hasNewer: boolean;
  headIds: string;
};
export type PhotoFeedCache = Map<string, FeedWindow>;
type CursorPage = {before: number | null; after?: number; count: number; firstId: number; lastId: number;
  baseHeights: number[]; baseWidth: number};
const archived = new Map<string, CursorPage[]>();

export const photoIds = (items: Photo[]) => items.map(photo => photo.id).join(",");
export const hasPending = (batch: Batch) => batch.items.some(photo =>
  photo.status === "pending" || photo.status === "processing");
export const batchState = (batch: Batch) => batch.items.map(photo =>
  `${photo.id}:${photo.status}:${photo.thumbnail || ""}:${photo.preview || ""}`).join("|");

export function cacheWindow(cache: PhotoFeedCache, key: string, entry: FeedWindow) {
  cache.delete(key);
  cache.set(key, entry);
  while (cache.size > MAX_FEED_CACHE_KEYS) {
    const oldest = cache.entries().next().value as [string, FeedWindow];
    archiveWindow(oldest[0], oldest[1]);
    cache.delete(oldest[0]);
  }
}

export function archiveWindow(key: string, entry: FeedWindow) {
  const pages = [...entry.history, ...entry.batches.map(batch => ({
    before: batch.before, after: batch.after, count: batch.items.length,
    firstId: batch.items[0]?.id || 0, lastId: batch.items.at(-1)?.id || 0,
    baseHeights: [], baseWidth: 0,
  }))].slice(-MAX_CURSOR_HISTORY);
  const previous = archived.get(key);
  archived.delete(key);
  archived.set(key, previous && previous.length > pages.length ? previous : pages);
  while (archived.size > MAX_ARCHIVED_FEEDS) archived.delete(archived.keys().next().value!);
}

export function archivedBefore(key: string, anchorId: number, anchorY: number): Pick<FeedWindow, "history" | "startIndex"> {
  const pages = archived.get(key) || [];
  const index = pages.findIndex(page => anchorId >= Math.min(page.firstId, page.lastId) &&
    anchorId <= Math.max(page.firstId, page.lastId));
  if (index < 0) return {history: [], startIndex: 0};
  const history = pages.slice(0, index).map((page, position) => ({...page,
    baseHeights: page.baseHeights.length ? page.baseHeights : [Math.max(0, anchorY * position / Math.max(1, index))],
    baseWidth: page.baseWidth}));
  return {history, startIndex: history.reduce((count, page) => count + page.count, 0)};
}

export function clearFeedArchives() {archived.clear();}

export function seekPage(window: FeedWindow, top: number) {
  if (top <= 0) return null;
  let index = -1;
  window.history.forEach((page, position) => {
    if (page.firstId && page.baseHeights.length && Math.min(...page.baseHeights) <= top) index = position;
  });
  if (index < 0) return null;
  const page = window.history[index];
  const startIndex = Math.max(0, window.startIndex -
    window.history.slice(index).reduce((count, item) => count + item.count, 0));
  return startIndex ? {page, startIndex, history: window.history.slice(0, index)} : null;
}

export function appendBatch(window: FeedWindow, batch: Batch): FeedWindow {
  const batches = [...window.batches, batch];
  const history = [...window.history];
  let startIndex = window.startIndex;
  if (batches.length > MAX_FEED_BATCHES) {
    const removed = batches.shift()!;
    history.push({before: removed.before, after: removed.after, count: removed.items.length,
      firstId: removed.items[0]?.id || 0, lastId: removed.items.at(-1)?.id || 0,
      baseHeights: window.baseHeights, baseWidth: window.baseWidth});
    startIndex += removed.items.length;
    if (history.length > MAX_CURSOR_HISTORY) history.shift();
  }
  return {...window, batches, history, startIndex, hasNewer: window.hasNewer || history.length > 0};
}

export function prependBatch(window: FeedWindow, batch: Batch): FeedWindow {
  const batches = [batch, ...window.batches];
  if (batches.length > MAX_FEED_BATCHES) batches.pop();
  const previous = window.history.at(-1);
  const columns = Math.max(1, window.baseHeights.length);
  const cardWidth = window.baseWidth ? window.baseWidth / columns : 250;
  const estimated = batch.items.reduce((total, photo) => total +
    cardWidth * (photo.width > 0 && photo.height > 0 ? photo.height / photo.width : 1), 0) / columns;
  const reachedHead = batch.previous == null;
  return {...window, batches, history: reachedHead ? [] : window.history.slice(0, -1),
    startIndex: reachedHead ? 0 : Math.max(0, window.startIndex - batch.items.length),
    baseHeights: reachedHead ? Array<number>(columns).fill(0)
      : previous?.baseHeights || window.baseHeights.map(value => Math.max(0, value - estimated)),
    baseWidth: previous?.baseWidth || window.baseWidth, hasNewer: batch.previous != null};
}
