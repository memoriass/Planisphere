import { t } from "../locales/i18n";
import { api, type TransparencyPreference, type TransparencyValues } from "../services/api";
import { createContext, useContext, useEffect, useState, type CSSProperties, type ReactNode } from "react";

export const transparencyDefaults: TransparencyValues = {
  mode: "checker", color: "#e8e8e8", checkerLight: "#ffffff", checkerDark: "#dce0e5", size: 16, thumbnails: false,
};
const storageKey = "planisphere.transparency.v1";

function validPreference(value: unknown): TransparencyValues | null {
  if (!value || typeof value !== "object") return null;
  const saved = value as Record<string, unknown>;
  if (!["checker", "light", "dark", "custom"].includes(String(saved.mode))) return null;
  const color = (input: unknown, fallback: string) => typeof input === "string" && /^#[0-9a-f]{6}$/i.test(input) ? input : fallback;
  return { mode: saved.mode as TransparencyValues["mode"], color: color(saved.color, transparencyDefaults.color),
    checkerLight: color(saved.checkerLight, transparencyDefaults.checkerLight), checkerDark: color(saved.checkerDark, transparencyDefaults.checkerDark),
    size: Number.isInteger(saved.size) && Number(saved.size) >= 4 && Number(saved.size) <= 64 ? Number(saved.size) : transparencyDefaults.size,
    thumbnails: saved.thumbnails === true };
}

function localPreference(): TransparencyValues | null {
  try { return validPreference(JSON.parse(localStorage.getItem(storageKey) || "null")); }
  catch { return null; }
}

type TransparencyContext = {
  value: TransparencyValues;
  siteDefault: TransparencyValues;
  source: "local" | "site" | "user";
  version: number;
  loading: boolean;
  busy: boolean;
  error: string;
  save: (next: TransparencyValues) => Promise<void>;
  reset: () => Promise<void>;
  reload: () => Promise<void>;
};
const Context = createContext<TransparencyContext | null>(null);

export function TransparencyProvider({ children, userId, siteDefault, sessionReady }: {
  children: ReactNode; userId: number | null; siteDefault?: TransparencyValues; sessionReady: boolean;
}) {
  const site = validPreference(siteDefault) || transparencyDefaults;
  const [value, setValue] = useState(() => localPreference() || site);
  const [source, setSource] = useState<TransparencyContext["source"]>(localPreference() ? "local" : "site");
  const [version, setVersion] = useState(0);
  const [loading, setLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const siteKey = JSON.stringify(siteDefault);

  useEffect(() => {
    if (!sessionReady) return;
    if (userId === null || !siteDefault) {
      const local = localPreference();
      setValue(local || site); setSource(local ? "local" : "site"); setVersion(0); setError(""); setLoading(false);
      return;
    }
    let active = true;
    setValue(site); setSource("site"); setVersion(0); setError(""); setLoading(true);
    api<TransparencyPreference>("/me/transparency-preferences")
      .then(result => { if (active) { setValue(result.values); setSource(result.source); setVersion(result.version); } })
      .catch(reason => { if (active) setError((reason as Error).message); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  // Site defaults are a complete versioned value; avoid reloading on unrelated app renders.
  }, [userId, sessionReady, siteKey]);

  async function reload() {
    if (userId === null || !siteDefault) {
      const local = localPreference(); setValue(local || site); setSource(local ? "local" : "site"); setError(""); return;
    }
    setLoading(true); setError("");
    try {
      const result = await api<TransparencyPreference>("/me/transparency-preferences");
      setValue(result.values); setSource(result.source); setVersion(result.version);
    } catch (reason) { setError((reason as Error).message); throw reason; }
    finally { setLoading(false); }
  }

  async function save(next: TransparencyValues) {
    setBusy(true); setError("");
    try {
      if (userId === null || !siteDefault) {
        localStorage.setItem(storageKey, JSON.stringify(next)); setValue(next); setSource("local");
      } else {
        const result = await api<TransparencyPreference>("/me/transparency-preferences", "PATCH", {version, values: next, confirm: true});
        setValue(result.values); setSource(result.source); setVersion(result.version);
      }
    } catch (reason) { setError((reason as Error).message); throw reason; }
    finally { setBusy(false); }
  }

  async function reset() {
    setBusy(true); setError("");
    try {
      if (userId === null || !siteDefault) {
        localStorage.removeItem(storageKey); setValue(site); setSource("site");
      } else {
        const result = await api<TransparencyPreference>("/me/transparency-preferences", "DELETE", {version, confirm: true});
        setValue(result.values); setSource(result.source); setVersion(result.version);
      }
    } catch (reason) { setError((reason as Error).message); throw reason; }
    finally { setBusy(false); }
  }

  return <Context.Provider value={{value, siteDefault: site, source, version, loading, busy, error, save, reset, reload}}>{children}</Context.Provider>;
}

export function backgroundStyle(value: TransparencyValues): CSSProperties {
  if (value.mode !== "checker") return { backgroundColor: value.mode === "light" ? "#ffffff" : value.mode === "dark" ? "#20242b" : value.color, backgroundImage: "none" };
  return { backgroundColor: value.checkerLight,
    backgroundImage: `conic-gradient(${value.checkerDark} 25%, ${value.checkerLight} 0 50%, ${value.checkerDark} 0 75%, ${value.checkerLight} 0)`,
    backgroundSize: `${value.size * 2}px ${value.size * 2}px` };
}

export function TransparencyFields({ draft, change }: { draft: TransparencyValues; change: (patch: Partial<TransparencyValues>) => void }) {
  return <>
    <div className="transparency-fields">
      <label>{t("背景样式")}<select value={draft.mode} onChange={event => change({ mode: event.target.value as TransparencyValues["mode"] })}>
        <option value="checker">{t("棋盘")}</option><option value="light">{t("浅色")}</option><option value="dark">{t("深色")}</option><option value="custom">{t("自定义纯色")}</option>
      </select></label>
      {draft.mode === "custom" && <label>{t("背景颜色")}<input type="color" value={draft.color} onChange={event => change({ color: event.target.value })} /></label>}
      {draft.mode === "checker" && <>
        <label>{t("棋盘颜色一")}<input type="color" value={draft.checkerLight} onChange={event => change({ checkerLight: event.target.value })} /></label>
        <label>{t("棋盘颜色二")}<input type="color" value={draft.checkerDark} onChange={event => change({ checkerDark: event.target.value })} /></label>
        <label>{t("格子大小：")}{draft.size} px<input type="range" min="4" max="64" step="1" value={draft.size} onChange={event => change({ size: Number(event.target.value) })} /></label>
      </>}
    </div>
    <label className="transparency-checkbox"><input type="checkbox" checked={draft.thumbnails} onChange={event => change({ thumbnails: event.target.checked })} />{t("也应用至图片墙缩略图")}</label>
    <div className="transparency-sample" style={backgroundStyle(draft)} aria-label={t("背景预览")}><span>{t("背景预览")}</span></div>
  </>;
}

export function useTransparency(thumbnail = false) {
  const state = useContext(Context);
  const value = state?.value || transparencyDefaults;
  return thumbnail && !value.thumbnails ? undefined : backgroundStyle(value);
}

export function TransparencyPreferences() {
  const state = useContext(Context);
  const [draft, setDraft] = useState(state?.value || transparencyDefaults);
  const [preview, setPreview] = useState<"save" | "reset" | null>(null);
  const [dirty, setDirty] = useState(false);
  const [conflict, setConflict] = useState(false);
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);
  useEffect(() => { if (state && !dirty && !preview) setDraft(state.value); }, [state?.value, dirty, preview]);
  if (!state) return null;
  const change = (patch: Partial<TransparencyValues>) => {
    setDraft(current => ({...current, ...patch})); setPreview(null); setDirty(true); setSaved(false); setError("");
  };
  const confirm = async () => {
    if (!preview) return;
    try {
      if (preview === "save") await state.save(draft); else await state.reset();
      if (preview === "reset") setDraft(state.siteDefault);
      setPreview(null); setDirty(false); setConflict(false); setError(""); setSaved(true);
    } catch (reason) {
      setError((reason as Error).message); setConflict((reason as {status?: number}).status === 409); setPreview(null);
    }
  };
  return <details className="transparency-preferences">
    <summary>{t("透明素材背景")}</summary>
    <form onSubmit={event => { event.preventDefault(); setPreview("save"); setSaved(false); setError(""); }}>
      <p className="hint">{state.source === "user" ? t("使用跨设备个人偏好；只改变显示背景，不修改原图或下载文件。") :
        state.source === "local" ? t("访客偏好保存在此浏览器；不修改图片或下载文件。") : t("当前使用站点预设；不修改图片或下载文件。")}</p>
      {state.loading && <p role="status">{t("正在读取背景偏好…")}</p>}
      {(error || state.error) && <p className="error" role="alert">{error || state.error}</p>}
      {conflict && <button type="button" onClick={() => { void state.reload().then(() => {setConflict(false); setError("");}).catch(() => {}); }}>
        {t("重读当前偏好并保留草稿")}</button>}
      <TransparencyFields draft={draft} change={change} />
      {preview && <div className="transparency-confirm" role="group" aria-label={t("确认背景变更")}>
        <p>{preview === "save" ? t("当前背景与待保存预览已显示；确认后同步至个人账户。") : t("确认清除个人覆写，改用站点预设？")}</p>
        {preview === "save" && <div className="transparency-compare"><span>{t("当前背景")}</span><div style={backgroundStyle(state.value)} />
          <span>{t("待保存背景")}</span><div style={backgroundStyle(draft)} /></div>}
        <button type="button" className="primary" disabled={state.busy || state.loading || conflict} onClick={() => void confirm()}>{preview === "reset" ? t("确认还原") : t("确认保存")}</button>
        <button type="button" onClick={() => setPreview(null)}>{t("取消")}</button>
      </div>}
      <div className="actions"><button type="button" disabled={state.busy || state.loading || state.source === "site"} onClick={() => {setPreview("reset"); setSaved(false);}}>{t("还原站点预设")}</button>
        <button type="submit" className="primary" disabled={state.busy || state.loading || conflict || !dirty}>{t("预览并保存背景")}</button></div>
      {saved && <p role="status">{t("背景偏好已保存。")}</p>}
    </form>
  </details>;
}
