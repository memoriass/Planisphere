import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, type Photo, type PhotoPage } from "../services/api";
import { appendBatch, archivedBefore, archiveWindow, batchState, cacheWindow, hasPending, photoIds, prependBatch, seekPage,
  type Batch, type FeedWindow, type PhotoFeedCache } from "./feedWindow";

export type { PhotoFeedCache } from "./feedWindow";

/** Retain a small reversible page window while the cursor history covers the loaded depth. */
export function usePhotoFeed(albumId: number, scope: "public" | "mine", viewerKey: string, initial: PhotoPage,
  cache: PhotoFeedCache, onError: (message: string) => void, updatedPhoto: Photo | null, pageSize: number,
  anchorId: number | null = null, anchorY = 0) {
  const key = `album:${viewerKey}:${albumId}:${pageSize}`;
  const [window, setWindow] = useState<FeedWindow>(() => {
    const saved = cache.get(key);
    const head: Batch = {...initial, before: null};
    if (!saved) return {batches: [head], history: [], startIndex: 0, baseHeights: [], baseWidth: 0,
      hasNewer: false, headIds: photoIds(initial.items)};
    if (saved.headIds !== photoIds(initial.items)) {
      archiveWindow(key, saved);
      return {batches: [head], history: [], startIndex: 0, baseHeights: [], baseWidth: 0,
        hasNewer: false, headIds: photoIds(initial.items)};
    }
    const batches = saved.batches[0]?.before === null && !saved.batches[0]?.after
      ? [head, ...saved.batches.slice(1)] : saved.batches;
    return {...saved, batches};
  });
  const [loadingMore, setLoadingMore] = useState(false);
  const [loadingPrevious, setLoadingPrevious] = useState(false);
  const [loadError, setLoadError] = useState("");
  const [previousError, setPreviousError] = useState("");
  const [loadingAnchor, setLoadingAnchor] = useState(false);
  const current = useRef(window);
  const busy = useRef(false);
  const alive = useRef(true);
  const generation = useRef(0);
  const pollIndex = useRef(0);
  const pollError = useRef("");
  current.current = window;
  const next = window.batches.at(-1)?.next ?? null;
  const previousAvailable = window.hasNewer;
  const pending = window.batches.some(hasPending);

  useEffect(() => {
    alive.current = true;
    return () => {alive.current = false; generation.current++;};
  }, []);
  useEffect(() => {cacheWindow(cache, key, window);}, [cache, key, window]);

  useEffect(() => {
    if (!updatedPhoto || updatedPhoto.albumId !== albumId) return;
    setWindow(previous => ({...previous, batches: previous.batches.map(batch => ({...batch,
      items: updatedPhoto.status === "trashed" ? batch.items.filter(photo => photo.id !== updatedPhoto.id)
        : batch.items.map(photo => photo.id === updatedPhoto.id ? {...photo, ...updatedPhoto} : photo)}))}));
  }, [updatedPhoto, albumId]);

  useEffect(() => {
    if (!anchorId || current.current.batches.some(batch => batch.items.some(photo => photo.id === anchorId))) return;
    const requestGeneration = ++generation.current;
    setLoadingAnchor(true);
    api<PhotoPage>(`/albums/${albumId}/media?scope=${scope}&limit=${pageSize}&before=${anchorId + 1}`)
      .then(page => {
        if (!alive.current || generation.current !== requestGeneration || !page.items.some(photo => photo.id === anchorId)) return;
        const archived = archivedBefore(key, anchorId, anchorY);
        const entry: FeedWindow = {batches: [{...page, before: anchorId + 1}], ...archived,
          baseHeights: [Math.max(0, anchorY)], baseWidth: 0, hasNewer: true,
          headIds: photoIds(initial.items)};
        current.current = entry;
        setWindow(entry);
      })
      .catch(reason => {if (alive.current && generation.current === requestGeneration) onError((reason as Error).message);})
      .finally(() => {if (alive.current && generation.current === requestGeneration) setLoadingAnchor(false);});
  }, [albumId, scope, pageSize, anchorId, anchorY, onError, key, initial, window.batches]);

  const checkpoint = useCallback((heights: number[], width: number) => {
    setWindow(previous => previous.baseWidth === width &&
      previous.baseHeights.length === heights.length &&
      previous.baseHeights.every((value, index) => value === heights[index])
      ? previous : {...previous, baseHeights: heights, baseWidth: width});
  }, []);

  const loadMore = useCallback(async () => {
    const before = current.current.batches.at(-1)?.next;
    if (!before || busy.current || !alive.current) return;
    busy.current = true; setLoadingMore(true); setLoadError("");
    const requestGeneration = generation.current;
    try {
      const page = await api<PhotoPage>(`/albums/${albumId}/media?scope=${scope}&limit=${pageSize}&before=${before}`);
      if (!alive.current || generation.current !== requestGeneration) return;
      const updated = appendBatch(current.current, {...page, before});
      current.current = updated; setWindow(updated);
    } catch (reason) {
      if (alive.current && generation.current === requestGeneration) setLoadError((reason as Error).message);
    } finally {
      busy.current = false;
      if (alive.current) setLoadingMore(false);
    }
  }, [albumId, scope, pageSize]);

  const loadPrevious = useCallback(async () => {
    const first = current.current.batches[0]?.items[0]?.id;
    if (!first || !current.current.hasNewer || busy.current || !alive.current) return;
    busy.current = true; setLoadingPrevious(true); setPreviousError("");
    const requestGeneration = generation.current;
    try {
      const page = await api<PhotoPage>(`/albums/${albumId}/media?scope=${scope}&limit=${pageSize}&after=${first}`);
      if (!alive.current || generation.current !== requestGeneration) return;
      if (!page.items.length) {setWindow(previous => ({...previous, hasNewer: false})); return;}
      const updated = prependBatch(current.current, {...page,
        next: page.items.at(-1)?.id ?? null, before: null, after: first});
      current.current = updated; setWindow(updated);
    } catch (reason) {
      if (alive.current && generation.current === requestGeneration) setPreviousError((reason as Error).message);
    } finally {
      busy.current = false;
      if (alive.current) setLoadingPrevious(false);
    }
  }, [albumId, scope, pageSize]);

  const seekPrevious = useCallback(async (top: number) => {
    if (!current.current.hasNewer || busy.current || !alive.current) return;
    busy.current = true; setLoadingPrevious(true); setPreviousError("");
    const requestGeneration = generation.current;
    try {
      let target = seekPage(current.current, top);
      let before = target ? target.page.firstId + 1 : null;
      let page = await api<PhotoPage>(`/albums/${albumId}/media?scope=${scope}&limit=${pageSize}${before ? `&before=${before}` : ""}`);
      if (!page.items.length && target) {
        target = null; before = null;
        page = await api<PhotoPage>(`/albums/${albumId}/media?scope=${scope}&limit=${pageSize}`);
      }
      if (!alive.current || generation.current !== requestGeneration) return;
      archiveWindow(key, current.current);
      const updated: FeedWindow = {batches: [{...page, before}], history: target?.history || [],
        startIndex: target?.startIndex || 0, baseHeights: target?.page.baseHeights || [],
        baseWidth: target?.page.baseWidth || 0, hasNewer: !!target,
        headIds: target ? current.current.headIds : photoIds(page.items)};
      current.current = updated; setWindow(updated);
    } catch (reason) {
      if (alive.current && generation.current === requestGeneration) setPreviousError((reason as Error).message);
    } finally {
      busy.current = false;
      if (alive.current) setLoadingPrevious(false);
    }
  }, [albumId, scope, pageSize, key]);

  useEffect(() => {
    if (!pending) return;
    let active = true, polling = false;
    const tick = globalThis.setInterval(async () => {
      if (document.hidden || polling) return;
      const targets = current.current.batches.filter(hasPending);
      if (!targets.length) return;
      polling = true;
      const selected = Array.from({length: Math.min(2, targets.length)}, (_, index) =>
        targets[(pollIndex.current + index) % targets.length]);
      pollIndex.current = (pollIndex.current + selected.length) % targets.length;
      const results = await Promise.allSettled(selected.map(async batch => {
        const page = await api<PhotoPage>(`/albums/${albumId}/media?scope=${scope}&limit=${pageSize}${batch.after ? `&after=${batch.after}` : batch.before ? `&before=${batch.before}` : ""}`);
        return {...page, next: batch.after ? page.items.at(-1)?.id ?? batch.next : page.next,
          before: batch.before, after: batch.after};
      }));
      if (active && alive.current) {
        const updates = results.filter(result => result.status === "fulfilled")
          .map(result => result.value);
        if (updates.length) setWindow(previous => {
          const head = updates.find(batch => batch.before === null && !batch.after);
          if (head && previous.batches[0]?.before === null && !previous.batches[0]?.after &&
            photoIds(head.items) !== photoIds(previous.batches[0].items)) {
            archiveWindow(key, previous);
            return {batches: [head], history: [], startIndex: 0, baseHeights: [], baseWidth: 0,
              hasNewer: false, headIds: photoIds(head.items)};
          }
          const batches = previous.batches.map(batch => {
            const updated = updates.find(candidate => candidate.before === batch.before && candidate.after === batch.after);
            return updated && batchState(updated) !== batchState(batch) ? updated : batch;
          });
          return batches.some((batch, index) => batch !== previous.batches[index]) ? {...previous, batches} : previous;
        });
        const failed = results.find(result => result.status === "rejected");
        if (failed) {
          const message = String((failed as PromiseRejectedResult).reason);
          if (message !== pollError.current) {pollError.current = message; onError(message);}
        } else pollError.current = "";
      }
      polling = false;
    }, 5000);
    return () => {active = false; clearInterval(tick);};
  }, [albumId, scope, pending, onError, pageSize, key]);

  const items = useMemo(() => {
    const seen = new Set<number>();
    return window.batches.flatMap(batch => batch.items).filter(photo => {
      if (seen.has(photo.id)) return false;
      seen.add(photo.id); return true;
    });
  }, [window.batches]);
  return {items, next, hasPending: pending, loadingMore, loadError, loadMore,
    previousAvailable, loadingPrevious, previousError, loadPrevious, seekPrevious, loadingAnchor,
    startIndex: window.startIndex, baseHeights: window.baseHeights, baseWidth: window.baseWidth, checkpoint};
}
