import type { Photo } from "../services/api";

export type MasonryItem = {
  photo: Photo; width: number; height: number; left: number; top: number; column: number;
};
export type MasonryLayout = {
  items: MasonryItem[]; byColumn: number[][]; indexById: Map<number, number>;
  baseHeights: number[]; heights: number[];
  height: number; width: number; cards: boolean; startIndex: number; columns: number; gap: number; cardWidth: number;
};

/** Append to the previous layout; a shifted feed retains the exact column checkpoint above it. */
export function masonryLayout(photos: Photo[], containerWidth: number, cards = false,
  startIndex = 0, baseTop: number | number[] = 0, previous?: MasonryLayout): MasonryLayout {
  const width = Math.max(1, containerWidth);
  const gap = width < 480 ? 6 : 10;
  const targetWidth = width < 480 ? 150 : width < 768 ? 190 : 260;
  const columns = width < 480 ? !cards || width < 280 ? 1 : 2
    : Math.max(1, Math.floor((width + gap) / targetWidth));
  const cardWidth = (width - gap * (columns - 1)) / columns;
  const compatible = previous?.width === width && previous.cards === cards &&
    previous.startIndex <= startIndex && startIndex <= previous.startIndex + previous.items.length &&
    (startIndex !== previous.startIndex || !previous.items.length || previous.items[0].photo.id === photos[0]?.id);
  const dropped = compatible ? startIndex - previous.startIndex : 0;
  const baseHeights = compatible ? [...previous.baseHeights] : Array.isArray(baseTop) && baseTop.length === columns
    ? [...baseTop] : Array<number>(columns).fill(Array.isArray(baseTop) ? baseTop.length ? Math.min(...baseTop) : 0 : baseTop);
  if (compatible) for (const item of previous.items.slice(0, dropped))
    baseHeights[item.column] = item.top + item.height + gap;

  const reusable = compatible ? Math.min(photos.length, previous.items.length - dropped) : 0;
  let matching = true;
  for (let index = 0; index < reusable; index++) {
    const old = previous!.items[dropped + index].photo;
    const current = photos[index];
    if (old.id !== current.id || old.width !== current.width || old.height !== current.height) {
      matching = false; break;
    }
  }
  const items: MasonryItem[] = matching && reusable ? previous!.items.slice(dropped, dropped + reusable)
    .map((item, index) => ({...item, photo: photos[index]})) : [];
  const heights = [...baseHeights];
  for (const item of items) heights[item.column] = item.top + item.height + gap;
  for (let index = items.length; index < photos.length; index++) {
    const photo = photos[index];
    let column = 0;
    for (let candidate = 1; candidate < columns; candidate++)
      if (heights[candidate] < heights[column]) column = candidate;
    const height = cards ? cardWidth : cardWidth *
      (photo.width > 0 && photo.height > 0 ? photo.height / photo.width : 1);
    items.push({photo, width: cardWidth, height, left: column * (cardWidth + gap),
      top: heights[column], column});
    heights[column] += height + gap;
  }
  const byColumn = Array.from({length: columns}, () => [] as number[]);
  const indexById = new Map<number, number>();
  items.forEach((item, index) => {byColumn[item.column].push(index); indexById.set(item.photo.id, index);});
  return {items, byColumn, indexById, baseHeights, heights, height: Math.max(0, Math.max(...heights) - gap),
    width, cards, startIndex, columns, gap, cardWidth};
}

/** Each column has increasing bottoms, so viewport lookup is logarithmic in loaded photos. */
export function visibleMasonryItems(layout: MasonryLayout, top: number, bottom: number,
  focused: number | null, anchor: number | null): MasonryItem[] {
  const selected = new Set<number>();
  for (const indexes of layout.byColumn) {
    let low = 0, high = indexes.length;
    while (low < high) {
      const middle = (low + high) >>> 1;
      const item = layout.items[indexes[middle]];
      if (item.top + item.height < top) low = middle + 1;
      else high = middle;
    }
    for (let position = low; position < indexes.length; position++) {
      const index = indexes[position];
      if (layout.items[index].top > bottom) break;
      selected.add(index);
    }
  }
  const focusedIndex = focused === null ? undefined : layout.indexById.get(focused);
  const anchorIndex = anchor === null ? undefined : layout.indexById.get(anchor);
  if (focusedIndex !== undefined) selected.add(focusedIndex);
  if (anchorIndex !== undefined) selected.add(anchorIndex);
  return [...selected].sort((a, b) => a - b).map(index => layout.items[index]);
}
