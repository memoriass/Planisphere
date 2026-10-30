import { t } from "../../locales/i18n";
import { useEffect, useState } from "react";
import { api, ApiError, type MediaDetails } from "../../services/api";
import { Modal } from "../../components/Modal";

export function ArtworkMetadataEditor({ details, close, saved }: {
  details: MediaDetails; close: () => void; saved: (details: MediaDetails) => void;
}) {
  const [title, setTitle] = useState(details.title || "");
  const [creatorName, setCreatorName] = useState(details.creatorName || "");
  const [sourceProvider, setSourceProvider] = useState(details.sourceProvider || "");
  const [sourceId, setSourceId] = useState(details.sourceId || "");
  const [sourceUrl, setSourceUrl] = useState(details.sourceUrl || "");
  const [pageIndex, setPageIndex] = useState(details.pageIndex?.toString() || "");
  const [sourcePublishedAt, setSourcePublishedAt] = useState(details.sourcePublishedAt || "");
  const [error, setError] = useState("");
  const [fields, setFields] = useState<Record<string, string>>({});
  const [conflict, setConflict] = useState(false);
  const [busy, setBusy] = useState(false);
  const dirty = title !== (details.title || "") || creatorName !== (details.creatorName || "") ||
    sourceProvider !== (details.sourceProvider || "") || sourceId !== (details.sourceId || "") || sourceUrl !== (details.sourceUrl || "") ||
    pageIndex !== (details.pageIndex?.toString() || "") || sourcePublishedAt !== (details.sourcePublishedAt || "");
  useEffect(() => {
    const warn = (event: BeforeUnloadEvent) => { if (dirty) { event.preventDefault(); event.returnValue = ""; } };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);
  const nullable = (value: string) => value.trim() || null;
  async function submit(event: React.FormEvent) {
    event.preventDefault();
    setError(""); setFields({}); setConflict(false);
    if (sourcePublishedAt && (!/(Z|[+-]\d{2}:\d{2})$/.test(sourcePublishedAt) || Number.isNaN(Date.parse(sourcePublishedAt)))) {
      setFields({ sourcePublishedAt: t("请输入含时区的 ISO 日期，例如 2026-10-25T10:00:00+08:00。") }); return;
    }
    setBusy(true);
    try {
      const result = await api<MediaDetails>(`/media/${details.id}/metadata`, "PATCH", {
        version: details.metadataVersion, title: nullable(title), creatorName: nullable(creatorName),
        sourceProvider: nullable(sourceProvider), sourceId: nullable(sourceId), sourceUrl: nullable(sourceUrl),
        pageIndex: pageIndex === "" ? null : Number(pageIndex), sourcePublishedAt: nullable(sourcePublishedAt),
      });
      saved(result);
    } catch (reason) {
      setError((reason as Error).message);
      if (reason instanceof ApiError) { setFields(reason.fields); setConflict(reason.status === 409); }
    } finally { setBusy(false); }
  }
  const fieldError = (name: string) => fields[name] ? <span id={`metadata-${name}-error`} className="error">{fields[name]}</span> : null;
  const invalid = (name: string) => ({ "aria-invalid": !!fields[name], "aria-describedby": fields[name] ? `metadata-${name}-error` : undefined });
  return <Modal title={t("编辑作品资料")} description={t("作品作者与上传账号分开。保存后标记为人工确认；原文件名及图片不变。")}
    close={() => { if (!busy && (!dirty || window.confirm(t("舍弃尚未保存的作品资料？")))) close(); }} wide>
    <form className="metadata-form" onSubmit={submit}>
      <label>{t("作品标题")}<input value={title} maxLength={500} onChange={event => setTitle(event.target.value)} {...invalid("title")} />{fieldError("title")}</label>
      <label>{t("作品作者")}<input value={creatorName} maxLength={200} onChange={event => setCreatorName(event.target.value)} {...invalid("creatorName")} />{fieldError("creatorName")}</label>
      <label>{t("来源平台")}<select value={sourceProvider} onChange={event => setSourceProvider(event.target.value as typeof sourceProvider)} {...invalid("sourceProvider")}>
        <option value="">{t("未指定")}</option><option value="pixiv">Pixiv</option><option value="url">{t("网站")}</option><option value="other">{t("其他")}</option>
      </select>{fieldError("sourceProvider")}</label>
      <label>{sourceProvider === "pixiv" ? t("Pixiv 作品 ID") : t("来源作品 ID")}<input value={sourceId} maxLength={128} onChange={event => setSourceId(event.target.value)} {...invalid("sourceId")} />{fieldError("sourceId")}</label>
      <label>{t("原作品链接")}<input type="url" value={sourceUrl} maxLength={2048} pattern="https?://.+" placeholder="https://" onChange={event => setSourceUrl(event.target.value)} {...invalid("sourceUrl")} />{fieldError("sourceUrl")}</label>
      <label>{t("多页索引（从 0 起；未知留空）")}<input type="number" min="0" max="99999" step="1" value={pageIndex} onChange={event => setPageIndex(event.target.value)} {...invalid("pageIndex")} />{fieldError("pageIndex")}</label>
      <label>{t("原作发布时间（含时区；未知留空）")}<input value={sourcePublishedAt} placeholder="2026-10-25T10:00:00+08:00" onChange={event => setSourcePublishedAt(event.target.value)} {...invalid("sourcePublishedAt")} />{fieldError("sourcePublishedAt")}</label>
      {error && <p className="error" role="alert">{error}</p>}
      {conflict && <div className="metadata-conflict"><p>{t("资料已由其他操作更新。当前输入保留，请先核对最新资料。")}</p>
        <button type="button" disabled={busy} onClick={async () => {
          if (!window.confirm(t("舍弃当前输入并重新加载最新作品资料？"))) return;
          setBusy(true);
          try { saved(await api<MediaDetails>(`/media/${details.id}/details?scope=mine`)); } catch (reason) { setError((reason as Error).message); }
          finally { setBusy(false); }
        }}>{t("重新加载最新资料")}</button></div>}
      <div className="actions"><button type="submit" className="primary" disabled={busy || conflict}>{busy ? t("保存中…") : t("确认保存作品资料")}</button></div>
    </form>
  </Modal>;
}
