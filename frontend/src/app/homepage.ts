import type { HomepageSettings } from "../services/api";

// Older servers omit /site.homepage; these match the published defaults.
export const defaultHomepage: HomepageSettings = {
  headline: "收藏所爱。\n让灵感，\n层层展开。",
  primaryLabel: "上传图片",
  primaryAction: "upload",
  secondaryLabel: "探索公开图片",
  secondaryAction: "explore",
  sourceAlbumId: null,
  includeDescendants: true,
  photoCount: 18,
  speedPixelsPerSecond: 32,
  autoplay: true,
};
