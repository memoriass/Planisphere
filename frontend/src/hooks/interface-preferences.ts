import { useEffect, useRef, useState } from "react";
import { api, ApiError, type User } from "../services/api";

export type InterfaceLocale = "zh-CN" | "zh-TW" | "en";
export type InterfaceTheme = "light" | "dark";
export type InterfaceValues = {locale: InterfaceLocale; theme: InterfaceTheme};
type InterfacePreferences = {version: number; values: InterfaceValues};

const guestKey = "planisphere:guest-interface";
const defaults: InterfaceValues = {locale: "zh-CN", theme: "light"};
const locales = new Set<InterfaceLocale>(["zh-CN", "zh-TW", "en"]);

function guestValues(defaultLocale = "zh-CN"): InterfaceValues {
  const fallback = locales.has(defaultLocale as InterfaceLocale) ? defaultLocale as InterfaceLocale : defaults.locale;
  try {
    const value = JSON.parse(localStorage.getItem(guestKey) || "null") as Partial<InterfaceValues> | null;
    return value && locales.has(value.locale as InterfaceLocale) && (value.theme === "light" || value.theme === "dark")
      ? {locale: value.locale as InterfaceLocale, theme: value.theme} : {...defaults, locale: fallback};
  } catch { return {...defaults, locale: fallback}; }
}

export function useInterfacePreferences(user: User | null, sessionReady: boolean, siteDefaultLocale?: string) {
  const [values, setValues] = useState<InterfaceValues>(guestValues);
  const [saved, setSaved] = useState<InterfacePreferences | null>(null);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  const identity = useRef<number | null>(null);
  useEffect(() => {
    if (!sessionReady) return;
    let active = true;
    identity.current = user?.id || null;
    setError(""); setBusy(false);
    if (!user) { setSaved(null); setLoading(false); setValues(guestValues(siteDefaultLocale)); return; }
    setValues(defaults); setSaved(null); setLoading(true);
    api<InterfacePreferences>("/me/interface-preferences")
      .then(result => { if (active) { setSaved(result); setValues(result.values); } })
      .catch(() => { if (active) setError("个人界面偏好读取失败；当前显示默认语言与主题，请重试。"); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [user?.id, sessionReady, siteDefaultLocale, revision]);
  useEffect(() => {
    document.documentElement.lang = values.locale;
    document.documentElement.dataset.theme = values.theme;
    document.documentElement.style.colorScheme = values.theme;
  }, [values]);

  const change = async (next: InterfaceValues) => {
    if (busy || loading) return;
    setError("");
    if (!user) {
      try { localStorage.setItem(guestKey, JSON.stringify(next)); setValues(next); }
      catch { setError("此浏览器无法保存访客偏好，请检查本地存储设置。"); }
      return;
    }
    if (!saved) { setError("尚未读取个人偏好，请重试后再保存。"); return; }
    const owner = user.id;
    const previous = saved;
    setValues(next); setBusy(true);
    try {
      const result = await api<InterfacePreferences>("/me/interface-preferences", "PATCH", {version: saved.version, values: next});
      if (identity.current === owner) { setSaved(result); setValues(result.values); }
    } catch (reason) {
      if (identity.current === owner) {
        setValues(previous.values);
        setError(reason instanceof ApiError && reason.status === 409
          ? "个人界面偏好已在别处更新，请重读后再选择。" : "个人界面偏好保存失败；已恢复上次保存的选择。");
      }
    } finally { if (identity.current === owner) setBusy(false); }
  };
  return {values, loading, busy, error, change, retry: () => setRevision(value => value + 1)};
}
