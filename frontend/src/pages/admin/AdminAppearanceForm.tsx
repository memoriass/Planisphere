import { t } from "../../locales/i18n";
import { useEffect, useRef, useState } from "react";
import { api, type SiteAppearance } from "../../services/api";
import { appearanceStyle } from "../../app/appearance";

export function AdminAppearanceForm({ siteName, headline, overlayOpacity, changed, dirtyChanged }: { siteName: string; headline: string; overlayOpacity: number; changed?: () => void; dirtyChanged: (dirty: boolean) => void }) {
  const [saved, setSaved] = useState<SiteAppearance | null>(null);
  const [color, setColor] = useState("#f5f4ef");
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<string | null>(null);
  const [remove, setRemove] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState(0);
  const input = useRef<HTMLInputElement>(null);
  useEffect(() => {
    let active = true;
    api<SiteAppearance>("/admin/appearance").then(value => {
      if (active) { setSaved(value); setColor(value.color); setError(""); }
    }).catch(e => { if (active) setError(e.message); });
    return () => { active = false; };
  }, [revision]);
  useEffect(() => {
    if (!file) { setPreview(null); return; }
    const url = URL.createObjectURL(file);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [file]);
  const dirty = !!saved && (saved.color !== color || !!file || (remove && !!saved.image));
  useEffect(() => { dirtyChanged(dirty); }, [dirty, dirtyChanged]);
  if (!saved) return error ? <p role="alert" className="error">{error} <button onClick={() => setRevision(v => v + 1)}>{t("重试")}</button></p> : <p>{t("正在加载首页外观…")}</p>;
  const image = remove ? null : preview || saved.image;
  function resetImage() {
    setFile(null); setRemove(true); setSuccess("");
    if (input.current) input.current.value = "";
  }
  return <form className="admin-form" onSubmit={async e => {
    e.preventDefault(); setBusy(true); setError(""); setSuccess("");
    const data = new FormData();
    data.set("color", color); data.set("removeImage", String(remove));
    if (file) data.set("image", file);
    try {
      const result = await api<SiteAppearance>("/admin/appearance", "PATCH", data);
      setSaved(result); setFile(null); setPreview(null); setRemove(false);
      if (input.current) input.current.value = "";
      setSuccess(t("首页背景已保存，访客首页已应用。")); changed?.();
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }}>
    <p className="hint">{t("自定义登录前的整页背景。上传的背景图片会公开显示；预览满意后再按保存。")}</p>
    {error && <p className="error" role="alert">{error}</p>}
    {success && <p className="success-banner" role="status">{success}</p>}
    <fieldset disabled={busy} className="admin-fields">
      <div className="appearance-controls">
        <label>{t("首页底色")}<input type="color" value={/^#[0-9a-fA-F]{6}$/.test(color) ? color : "#f5f4ef"}
          onInput={e => { setColor(e.currentTarget.value); setSuccess(""); }} /></label>
        <label>{t("色码")}<input required type="text" pattern="#[0-9a-fA-F]{6}" maxLength={7} value={color}
          onChange={e => { setColor(e.target.value); setSuccess(""); }} /></label>
      </div>
      <span className="hint">{t("文字会依底色调整明暗")}</span>
      <label>{t("背景图片")}<input ref={input} type="file" accept="image/jpeg,image/png,image/webp" onChange={e => {
        const selected = e.target.files?.[0];
        if (!selected) return;
        if (!['image/jpeg', 'image/png', 'image/webp'].includes(selected.type) || selected.size > 10 * 1024 ** 2) {
          setError(t("请选择 10 MiB 以内的 JPEG、PNG 或 WebP。")); e.target.value = ""; return;
        }
        setError(""); setSuccess(""); setFile(selected); setRemove(false);
      }} /></label>
      <p className="hint">{t("最多 10 MiB／4,000 万像素，保存时会缩至最长边 2560px。图片遮罩强度在本页下方设置。")}</p>
      <div className="appearance-controls">
        <button type="button" disabled={!image} onClick={resetImage}>{t("移除背景图片")}</button>
        <button type="button" onClick={() => { setColor("#f5f4ef"); resetImage(); }}>{t("恢复默认背景")}</button>
      </div>
      <div className="guest-home appearance-preview" style={appearanceStyle({color, image}, overlayOpacity)} aria-label={t("首页背景预览")}>
        <div className="appearance-preview-header">{siteName} <span>{t("探索 登录")}</span></div>
        <div className="appearance-preview-copy"><strong>{headline}</strong></div>
      </div>
      <div className="actions"><button className="primary" type="submit" disabled={!dirty || busy}>{busy ? t("保存中…") : t("保存首页背景")}</button></div>
    </fieldset>
  </form>;
}
