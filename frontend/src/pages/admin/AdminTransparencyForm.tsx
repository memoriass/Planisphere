import { useEffect, useState } from "react";
import { api, ApiError, type TransparencySettings, type TransparencyValues } from "../../services/api";
import { t } from "../../locales/i18n";
import { backgroundStyle, TransparencyFields } from "../../components/TransparencyPreferences";

export function AdminTransparencyForm({ changed, dirtyChanged }: { changed: () => void; dirtyChanged: (dirty: boolean) => void }) {
  const [saved, setSaved] = useState<TransparencySettings | null>(null);
  const [draft, setDraft] = useState<TransparencyValues | null>(null);
  const [preview, setPreview] = useState(false);
  const [conflict, setConflict] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    let active = true;
    api<TransparencySettings>("/admin/settings/transparency")
      .then(result => { if (active) { setSaved(result); setDraft(result.values); setError(""); setConflict(false); } })
      .catch(reason => { if (active) setError((reason as Error).message); });
    return () => { active = false; };
  }, [revision]);
  const dirty = !!saved && !!draft && JSON.stringify(saved.values) !== JSON.stringify(draft);
  useEffect(() => { dirtyChanged(dirty); }, [dirty, dirtyChanged]);
  const change = (patch: Partial<TransparencyValues>) => {
    setDraft(current => current ? {...current, ...patch} : current); setPreview(false); setSuccess("");
  };
  const reload = async () => {
    setBusy(true); setError("");
    try {
      const result = await api<TransparencySettings>("/admin/settings/transparency");
      setSaved(result); setConflict(false); setPreview(false);
    } catch (reason) { setError((reason as Error).message); }
    finally { setBusy(false); }
  };
  if (!saved || !draft) return <section className="admin-form" aria-label={t("站点透明背景")}>
    <h2 className="admin-form-subtitle">{t("站点透明背景")}</h2>
    {error ? <p className="error" role="alert">{error}<button type="button" onClick={() => setRevision(value => value + 1)}>{t("重试")}</button></p>
      : <p role="status">{t("正在读取站点透明背景…")}</p>}
  </section>;
  return <section className="admin-form transparency-preferences" aria-label={t("站点透明背景")}>
    <h2 className="admin-form-subtitle">{t("站点透明背景")}</h2>
    <p className="hint">{t("新访客和没有个人覆写的账户使用此预设。背景只影响显示，不修改原图或下载文件。")}</p>
    {error && <p className="error" role="alert">{error}</p>}
    {success && <p className="success-banner" role="status">{success}</p>}
    {conflict && <button type="button" disabled={busy} onClick={() => void reload()}>{t("重读当前设置并保留草稿")}</button>}
    <TransparencyFields draft={draft} change={change} />
    {preview && <div className="transparency-confirm" role="group" aria-label={t("确认站点背景变更")}>
      <p>{t("确认后新站点预设会应用于未覆写的访客和账户。")}</p>
      <div className="transparency-compare"><span>{t("当前背景")}</span><div style={backgroundStyle(saved.values)} />
        <span>{t("待保存背景")}</span><div style={backgroundStyle(draft)} /></div>
      <button type="button" className="primary" disabled={busy || conflict} onClick={async () => {
        setBusy(true); setError("");
        try {
          const result = await api<TransparencySettings>("/admin/settings/transparency", "PATCH", {version: saved.version, values: draft, confirm: true});
          setSaved(result); setDraft(result.values); setPreview(false); setSuccess(t("站点透明背景已保存。")); changed();
        } catch (reason) {
          setError((reason as Error).message); setConflict(reason instanceof ApiError && reason.status === 409); setPreview(false);
        } finally { setBusy(false); }
      }}>{t("确认保存")}</button>
      <button type="button" onClick={() => setPreview(false)}>{t("取消")}</button>
    </div>}
    <div className="actions"><button type="button" className="primary" disabled={!dirty || busy || conflict} onClick={() => {setPreview(true); setError(""); setSuccess("");}}>
      {t("预览站点背景变更")}</button></div>
  </section>;
}
