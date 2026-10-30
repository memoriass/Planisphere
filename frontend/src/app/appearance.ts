import type { CSSProperties } from "react";
import type { SiteAppearance } from "../services/api";

export function appearanceStyle(appearance?: SiteAppearance, overlayOpacity = 0): CSSProperties {
  const color = /^#[0-9a-fA-F]{6}$/.test(appearance?.color || "") ? appearance!.color : "#f5f4ef";
  const rgb = [1, 3, 5].map(i => parseInt(color.slice(i, i + 2), 16));
  const luminance = rgb.map(v => v / 255).map(v => v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4)
    .reduce((sum, v, i) => sum + v * [.2126, .7152, .0722][i], 0);
  const dark = luminance < .179;
  const foreground = dark ? "#ffffff" : "#171715";
  return {
    "--bg-main": color,
    "--topbar-bg": color,
    "--text-main": foreground,
    "--text-muted": foreground,
    "--accent": foreground,
    "--home-image-text-shadow": appearance?.image ? (dark ? "0 1px 8px #000a" : "0 1px 8px #fffa") : "none",
    "--topbar-border": dark ? "#ffffff33" : "#17171533",
    backgroundColor: color,
    backgroundImage: appearance?.image
      ? `linear-gradient(rgba(${rgb.join(",")}, ${Math.max(0, Math.min(100, overlayOpacity)) / 100}), rgba(${rgb.join(",")}, ${Math.max(0, Math.min(100, overlayOpacity)) / 100})), url(${JSON.stringify(appearance.image)})`
      : undefined,
  } as CSSProperties;
}
