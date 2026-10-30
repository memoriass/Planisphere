import { useEffect, useState } from "react";
import { t, tf } from "../../locales/i18n";
import type { AlphaBackfillCapabilities } from "../../services/api";
import { alphaBackfillApi as service, type AlphaJob, type AlphaPreview, type AlphaPreviewRequest, type AlphaScopeCounts } from "../../services/alpha-backfill-api";
import { UploadAlbumPicker } from "../upload/UploadAlbumPicker";
import { AlphaBackfillItems } from "./AlphaBackfillItems";

const counts = (v: AlphaScopeCounts) => tf("已检测 {0}；未处理 {1}；无法判定 {2}；失败 {3}。", v.known, v.unprocessed, v.unknown, v.failed);
export function AlphaBackfillPanel({capabilities}: {capabilities?: AlphaBackfillCapabilities}) {
  const extended = !!capabilities && capabilities.version >= 2 && capabilities.subtree;
  const [scope, setScope] = useState<"album" | "all">("album");
  const [albumId, setAlbumId] = useState<number | null>(null);
  const [picker, setPicker] = useState(false);
  const [limit, setLimit] = useState(100);
  const [includeUnknown, setUnknown] = useState(false);
  const [includeFailed, setFailed] = useState(false);
  const [preview, setPreview] = useState<AlphaPreview | null>(null);
  const [approved, setApproved] = useState(false);
  const [jobs, setJobs] = useState<AlphaJob[]>([]);
  const [jobCursors, setJobCursors] = useState<(string | null)[]>([null]);
  const [nextJob, setNextJob] = useState<string | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [action, setAction] = useState<"cancel" | "resume" | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const [revision, setRevision] = useState(0);
  const job = jobs.find(item => item.id === selected);
  const clear = () => {setPreview(null); setApproved(false); setStatus("");};
  const update = (value: AlphaJob) => {setJobs(items => [value, ...items.filter(item => item.id !== value.id)]); setSelected(value.id);};
  useEffect(() => {
    let active = true;
    service.jobs(jobCursors.at(-1) ?? null).then(result => {if (active) {setJobs(result.items); setNextJob(result.next); setSelected(id => result.items.some(item => item.id === id) ? id : result.items[0]?.id || null);}})
      .catch(reason => {if (active) setError((reason as Error).message);});
    return () => {active = false;};
  }, [revision, jobCursors]);
  useEffect(() => {
    if (!job || !["queued", "running"].includes(job.status)) return;
    let active = true;
    const timer = window.setInterval(() => {
      if (document.hidden) return;
      service.detail(job.id).then(value => {if (active) setJobs(items => items.map(item => item.id === value.id ? value : item));})
        .catch(reason => {if (active) {setError((reason as Error).message); window.clearInterval(timer);}});
    }, 3000);
    return () => {active = false; window.clearInterval(timer);};
  }, [job?.id, job?.status]);
  async function requestPreview(request: AlphaPreviewRequest) {
    setBusy(true); setError(""); clear();
    try {setPreview(await service.preview(request));} catch (reason) {setError((reason as Error).message);} finally {setBusy(false);}
  }
  async function refresh() {
    if (!selected) {setRevision(value => value + 1); return;}
    setBusy(true); setError("");
    try {update(await service.detail(selected));} catch (reason) {setError((reason as Error).message);} finally {setBusy(false);}
  }
  return <section className="account-section alpha-backfill" aria-labelledby="alpha-backfill-heading">
    <h2 className="account-section-title" id="alpha-backfill-heading">{t("旧图片透明属性检测")}</h2>
    <p className="hint">{extended ? t("检测本人已就绪的原图，不会改写原图。默认只选择尚未处理的图片；无法判定和失败的图片须另外选择。") : t("只检测本人已就绪且状态未知的原图；不会改写原图。每批最多 500 张，失败项目仍保持未知。")}</p>
    {error && <p className="error" role="alert">{error} <button type="button" onClick={() => {setError(""); void refresh();}}>{t("重试读取")}</button></p>}
    {status && <p role="status">{status}</p>}
    {extended && <div className="alpha-backfill-options">
      <label>{t("检测范围")}<select value={scope} onChange={event => {setScope(event.target.value as "album" | "all"); clear();}}><option value="album">{t("指定相册及子相册")}</option><option value="all">{t("我的全部相册")}</option></select></label>
      {scope === "album" && <div><button type="button" onClick={() => setPicker(true)}>{t("选择检测相册")}</button>{albumId && <span> {tf("相册 ID：{0}", albumId)}</span>}</div>}
      <label className="transparency-checkbox"><input type="checkbox" checked={includeUnknown} onChange={event => {setUnknown(event.target.checked); clear();}} />{t("包含无法判定的图片")}</label>
      <label className="transparency-checkbox"><input type="checkbox" checked={includeFailed} onChange={event => {setFailed(event.target.checked); clear();}} />{t("包含检测失败的图片")}</label>
    </div>}
    <label>{t("本批最多检测张数")}<input type="number" min="1" max="500" step="1" value={limit} onChange={event => {setLimit(Number(event.target.value)); clear();}} /></label>
    <div className="actions"><button type="button" disabled={busy || !Number.isInteger(limit) || limit < 1 || limit > 500 || (extended && scope === "album" && !albumId)} onClick={() => void requestPreview(extended ? {limit, ...(scope === "album" && albumId ? {albumId} : {}), includeUnknown, includeFailed} : {limit})}>{t("预览待检测图片")}</button></div>
    {preview && <div className="alpha-backfill-preview">
      {extended && <><p>{preview.albumId ? tf("检测范围：相册 {0} 及其子相册。", preview.albumId) : t("检测范围：我的全部相册。")}</p>{preview.scopeCounts && <p>{t("预览时的范围统计：")}{counts(preview.scopeCounts)}</p>}
        <p>{tf("包含无法判定：{0}；包含失败：{1}。", t(preview.includeUnknown ? "是" : "否"), t(preview.includeFailed ? "是" : "否"))}</p></>}
      <p>{tf("本批 {0} 张；本批以外仍有 {1} 张符合条件。", preview.mediaCount, preview.remainingUnknown)}</p>
      <p className="hint">{tf("预览有效至：{0}", new Date(preview.expiresAt).toLocaleString())}</p>
      {!!preview.mediaIds.length && <details><summary>{t("查看本批图片 ID")}</summary><p>{preview.mediaIds.join("、")}</p></details>}
      {extended && <label className="transparency-checkbox"><input type="checkbox" checked={approved} onChange={event => setApproved(event.target.checked)} />{t("我已检查检测范围和本批数量")}</label>}
      <button type="button" className="primary" disabled={busy || !preview.mediaCount || (extended && !approved)} onClick={async () => {
        setBusy(true); setError(""); try {const value = await service.confirm(preview.previewId); update({...value, id: value.jobId}); clear(); setStatus(t("检测任务已建立。"));} catch (reason) {setError((reason as Error).message); clear();} finally {setBusy(false);}
      }}>{t("确认建立检测任务")}</button>
    </div>}
    {!!jobs.length && <div className="alpha-backfill-job"><h3>{t("检测任务")}</h3>
      {extended && <label>{t("最近任务")}<select value={selected || ""} onChange={event => {setSelected(event.target.value); setAction(null);}}>{jobs.map(item => <option key={item.id} value={item.id}>{new Date(item.createdAt).toLocaleString()} · {t(item.status)}</option>)}</select></label>}
      {extended && <div className="actions">{jobCursors.length > 1 && <button type="button" onClick={() => {setJobCursors(value => value.slice(0, -1)); setAction(null);}}>{t("上一页任务")}</button>}
        {nextJob && <button type="button" onClick={() => {setJobCursors(value => [...value, nextJob]); setAction(null);}}>{t("下一页任务")}</button>}</div>}
      {job && <><p>{tf("状态：{0}；完成 {1} / {2}，失败 {3}，待处理 {4}。", t(job.status), job.completed, job.total, job.failed, job.pending)}</p>
        {extended && <><p>{tf("无法判定 {0}；已取消 {1}。", job.unknown ?? 0, job.cancelled ?? 0)}</p>{job.scopeCountsAtPreview && <p className="hint">{t("预览时的范围统计：")}{counts(job.scopeCountsAtPreview)}</p>}</>}
        <div className="actions"><button type="button" disabled={busy} onClick={() => void refresh()}>{t("刷新进度")}</button>
          {["queued", "running"].includes(job.status) && <button type="button" disabled={busy} onClick={() => setAction("cancel")}>{t("取消未开始项目")}</button>}
          {extended && capabilities?.resume && job.status === "cancelled" && <button type="button" disabled={busy} onClick={() => setAction("resume")}>{t("恢复未开始项目")}</button>}
          {extended && capabilities?.cursor && job.nextAfter != null && job.batchLimit && ["completed", "partial"].includes(job.status) && <button type="button" disabled={busy} onClick={() => void requestPreview({limit: job.batchLimit!, ...(job.albumId ? {albumId: job.albumId} : {}), ...(job.mediaId ? {mediaId: job.mediaId} : {}), after: job.nextAfter!, includeUnknown: !!job.includeUnknown, includeFailed: !!job.includeFailed})}>{t("预览下一批")}</button>}
        </div>
        {action && <div className="alpha-backfill-preview"><p>{action === "cancel" ? t("确认取消此任务尚未开始的图片？正在处理的图片可能完成。") : t("确认恢复此任务中仍符合条件的未开始图片？")}</p>
          <button type="button" className="primary" disabled={busy} onClick={async () => {setBusy(true); setError(""); try {update(await service.action(job.id, action)); setAction(null); setStatus(t("任务状态已更新。"));} catch (reason) {setError((reason as Error).message);} finally {setBusy(false);}}}>{t("确认")}</button><button type="button" onClick={() => setAction(null)}>{t("返回")}</button></div>}
        {extended ? <AlphaBackfillItems key={job.id} job={job} /> : !!job.errors?.length && <details><summary>{t("失败项目")}</summary><ul>{job.errors.map(item => <li key={item.mediaId}>{tf("图片 {0}：{1}", item.mediaId, item.message || "")}</li>)}</ul></details>}
      </>}
    </div>}
    {picker && <UploadAlbumPicker allowCreate={false} title={t("选择检测相册")} description={t("选择本人相册，检测范围包含其子相册。")} close={() => setPicker(false)} choose={id => {setAlbumId(id); setPicker(false); clear();}} />}
  </section>;
}
