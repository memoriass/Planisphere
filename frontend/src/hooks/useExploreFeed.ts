import {useCallback, useEffect, useMemo, useRef, useState} from "react";
import {api, type Photo, type PhotoPage} from "../services/api";
import {appendBatch, archivedBefore, archiveWindow, cacheWindow, photoIds, prependBatch, seekPage,
  type FeedWindow, type PhotoFeedCache} from "./feedWindow";

const emptyWindow = (): FeedWindow => ({batches: [], history: [], startIndex: 0, baseHeights: [], baseWidth: 0,
  hasNewer: false, headIds: ""});

export function useExploreFeed(query = "", updatedPhoto: Photo | null = null, pageSize = 48,
  cache?: PhotoFeedCache, viewerKey = "guest", anchorId: number | null = null, anchorY = 0) {
  const requestKey = `${viewerKey}:explore:${pageSize}:${query}`;
  const [loadedKey, setLoadedKey] = useState(requestKey);
  const [feedWindow, setFeedWindow] = useState<FeedWindow>(() => cache?.get(requestKey) || emptyWindow());
  const [loading, setLoading] = useState(!cache?.has(requestKey));
  const [loadingMore, setLoadingMore] = useState(false);
  const [loadingPrevious, setLoadingPrevious] = useState(false);
  const [loadingAnchor, setLoadingAnchor] = useState(false);
  const [loadError, setLoadError] = useState("");
  const [previousError, setPreviousError] = useState("");
  const busy = useRef(false);
  const generation = useRef(0);
  const current = useRef(feedWindow);
  current.current = feedWindow;

  useEffect(() => {
    if (loadedKey === requestKey && cache) cacheWindow(cache, requestKey, feedWindow);
  }, [loadedKey, requestKey, cache, feedWindow]);
  useEffect(() => {
    if (!updatedPhoto) return;
    setFeedWindow(previous => ({...previous, batches: previous.batches.map(batch => ({...batch,
      items: updatedPhoto.status === "trashed" ? batch.items.filter(photo => photo.id !== updatedPhoto.id)
        : batch.items.map(photo => photo.id === updatedPhoto.id ? {...photo, ...updatedPhoto} : photo)}))}));
  }, [updatedPhoto]);

  const loadInitial = useCallback(async (refresh = false) => {
    const requestGeneration = ++generation.current;
    const saved = !refresh ? cache?.get(requestKey) : null;
    setLoadedKey(requestKey);
    busy.current = true;
    setLoading(true);
    setLoadingMore(false); setLoadError(""); setPreviousError("");
    if (saved) {current.current = saved; setFeedWindow(saved);}
    else {const empty = emptyWindow(); current.current = empty; setFeedWindow(empty);}
    try {
      const page = await api<PhotoPage>(`/explore?limit=${pageSize}&${query}`);
      if (requestGeneration !== generation.current) return;
      const existing = current.current;
      const headIds = photoIds(page.items);
      let updated: FeedWindow;
      if (existing.headIds && existing.headIds !== headIds) {
        archiveWindow(requestKey, existing);
        updated = {...emptyWindow(), batches: [{...page, before: null}], headIds};
      } else if (existing.batches.length && (existing.batches[0].before !== null || existing.batches[0].after)) {
        updated = {...existing, headIds};
      } else {
        updated = {...existing, batches: [{...page, before: null}, ...existing.batches.slice(1)], headIds};
      }
      current.current = updated; setFeedWindow(updated);
    } catch (reason) {
      if (requestGeneration === generation.current) setLoadError((reason as Error).message);
    } finally {
      if (requestGeneration === generation.current) {setLoading(false); busy.current = false;}
    }
  }, [query, pageSize, requestKey, cache]);

  useEffect(() => {
    void loadInitial();
    return () => {generation.current++;};
  }, [loadInitial]);

  useEffect(() => {
    if (!anchorId || loading || busy.current ||
      current.current.batches.some(batch => batch.items.some(photo => photo.id === anchorId))) return;
    const requestGeneration = ++generation.current;
    setLoadingAnchor(true);
    const order = new URLSearchParams(query).get("order");
    const before = order === "oldest" ? anchorId - 1 : anchorId + 1;
    api<PhotoPage>(`/explore?limit=${pageSize}&before=${before}&${query}`)
      .then(page => {
        if (requestGeneration !== generation.current || !page.items.some(photo => photo.id === anchorId)) return;
        const archived = archivedBefore(requestKey, anchorId, anchorY);
        const entry: FeedWindow = {batches: [{...page, before}], ...archived,
          baseHeights: [Math.max(0, anchorY)], baseWidth: 0, hasNewer: true,
          headIds: current.current.headIds};
        current.current = entry; setFeedWindow(entry);
      })
      .catch(reason => {if (requestGeneration === generation.current) setLoadError((reason as Error).message);})
      .finally(() => {if (requestGeneration === generation.current) setLoadingAnchor(false);});
  }, [anchorId, anchorY, loading, pageSize, query, requestKey, feedWindow.batches]);

  const checkpoint = useCallback((heights: number[], width: number) => {
    setFeedWindow(previous => previous.baseWidth === width &&
      previous.baseHeights.length === heights.length &&
      previous.baseHeights.every((value, index) => value === heights[index])
      ? previous : {...previous, baseHeights: heights, baseWidth: width});
  }, []);

  const loadMore = useCallback(async () => {
    const before = current.current.batches.at(-1)?.next;
    if (!before || busy.current) return;
    const requestGeneration = generation.current;
    busy.current = true; setLoadingMore(true); setLoadError("");
    try {
      const page = await api<PhotoPage>(`/explore?limit=${pageSize}&before=${before}&${query}`);
      if (requestGeneration !== generation.current) return;
      const updated = appendBatch(current.current, {...page, before});
      current.current = updated; setFeedWindow(updated);
    } catch (reason) {
      if (requestGeneration === generation.current) setLoadError((reason as Error).message);
    } finally {
      if (requestGeneration === generation.current) {busy.current = false; setLoadingMore(false);}
    }
  }, [query, pageSize]);

  const loadPrevious = useCallback(async () => {
    const first = current.current.batches[0]?.items[0]?.id;
    if (!first || !current.current.hasNewer || busy.current) return;
    const requestGeneration = generation.current;
    busy.current = true; setLoadingPrevious(true); setPreviousError("");
    try {
      const reverse = new URLSearchParams(query);
      reverse.set("order", reverse.get("order") === "oldest" ? "newest" : "oldest");
      const page = await api<PhotoPage>(`/explore?limit=${pageSize}&before=${first}&${reverse}`);
      if (requestGeneration !== generation.current) return;
      if (!page.items.length) {
        setFeedWindow(previous => ({...previous, hasNewer: false}));
        return;
      }
      const updated = prependBatch(current.current, {
        items: [...page.items].reverse(), next: page.items[0]?.id ?? null,
        previous: page.next, before: null, after: first,
      });
      current.current = updated; setFeedWindow(updated);
    } catch (reason) {
      if (requestGeneration === generation.current) setPreviousError((reason as Error).message);
    } finally {
      if (requestGeneration === generation.current) {busy.current = false; setLoadingPrevious(false);}
    }
  }, [query, pageSize]);

  const seekPrevious = useCallback(async (top: number) => {
    if (!current.current.hasNewer || busy.current) return;
    const requestGeneration = generation.current;
    busy.current = true; setLoadingPrevious(true); setPreviousError("");
    try {
      let target = seekPage(current.current, top);
      const order = new URLSearchParams(query).get("order");
      let before = target ? target.page.firstId + (order === "oldest" ? -1 : 1) : null;
      let page = await api<PhotoPage>(`/explore?limit=${pageSize}${before ? `&before=${before}` : ""}&${query}`);
      if (!page.items.length && target) {
        target = null; before = null;
        page = await api<PhotoPage>(`/explore?limit=${pageSize}&${query}`);
      }
      if (requestGeneration !== generation.current) return;
      archiveWindow(requestKey, current.current);
      const updated: FeedWindow = {batches: [{...page, before}], history: target?.history || [],
        startIndex: target?.startIndex || 0, baseHeights: target?.page.baseHeights || [],
        baseWidth: target?.page.baseWidth || 0, hasNewer: !!target,
        headIds: target ? current.current.headIds : photoIds(page.items)};
      current.current = updated; setFeedWindow(updated);
    } catch (reason) {
      if (requestGeneration === generation.current) setPreviousError((reason as Error).message);
    } finally {
      if (requestGeneration === generation.current) {busy.current = false; setLoadingPrevious(false);}
    }
  }, [query, pageSize, requestKey]);

  const items = useMemo(() => {
    const seen = new Set<number>();
    return feedWindow.batches.flatMap(batch => batch.items).filter(photo => {
      if (seen.has(photo.id)) return false;
      seen.add(photo.id); return true;
    });
  }, [feedWindow.batches]);
  const active = loadedKey === requestKey;
  return {items: active ? items : [], next: active ? feedWindow.batches.at(-1)?.next ?? null : null,
    loading: active ? loading : true, loadingMore: active && loadingMore,
    loadingPrevious: active && loadingPrevious, loadingAnchor: active && loadingAnchor,
    loadError: active ? loadError : "", previousError: active ? previousError : "",
    previousAvailable: active && feedWindow.hasNewer,
    startIndex: feedWindow.startIndex, baseHeights: feedWindow.baseHeights, baseWidth: feedWindow.baseWidth,
    checkpoint, loadMore, loadPrevious, seekPrevious, refresh: () => loadInitial(true)};
}
