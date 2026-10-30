import { createContext, useContext } from "react";
import type { BrandingSettings } from "../services/api";

export const defaultBranding: BrandingSettings = {
  defaultLocale: "zh-CN", timeZone: "Asia/Taipei", overlayOpacity: 0, logo: null, favicon: null,
};

export const BrandingContext = createContext<BrandingSettings>(defaultBranding);
export const useBranding = () => useContext(BrandingContext);

export function formatSiteDate(iso: string | undefined, branding: BrandingSettings, options: Intl.DateTimeFormatOptions) {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return "";
  return new Intl.DateTimeFormat(branding.defaultLocale, { ...options, timeZone: branding.timeZone }).format(date);
}

export function formatSiteNumber(value: number, branding: BrandingSettings) {
  return new Intl.NumberFormat(branding.defaultLocale).format(value);
}
