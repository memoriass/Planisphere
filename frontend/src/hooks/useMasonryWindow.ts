import { useLayoutEffect, useMemo, useRef, useState } from "react";
import type { Photo } from "../services/api";
import { masonryLayout, visibleMasonryItems, type MasonryLayout } from "../components/masonry";

export function useMasonryWindow(photos: Photo[], cards = false, startIndex = 0,
  baseHeights: number[] = [], baseWidth = 0, anchorId: number | null = null) {
  const wall = useRef<HTMLDivElement>(null);
  const previous = useRef<MasonryLayout | null>(null);
  const scrollAdjustment = useRef(0);
  const [width, setWidth] = useState(900);
  const [viewport, setViewport] = useState({ top: 0, bottom: window.innerHeight });
  const [focused, setFocused] = useState<number | null>(null);
  const hasPhotos = photos.length > 0;
  useLayoutEffect(() => {
    const element = wall.current;
    if (!element) return;
    let frame = 0;
    const measure = () => {
      frame = 0;
      const rect = element.getBoundingClientRect();
      if (rect.width <= 0) return;
      setWidth(Math.max(1, Math.floor(rect.width)));
      setViewport({ top: -rect.top, bottom: window.innerHeight - rect.top });
    };
    const schedule = () => { if (!frame) frame = requestAnimationFrame(measure); };
    measure();
    const observer = new ResizeObserver(schedule);
    observer.observe(element);
    window.addEventListener("scroll", schedule, { passive: true });
    window.addEventListener("resize", schedule);
    return () => {
      observer.disconnect();
      cancelAnimationFrame(frame);
      window.removeEventListener("scroll", schedule);
      window.removeEventListener("resize", schedule);
    };
  }, [hasPhotos]);
  const layout = useMemo(() => {
    const base = baseWidth === width ? baseHeights : baseHeights.length ? Math.min(...baseHeights) : 0;
    const old = previous.current;
    const next = masonryLayout(photos, width, cards, startIndex, base, old || undefined);
    if (anchorId) scrollAdjustment.current = 0;
    if (!anchorId && old && (old.startIndex !== startIndex || old.width !== width ||
        old.items[0]?.photo.id !== photos[0]?.id)) {
      const oldVisible = visibleMasonryItems(old, viewport.top, viewport.bottom, null, null)[0];
      const retained = oldVisible && next.items.find(item => item.photo.id === oldVisible.photo.id);
      if (retained) scrollAdjustment.current = retained.top - oldVisible.top;
    }
    previous.current = next;
    return next;
  }, [photos, width, cards, startIndex, baseHeights, baseWidth, anchorId]);
  useLayoutEffect(() => {
    if (!scrollAdjustment.current || !wall.current || anchorId) return;
    window.scrollBy(0, scrollAdjustment.current);
    scrollAdjustment.current = 0;
  }, [layout, anchorId]);
  const visible = visibleMasonryItems(layout, viewport.top - 400, viewport.bottom + 400, focused, anchorId);
  return { wall, height: layout.height, visible, setFocused, viewport,
    baseHeights: layout.baseHeights, layoutWidth: layout.width, firstTop: Math.min(...layout.baseHeights) };
}
