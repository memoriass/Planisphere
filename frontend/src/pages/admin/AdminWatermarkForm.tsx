import { useEffect, useState } from "react";
import { api, apiBlob, ApiError } from "../../services/api";
import { t } from "../../locales/i18n";

type WatermarkValues = { enabled: boolean; text: string; position: "top_left" | "top_right" | "bottom_left" | "bottom_right" | "center";
  opacity: number; fontSize: number };
type WatermarkSettings = { version: number; values: WatermarkValues; effective: "new_variants" };

export function AdminWatermarkForm({ dirtyChanged }: { dirtyChanged: (dirty: boolean) => void }) {
  const [saved, setSaved] = useState<WatermarkSettings | null>(null);
  const [draft, setDraft] = useState<WatermarkValues | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<{ url: string; signature: string } | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [conflict, setConflict] = useState(false);
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    let active = true;
    api<WatermarkSettings>("/admin/settings/watermark").then(result => {
      if (active) { setSaved(result); setDraft(current => current ?? result.values); setError(""); setConflict(false); }
    }).catch(reason => { if (active) setError((reason as Error).message); });
    return () => { active = false; };
  }, [revision]);
  useEffect(() => () => { if (preview) URL.revokeObjectURL(preview.url); }, [preview]);
  const dirty = !!saved && !!draft && JSON.stringify(saved.values) !== JSON.stringify(draft);
  useEffect(() => { dirtyChanged(dirty); }, [dirty, dirtyChanged]);
  const signature = JSON.stringify(draft);
  const update = (patch: Partial<WatermarkValues>) => { setDraft(current => current && { ...current, ...patch }); setPreview(null); setNotice(""); };
  if (!saved || !draft) return <section className="admin-form">
    <h2 className="admin-form-subtitle">{t("衍生图片水印")}</h2>
    {error ? <p className="error" role="alert">{error} <button type="button" onClick={() => setRevision(value => value + 1)}>{t("重试")}</button></p>
      : <p role="status">{t("正在读取水印设置…")}</p>}
  </section>;
  return <section className="admin-form" aria-labelledby="admin-watermark-heading">
    <h2 className="admin-form-subtitle" id="admin-watermark-heading">{t("衍生图片水印")}</h2>
    <p className="hint">{t("只影响之后生成的缩略图和预览图。原图下载及原图哈希保持不变；现有衍生图需另行重建。")}</p>
    {error && <p className="error" role="alert">{error}</p>}
    {notice && <p className="success-banner" role="status">{notice}</p>}
    {conflict && <button type="button" onClick={() => { setRevision(value => value + 1); setPreview(null); }}>
      {t("重读最新版本并保留草稿")}</button>}
    <div className="admin-fields">
      <label className="admin-checkbox-label"><input type="checkbox" checked={draft.enabled}
        onChange={event => update({enabled: event.target.checked})} />{t("启用水印")}</label>
      <label>{t("水印文字（最多 120 字）")}<input maxLength={120} value={draft.text}
        onChange={event => update({text: event.target.value})} /></label>
      <div className="homepage-action-fields">
        <label>{t("水印位置")}<select value={draft.position}
          onChange={event => update({position: event.target.value as WatermarkValues["position"]})}>
          <option value="top_left">{t("左上")}</option><option value="top_right">{t("右上")}</option>
          <option value="bottom_left">{t("左下")}</option><option value="bottom_right">{t("右下")}</option>
          <option value="center">{t("居中")}</option>
        </select></label>
        <label>{t("不透明度（1–100%）")}<input type="number" min={1} max={100} step={1} value={draft.opacity}
          onChange={event => update({opacity: Number(event.target.value)})} /></label>
        <label>{t("字号（12–96）")}<input type="number" min={12} max={96} step={1} value={draft.fontSize}
          onChange={event => update({fontSize: Number(event.target.value)})} /></label>
      </div>
      <label>{t("预览测试图片")}<input type="file" accept="image/png,image/jpeg,image/webp,image/gif"
        onChange={event => { setFile(event.target.files?.[0] ?? null); setPreview(null); }} /></label>
      <div className="actions"><button type="button" disabled={busy || !file || draft.enabled && !draft.text.trim()}
        onClick={async () => {
          if (!file) return;
          setBusy(true); setError(""); setNotice("");
          try {
            const form = new FormData(); form.set("file", file); form.set("values", JSON.stringify(draft));
            const blob = await apiBlob("/admin/settings/watermark/preview", form);
            setPreview({url: URL.createObjectURL(blob), signature});
          } catch (reason) { setError((reason as Error).message); }
          finally { setBusy(false); }
        }}>{t("生成衍生水印预览")}</button></div>
      {preview && <div className="watermark-preview"><img src={preview.url} alt={t("按当前草稿生成的水印预览图")} />
        <p>{t("预览只生成衍生 WebP，不保存设置或修改原图。")}</p></div>}
      {preview?.signature === signature && dirty && <div className="personal-trash-confirm">
        <p>{t("确认保存上方设置？保存后只应用于新生成的衍生图。")}</p>
        <button className="primary" type="button" disabled={busy || conflict} onClick={async () => {
          setBusy(true); setError("");
          try {
            const result = await api<WatermarkSettings>("/admin/settings/watermark", "PATCH",
              {version: saved.version, values: draft, confirm: true});
            setSaved(result); setDraft(result.values); setPreview(null); setNotice(t("水印设置已保存。"));
          } catch (reason) {
            setError((reason as Error).message);
            if (reason instanceof ApiError && reason.status === 409) setConflict(true);
          } finally { setBusy(false); }
        }}>{busy ? t("保存中…") : t("确认保存水印设置")}</button>
      </div>}
    </div>
  </section>;
}
