import { t } from "../../locales/i18n";
import { useEffect, useState } from "react";
import { api, ApiError, type HomepageSettings, type SettingsSection } from "../../services/api";
import { HomepageAlbumPicker } from "./HomepageAlbumPicker";

export function AdminHomepageForm({ changed, dirtyChanged }: {
  changed: () => void; dirtyChanged: (dirty: boolean) => void;
}) {
  const [saved, setSaved] = useState<SettingsSection<HomepageSettings> | null>(null);
  const [draft, setDraft] = useState<HomepageSettings | null>(null);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState(0);
  const [conflict, setConflict] = useState(false);
  useEffect(() => {
    let active = true;
    setError("");
    api<SettingsSection<HomepageSettings>>("/admin/settings/homepage")
      .then(result => { if (active) { setSaved(result); setDraft(result.values); setConflict(false); } })
      .catch(reason => { if (active) setError(reason.message); });
    return () => { active = false; };
  }, [revision]);
  useEffect(() => {
    dirtyChanged(!!saved && !!draft && JSON.stringify(saved.values) !== JSON.stringify(draft));
  }, [saved, draft, dirtyChanged]);
  const update = (patch: Partial<HomepageSettings>) => setDraft(current => current ? { ...current, ...patch } : current);
  if (!saved || !draft) return error ? <p role="alert" className="error">{t("首页设置尚未可读：")}{error}
    <button type="button" onClick={() => setRevision(v => v + 1)}>{t("重试")}</button></p> : <p role="status">{t("正在加载首页设置…")}</p>;
  return <form className="admin-form" onSubmit={async event => {
    event.preventDefault(); setBusy(true); setError(""); setSuccess("");
    try {
      const result = await api<SettingsSection<HomepageSettings>>("/admin/settings/homepage", "PATCH", {version: saved.version, values: draft});
      setSaved(result); setDraft(result.values); setConflict(false);
      setSuccess(t("首页设置已保存并立即生效。刷新首页可检查公开图片来源与播放状态。")); changed();
    } catch (reason) {
      setError((reason as Error).message);
      if (reason instanceof ApiError && reason.status === 409) setConflict(true);
    } finally { setBusy(false); }
  }}>
    {error && <p className="error" role="alert">{error}</p>}
    {success && <p className="success-banner" role="status">{success}</p>}
    {conflict && <button type="button" onClick={() => { if (window.confirm(t("舍弃当前修改并重新读取最新首页设置？"))) setRevision(v => v + 1); }}>{t("重新加载最新设置")}</button>}
    <fieldset disabled={busy || conflict} className="admin-fields">
      <label>{t("首页主标题")}<textarea required rows={3} maxLength={160} value={draft.headline}
        onChange={event => update({headline: event.target.value})} /></label>
      <p className="hint">{t("换行会保留在首页标题中，最多 160 字。")}</p>
      <div className="homepage-action-fields">
        <label>{t("主按钮文字")}<input required maxLength={60} value={draft.primaryLabel}
          onChange={event => update({primaryLabel: event.target.value})} /></label>
        <label>{t("主按钮动作")}<select value={draft.primaryAction}
          onChange={event => update({primaryAction: event.target.value as HomepageSettings["primaryAction"]})}>
          <option value="upload">{t("上传图片")}</option><option value="explore">{t("探索公开图片")}</option><option value="public">{t("公开相册")}</option>
        </select></label>
        <label>{t("副按钮文字")}<input required maxLength={60} value={draft.secondaryLabel}
          onChange={event => update({secondaryLabel: event.target.value})} /></label>
        <label>{t("副按钮动作")}<select value={draft.secondaryAction}
          onChange={event => update({secondaryAction: event.target.value as HomepageSettings["secondaryAction"]})}>
          <option value="upload">{t("上传图片")}</option><option value="explore">{t("探索公开图片")}</option><option value="public">{t("公开相册")}</option>
        </select></label>
      </div>
      <h2 className="admin-form-subtitle">{t("公开图片来源")}</h2>
      <HomepageAlbumPicker value={draft.sourceAlbumId} onChange={sourceAlbumId => update({sourceAlbumId})} disabled={busy || conflict} />
      <label className="admin-checkbox-label"><input type="checkbox" checked={draft.includeDescendants}
        onChange={event => update({includeDescendants: event.target.checked})} />{t("包含来源相册的公开子相册")}</label>
      <p className="hint">{t("只有选定来源相册时此选项影响结果；全站来源会取所有公开相册。")}</p>
      <label>{t("照片墙图片数量（6–48）")}<input type="number" required min={6} max={48} step={1} value={draft.photoCount}
        onChange={event => update({photoCount: Number(event.target.value)})} /></label>
      <label>{t("照片墙流动速度（10–200 像素／秒）")}<input type="number" required min={10} max={200} step={1}
        value={draft.speedPixelsPerSecond} onChange={event => update({speedPixelsPerSecond: Number(event.target.value)})} /></label>
      <p className="hint">{t("减少动态偏好下速度会减半；浏览者仍可手动播放或暂停。")}</p>
      <label className="admin-checkbox-label"><input type="checkbox" checked={draft.autoplay}
        onChange={event => update({autoplay: event.target.checked})} />{t("新页面默认播放照片墙")}</label>
      <div className="actions"><button className="primary" type="submit" disabled={busy || conflict}>
        {busy ? t("保存中…") : t("保存首页设置")}</button></div>
    </fieldset>
  </form>;
}
