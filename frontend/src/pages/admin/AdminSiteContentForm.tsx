import { t } from "../../locales/i18n";
import { useEffect, useState } from "react";
import { api, ApiError, type SiteContentSettings, type SiteContentValues } from "../../services/api";
import { Modal } from "../../components/Modal";
import { SiteAnnouncement } from "../landing/SitePublicContent";

export function AdminSiteContentForm({ changed, dirtyChanged }: {
  changed: () => void; dirtyChanged: (dirty: boolean) => void;
}) {
  const [saved, setSaved] = useState<SiteContentSettings | null>(null);
  const [draft, setDraft] = useState<SiteContentValues | null>(null);
  const [previewHtml, setPreviewHtml] = useState("");
  const [previewedMarkdown, setPreviewedMarkdown] = useState<string | null>(null);
  const [previewBusy, setPreviewBusy] = useState(false);
  const [previewError, setPreviewError] = useState("");
  const [busy, setBusy] = useState(false);
  const [conflict, setConflict] = useState(false);
  const [confirmReload, setConfirmReload] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    let active = true;
    setError("");
    api<SiteContentSettings>("/admin/settings/site-content")
      .then(result => { if (active) {
        setSaved(result); setDraft(result.values); setConflict(false);
        setPreviewHtml(""); setPreviewedMarkdown(null); setPreviewError("");
      } })
      .catch(reason => { if (active) setError((reason as Error).message); });
    return () => { active = false; };
  }, [revision]);
  const dirty = !!saved && !!draft && JSON.stringify(saved.values) !== JSON.stringify(draft);
  useEffect(() => { dirtyChanged(dirty); }, [dirty, dirtyChanged]);
  const update = (patch: Partial<SiteContentValues>) => {
    setSuccess("");
    setDraft(current => current ? { ...current, ...patch } : current);
  };
  if (!saved || !draft) return error ? <p role="alert" className="error">{t("站点内容尚未可读：")}{error}
    <button type="button" onClick={() => setRevision(value => value + 1)}>{t("重试")}</button></p>
    : <p role="status">{t("正在加载站点内容…")}</p>;
  return <section className="admin-form" aria-label={t("网页信息、页尾与公告")}>
    <h2 className="admin-form-subtitle">{t("网页信息、页尾与公告")}</h2>
    <form className="admin-form" onSubmit={async event => {
      event.preventDefault(); setBusy(true); setError(""); setSuccess("");
      try {
        const result = await api<SiteContentSettings>("/admin/settings/site-content", "PATCH", {
          version: saved.version, values: draft,
        });
        setSaved(result); setDraft(result.values); setConflict(false);
        setPreviewHtml(""); setPreviewedMarkdown(null);
        setSuccess(result.values.announcementEnabled
          ? t("设置已保存。公告已启用，访客刷新页面后可见。")
          : t("设置已保存。公告保持关闭，访客不可见。"));
        changed();
      } catch (reason) {
        setError(reason instanceof ApiError && reason.status === 409
          ? t("这些内容已在别处更新；当前草稿仍保留。请核对后重新加载。") : (reason as Error).message);
        if (reason instanceof ApiError && reason.status === 409) setConflict(true);
      } finally { setBusy(false); }
    }}>
      {error && <p role="alert" className="error">{error}</p>}
      {success && <p role="status" className="success-banner">{success}</p>}
      {conflict && <button type="button" onClick={() => setConfirmReload(true)}>{t("重新加载最新设置")}</button>}
      <fieldset className="admin-fields" disabled={busy || conflict}>
        <label>{t("网页关键词（可留空）")}<input maxLength={250} value={draft.keywords}
          onChange={event => update({ keywords: event.target.value })} /></label>
        <p className="hint">{t("多个词用逗号分隔。关键词写入网页信息，不显示在页面正文，也不保证搜索引擎收录。")}</p>
        <label>{t("备案号（可留空）")}<input maxLength={100} value={draft.filingNumber}
          onChange={event => update({ filingNumber: event.target.value })} /></label>
        <p className="hint">{t("填写后作为普通文字显示在页尾；留空时不显示。")}</p>
        <div className="homepage-action-fields">
          <label>{t("页尾链接文字（可留空）")}<input maxLength={120} required={!!draft.footerLinkUrl}
            placeholder={t("例如：关于本站")} value={draft.footerLinkLabel} onChange={event => update({ footerLinkLabel: event.target.value })} /></label>
          <label>{t("页尾链接地址（可留空）")}<input type="url" pattern="https?://.+" maxLength={2048}
            required={!!draft.footerLinkLabel} placeholder="https://example.com"
            value={draft.footerLinkUrl} onChange={event => update({ footerLinkUrl: event.target.value })} /></label>
        </div>
        <p className="hint">{t("文字和地址需要一起填写，地址以 http:// 或 https:// 开头；两项都留空时不显示链接。")}</p>
        <h3 className="admin-form-subtitle">{t("站点公告")}</h3>
        <label className="admin-checkbox-label"><input type="checkbox" checked={draft.announcementEnabled}
          onChange={event => update({ announcementEnabled: event.target.checked })} />{t("在公开页面显示公告")}</label>
        <p className="hint">{t("开启后在网站页面顶部显示；关闭时保留内容，访客看不到。启用前需填写公告内容。")}</p>
        <label>{t("公告内容")}<textarea rows={7} maxLength={4000} required={draft.announcementEnabled}
          placeholder={t("例如：\n# 站点公告\n这里写公告内容。")} value={draft.announcementMarkdown}
          onChange={event => { update({ announcementMarkdown: event.target.value }); setPreviewedMarkdown(null); setPreviewError(""); }} /></label>
        <p className="hint">{t("可用 # 写标题、- 写列表、**文字** 加粗、*文字* 倾斜；链接须用完整 http(s) 地址。图片、网页代码和自定义样式不会显示。")}</p>
        <div className="actions"><button type="button" disabled={previewBusy || !draft.announcementMarkdown.trim()}
          onClick={async () => {
            setPreviewBusy(true); setPreviewError(""); setPreviewedMarkdown(null);
            try {
              const result = await api<{ html: string }>("/admin/settings/site-content/preview", "POST", { markdown: draft.announcementMarkdown });
              setPreviewHtml(result.html); setPreviewedMarkdown(draft.announcementMarkdown);
            } catch (reason) { setPreviewError((reason as Error).message); }
            finally { setPreviewBusy(false); }
          }}>{previewBusy ? t("正在生成预览…") : t("预览当前公告（不保存）")}</button></div>
        {previewError && <p role="alert" className="error">{t("预览失败：")}{previewError}</p>}
        {previewedMarkdown === draft.announcementMarkdown && previewHtml && <div className="site-content-preview">
          <p className="hint">{t("这只是当前编辑内容的预览，尚未保存，也不会向访客展示。")}</p>
          <SiteAnnouncement html={previewHtml} preview />
        </div>}
        <div className="actions"><button type="submit" className="primary" disabled={!dirty || busy || previewBusy || conflict}>
          {busy ? t("保存中…") : t("保存网页信息、页尾与公告")}</button></div>
      </fieldset>
    </form>
    {confirmReload && <Modal title={t("重新加载站点内容")} description={t("重新加载会舍弃当前未保存的搜索、页尾和公告修改。")}
      close={() => setConfirmReload(false)}>
      <div className="actions"><button type="button" onClick={() => setConfirmReload(false)}>{t("继续编辑")}</button>
        <button type="button" className="primary" onClick={() => { setConfirmReload(false); setRevision(value => value + 1); }}>{t("舍弃修改并重新加载")}</button></div>
    </Modal>}
  </section>;
}
