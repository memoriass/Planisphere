import { t } from "../../locales/i18n";
import { useEffect, useRef, useState } from "react";
import { api, ApiError, type BrandingSettings, type SettingsSection, type SiteAppearance } from "../../services/api";
import { appearanceStyle } from "../../app/appearance";
import defaultLogo from "../../assets/planisphere-plana.png";

export function AdminBrandingForm({ mode, appearance, siteName, changed, dirtyChanged }: {
  mode: "identity" | "overlay"; appearance?: SiteAppearance; siteName: string; changed: () => void; dirtyChanged: (dirty: boolean) => void;
}) {
  const [saved, setSaved] = useState<SettingsSection<BrandingSettings> | null>(null);
  const [draft, setDraft] = useState<BrandingSettings | null>(null);
  const [logoFile, setLogoFile] = useState<File | null>(null);
  const [faviconFile, setFaviconFile] = useState<File | null>(null);
  const [logoPreview, setLogoPreview] = useState<string | null>(null);
  const [faviconPreview, setFaviconPreview] = useState<string | null>(null);
  const [removeLogo, setRemoveLogo] = useState(false);
  const [removeFavicon, setRemoveFavicon] = useState(false);
  const logoInput = useRef<HTMLInputElement>(null);
  const faviconInput = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [conflict, setConflict] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    let active = true;
    setError("");
    api<SettingsSection<BrandingSettings>>("/admin/settings/branding")
      .then(result => { if (active) { setSaved(result); setDraft(result.values); setConflict(false); } })
      .catch(reason => { if (active) setError(reason.message); });
    return () => { active = false; };
  }, [revision]);
  useEffect(() => {
    if (!logoFile) { setLogoPreview(null); return; }
    const url = URL.createObjectURL(logoFile);
    setLogoPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [logoFile]);
  useEffect(() => {
    if (!faviconFile) { setFaviconPreview(null); return; }
    const url = URL.createObjectURL(faviconFile);
    setFaviconPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [faviconFile]);
  const dirty = !!saved && !!draft && (mode === "overlay"
    ? saved.values.overlayOpacity !== draft.overlayOpacity
    : saved.values.defaultLocale !== draft.defaultLocale || saved.values.timeZone !== draft.timeZone ||
      !!logoFile || !!faviconFile || removeLogo || removeFavicon);
  useEffect(() => { dirtyChanged(dirty); }, [dirty, dirtyChanged]);
  const update = (patch: Partial<BrandingSettings>) => setDraft(current => current ? { ...current, ...patch } : current);
  function validateFile(file: File): boolean {
    if (!["image/jpeg", "image/png", "image/webp"].includes(file.type) || file.size > 5 * 1024 ** 2) {
      setError(t("请选择 5 MiB 以内的 JPEG、PNG 或 WebP 图片。")); return false;
    }
    setError(""); setSuccess(""); return true;
  }
  if (!saved || !draft) return error ? <p role="alert" className="error">{t("品牌设置尚未可读：")}{error}
    <button type="button" onClick={() => setRevision(value => value + 1)}>{t("重试")}</button></p> : <p role="status">{t("正在加载品牌设置…")}</p>;
  const logo = removeLogo ? defaultLogo : logoPreview || saved.values.logo || defaultLogo;
  const favicon = removeFavicon ? defaultLogo : faviconPreview || saved.values.favicon || defaultLogo;
  return <div className="admin-form">
    <h2 className="admin-form-subtitle">{mode === "overlay" ? t("首页图片遮罩") : t("品牌与语言")}</h2>
    {mode === "identity" && <p className="hint">{t("顶栏 Logo 与浏览器小图标会公开显示；替换或移除只在保存后生效。图片接受 JPEG、PNG、WebP，最多 5 MiB／1,600 万像素。")}</p>}
    <form className="admin-form" onSubmit={async event => {
      event.preventDefault(); setBusy(true); setError(""); setSuccess("");
      try {
        const latest = await api<SettingsSection<BrandingSettings>>("/admin/settings/branding");
        const ownFieldsChanged = mode === "overlay"
          ? latest.values.overlayOpacity !== saved.values.overlayOpacity
          : latest.values.defaultLocale !== saved.values.defaultLocale ||
            latest.values.timeZone !== saved.values.timeZone ||
            latest.values.logo !== saved.values.logo || latest.values.favicon !== saved.values.favicon;
        if (latest.version !== saved.version && ownFieldsChanged)
          throw new ApiError(t("这些设置已被其他人修改。当前草稿仍保留；请确认后重新加载。"), 409);
        const data = new FormData();
        data.set("version", String(latest.version));
        data.set("defaultLocale", mode === "identity" ? draft.defaultLocale : latest.values.defaultLocale);
        data.set("timeZone", mode === "identity" ? draft.timeZone : latest.values.timeZone);
        data.set("overlayOpacity", String(mode === "overlay" ? draft.overlayOpacity : latest.values.overlayOpacity));
        if (mode === "identity") {
          if (logoFile) data.set("logo", logoFile);
          if (faviconFile) data.set("favicon", faviconFile);
          if (removeLogo) data.set("removeLogo", "true");
          if (removeFavicon) data.set("removeFavicon", "true");
        }
        const result = await api<SettingsSection<BrandingSettings>>("/admin/settings/branding", "PATCH", data);
        setSaved(result); setDraft(result.values); setLogoFile(null); setFaviconFile(null);
        setRemoveLogo(false); setRemoveFavicon(false); setConflict(false);
        if (logoInput.current) logoInput.current.value = "";
        if (faviconInput.current) faviconInput.current.value = "";
        setSuccess(mode === "overlay" ? t("首页图片遮罩已保存。") : t("品牌与语言已保存，公开页面将应用新设置。"));
        changed();
      } catch (reason) {
        setError((reason as Error).message);
        if (reason instanceof ApiError && reason.status === 409) setConflict(true);
      } finally { setBusy(false); }
    }}>
      {error && <p role="alert" className="error">{error}</p>}
      {success && <p role="status" className="success-banner">{success}</p>}
      {conflict && <button type="button" onClick={() => { if (window.confirm(t("舍弃当前修改并重新读取最新设置？"))) {
        setLogoFile(null); setFaviconFile(null); setRemoveLogo(false); setRemoveFavicon(false);
        if (logoInput.current) logoInput.current.value = "";
        if (faviconInput.current) faviconInput.current.value = "";
        setRevision(value => value + 1);
      } }}>{t("重新加载最新设置")}</button>}
      <fieldset className="admin-fields" disabled={busy || conflict}>
        {mode === "identity" && <>
        <label>{t("站点默认语言（访客回退）")}<input required maxLength={16} pattern="[a-z]{2,3}(-[A-Z]{2})?"
          value={draft.defaultLocale} onChange={event => update({ defaultLocale: event.target.value })} /></label>
        <p className="hint">{t("例如 zh-CN。访客未选择语言时使用站点默认值；个人选择优先。日期和数字随当前语言，时区由下方设置决定。")}</p>
        <label>{t("站点时区")}<input required maxLength={64} placeholder="Asia/Taipei"
          value={draft.timeZone} onChange={event => update({ timeZone: event.target.value })} /></label>
        <p className="hint">{t("例如 Asia/Taipei，用于显示站点日期和时间。")}</p>
        </>}
        {mode === "overlay" && <>
        <label>{t("首页背景图片遮罩（")}{draft.overlayOpacity}%）<input type="range" min={0} max={100} step={1}
          value={draft.overlayOpacity} onChange={event => update({ overlayOpacity: Number(event.target.value) })} /></label>
        <div className="guest-home appearance-preview" style={appearanceStyle(appearance, draft.overlayOpacity)} aria-label={t("首页遮罩预览")}>
          <div className="appearance-preview-header">{siteName}</div>
          <div className="appearance-preview-copy"><strong>{t("首页图片遮罩预览")}</strong></div>
        </div>
        </>}
        {mode === "identity" && <div className="branding-assets">
          <div className="branding-asset"><h2 className="admin-form-subtitle">{t("顶栏 Logo")}</h2>
            <img src={logo} alt={t("Logo 预览")} />
            <label>{t("替换 Logo")}<input ref={logoInput} type="file" accept="image/jpeg,image/png,image/webp"
              onChange={event => { const file = event.target.files?.[0]; if (!file) return;
                if (validateFile(file)) { setLogoFile(file); setRemoveLogo(false); } else event.target.value = ""; }} /></label>
            <button type="button" disabled={!saved.values.logo && !logoFile} onClick={() => {
              setLogoFile(null); setRemoveLogo(!!saved.values.logo); if (logoInput.current) logoInput.current.value = "";
            }}>{t("移除自定义 Logo／恢复默认")}</button>
          </div>
          <div className="branding-asset"><h2 className="admin-form-subtitle">{t("浏览器小图标")}</h2>
            <img src={favicon} alt={t("浏览器小图标预览")} />
            <label>{t("替换浏览器小图标")}<input ref={faviconInput} type="file" accept="image/jpeg,image/png,image/webp"
              onChange={event => { const file = event.target.files?.[0]; if (!file) return;
                if (validateFile(file)) { setFaviconFile(file); setRemoveFavicon(false); } else event.target.value = ""; }} /></label>
            <button type="button" disabled={!saved.values.favicon && !faviconFile} onClick={() => {
              setFaviconFile(null); setRemoveFavicon(!!saved.values.favicon); if (faviconInput.current) faviconInput.current.value = "";
            }}>{t("移除自定义图标／恢复默认")}</button>
          </div>
        </div>}
        <div className="actions"><button className="primary" type="submit" disabled={!dirty || busy || conflict}>
          {busy ? t("保存中…") : mode === "overlay" ? t("保存首页遮罩") : t("保存品牌与语言")}</button></div>
      </fieldset>
    </form>
  </div>;
}
