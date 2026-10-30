import { t } from "../../locales/i18n";
import { useEffect, useState } from "react";
import { api, ApiError, type SettingsSection, type UploadFormat, type UploadSettings } from "../../services/api";

export function AdminUploadForm({ formats, changed, dirtyChanged }: {
  formats: UploadFormat[]; changed: () => void; dirtyChanged: (dirty: boolean) => void;
}) {
  const [saved, setSaved] = useState<SettingsSection<UploadSettings> | null>(null);
  const [draft, setDraft] = useState<UploadSettings | null>(null);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [busy, setBusy] = useState(false);
  const [conflict, setConflict] = useState(false);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    let active = true;
    setError("");
    api<SettingsSection<UploadSettings>>("/admin/settings/upload")
      .then(result => { if (active) { setSaved(result); setDraft(result.values); setConflict(false); } })
      .catch(reason => { if (active) setError(reason.message); });
    return () => { active = false; };
  }, [revision]);
  const dirty = !!saved && !!draft && JSON.stringify(saved.values) !== JSON.stringify(draft);
  useEffect(() => { dirtyChanged(dirty); }, [dirty, dirtyChanged]);
  const update = (patch: Partial<UploadSettings>) => setDraft(current => current ? { ...current, ...patch } : current);
  if (!saved || !draft) return error ? <p role="alert" className="error">{t("上传设置尚未可读：")}{error}
    <button type="button" onClick={() => setRevision(value => value + 1)}>{t("重试")}</button></p> : <p role="status">{t("正在加载上传设置…")}</p>;
  return <div className="admin-form">
    <p className="hint">{t("单张图片须同时符合上方的全站大小上限和角色组限制。若上传因文件过大被服务器拒绝（例如 413），还要检查实际反向代理的接收上限；本页不会调整代理服务器。")}</p>
    <form className="admin-form" onSubmit={async event => {
      event.preventDefault(); setBusy(true); setError(""); setSuccess("");
      try {
        const result = await api<SettingsSection<UploadSettings>>("/admin/settings/upload", "PATCH", { version: saved.version, values: draft });
        setSaved(result); setDraft(result.values); setConflict(false);
        setSuccess(t("上传与浏览设置已保存；缩略图尺寸及品质只应用于之后处理的图片版本。"));
        changed();
      } catch (reason) {
        setError((reason as Error).message);
        if (reason instanceof ApiError && reason.status === 409) setConflict(true);
      } finally { setBusy(false); }
    }}>
      {error && <p role="alert" className="error">{error}</p>}
      {success && <p role="status" className="success-banner">{success}</p>}
      {conflict && <button type="button" onClick={() => { if (window.confirm(t("舍弃当前修改并重新读取最新上传设置？"))) setRevision(value => value + 1); }}>{t("重新加载最新设置")}</button>}
      <fieldset className="admin-fields" disabled={busy || conflict}>
        <label className="admin-checkbox-label"><input type="checkbox" checked={draft.enabled}
          onChange={event => update({ enabled: event.target.checked })} />{t("允许用户上传")}</label>
        <fieldset className="admin-field-group"><legend>{t("允许的图片格式（至少一种）")}</legend>
          <div className="admin-toggles-row">{formats.map(format => <label className="admin-checkbox-label" key={format}>
            <input type="checkbox" checked={draft.allowedFormats.includes(format)}
              onChange={event => update({ allowedFormats: event.target.checked
                ? formats.filter(value => value === format || draft.allowedFormats.includes(value))
                : draft.allowedFormats.filter(value => value !== format) })} />{format === "WEBP" ? "WebP" : format === "PNG" ? "PNG/APNG" : format === "AVIF" ? t("AVIF（仅静态）") : format}</label>)}</div>
        </fieldset>
        <label>{t("图片最大像素数（宽 × 高，1–40,000,000）")}<input type="number" required min={1} max={40000000} step={1}
          value={draft.maxPixels} onChange={event => update({ maxPixels: Number(event.target.value) })} /></label>
        <div className="homepage-action-fields">
          <label>{t("缩略图最长边（128–960 像素）")}<input type="number" required min={128} max={960} step={1}
            value={draft.thumbnailEdge} onChange={event => update({ thumbnailEdge: Number(event.target.value) })} /></label>
          <label>{t("预览图最长边（480–3840 像素）")}<input type="number" required min={480} max={3840} step={1}
            value={draft.previewEdge} onChange={event => update({ previewEdge: Number(event.target.value) })} /></label>
        </div>
        <label>{t("新生成 WebP 图片的画质（50–95）")}<input type="number" required min={50} max={95} step={1}
          value={draft.webpQuality} onChange={event => update({ webpQuality: Number(event.target.value) })} /></label>
        <p className="hint">{t("尺寸与品质只影响新处理的缩略图／预览，不会重建已有图片版本。")}</p>
        <label>{t("新相册默认可见性")}<select value={draft.defaultVisibility}
          onChange={event => update({ defaultVisibility: event.target.value as UploadSettings["defaultVisibility"] })}>
          <option value="private">{t("私密")}</option><option value="public">{t("公开")}</option>
        </select></label>
        <p className="hint">{t("建立相册时仍可手动选择；明确选择会覆盖此默认。")}</p>
        <label>{t("列表每次加载的数量（12–100）")}<input type="number" required min={12} max={100} step={1}
          value={draft.listPageSize} onChange={event => update({ listPageSize: Number(event.target.value) })} /></label>
        {draft.maxBatchFiles !== undefined && draft.maxBatchBytes !== undefined && <div className="homepage-action-fields">
          <label>{t("服务端每批文件数（1–20）")}<input type="number" required min={1} max={20} step={1}
            value={draft.maxBatchFiles} onChange={event => update({maxBatchFiles: Number(event.target.value)})} /></label>
          <label>{t("服务端每批总量（1–200 MiB）")}<input type="number" required min={1} max={200} step={1}
            value={Math.round(draft.maxBatchBytes / 1024 ** 2)}
            onChange={event => update({maxBatchBytes: Number(event.target.value) * 1024 ** 2})} /></label>
        </div>}
        <div className="actions"><button className="primary" type="submit"
          disabled={busy || conflict || !dirty || draft.allowedFormats.length === 0 || draft.previewEdge < draft.thumbnailEdge}>
          {busy ? t("保存中…") : t("保存上传与浏览设置")}</button></div>
      </fieldset>
    </form>
  </div>;
}
