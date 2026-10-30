import { useEffect, useState } from "react";
import { Modal } from "../../components/Modal";
import { t, tf } from "../../locales/i18n";
import { api, albumsUrl, type AlbumPage, type Photo } from "../../services/api";
import { backgroundRemovalApi as removal, type BackgroundRemovalJob, type BackgroundRemovalStatus } from "../../services/background-removal-api";
import { UploadAlbumPicker } from "../upload/UploadAlbumPicker";
import { formatSiteDate, useBranding } from "../../app/branding";

export function BackgroundRemoval({photo, open, signedIn, close}: {photo: Photo; open: boolean; signedIn: boolean; close: () => void}) {
  const branding = useBranding();
  const [availability, setAvailability] = useState<BackgroundRemovalStatus | null>(null);
  const [job, setJob] = useState<BackgroundRemovalJob | null>(null);
  const [loadingJobs, setLoadingJobs] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState(0);
  const [picker, setPicker] = useState(false);
  const [targetId, setTargetId] = useState<number | null>(null);
  const [target, setTarget] = useState<AlbumPage | null>(null);
  const [checker, setChecker] = useState(true);
  const [savedId, setSavedId] = useState<number | null>(null);
  useEffect(() => {
    if (!open || !signedIn) return;
    let active = true;
    setAvailability(null); setError("");
    removal.status().then(value => {if (active) setAvailability(value);}).catch(reason => {if (active) setError((reason as Error).message);});
    return () => {active = false;};
  }, [open, signedIn, revision]);
  useEffect(() => {
    if (!open || !signedIn || photo.animated === true) return;
    let active = true;
    setLoadingJobs(true);
    removal.recent(photo.id).then(value => {if (active) setJob(value.items[0] || null);})
      .catch(reason => {if (active) setError((reason as Error).message);})
      .finally(() => {if (active) setLoadingJobs(false);});
    return () => {active = false;};
  }, [open, signedIn, photo.id, photo.animated, revision]);
  useEffect(() => {
    if (!open || !job || !["queued", "processing"].includes(job.status)) return;
    let active = true;
    const timer = window.setInterval(() => {
      if (document.hidden) return;
      removal.job(job.id).then(value => {if (active) setJob(value);}).catch(reason => {if (active) {setError((reason as Error).message); window.clearInterval(timer);}});
    }, 5000);
    return () => {active = false; window.clearInterval(timer);};
  }, [open, job?.id, job?.status, revision]);
  useEffect(() => {
    if (!open || !job?.id) return;
    let active = true;
    removal.job(job.id).then(value => {if (active) setJob(value);}).catch(reason => {if (active) setError((reason as Error).message);});
    return () => {active = false;};
  }, [open, job?.id]);
  useEffect(() => {
    if (!targetId) return;
    let active = true;
    setTarget(null); setError("");
    api<AlbumPage>(albumsUrl(targetId, "mine", null, 1)).then(value => {if (active) setTarget(value);}).catch(reason => {if (active) setError((reason as Error).message);});
    return () => {active = false;};
  }, [targetId]);
  async function refreshJob() {
    if (!job) {setRevision(value => value + 1); return;}
    setBusy(true); setError("");
    try {setJob(await removal.job(job.id)); setRevision(value => value + 1);} catch (reason) {setError((reason as Error).message);} finally {setBusy(false);}
  }
  async function downloadResult(id: string) {
    setBusy(true); setError("");
    try {
      const response = await fetch(removal.download(id), {credentials: "same-origin", cache: "no-store"});
      if (!response.ok) throw new Error(t("下载失败，请重试。"));
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = url; link.download = `cutout-${photo.id}.png`; document.body.appendChild(link); link.click(); link.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 60000);
      try {setJob(await removal.job(id));} catch (reason) {setError(`${t("已准备下载，但无法刷新保留时间：")}${(reason as Error).message}`);}
    } catch (reason) {setError((reason as Error).message);} finally {setBusy(false);}
  }
  if (!open) return null;
  return <>
    <Modal title={t("二次元抠图（试用）")} description={t("在本机处理图片，生成透明 PNG；原图会保留。") } close={close} wide>
      {!signedIn ? <p>{t("请先登录后移除背景。")}</p> : photo.animated === true ? <p>{t("暂不支持移除动画背景。")}</p> : <>
        {error && <p className="error" role="alert">{error} <button type="button" disabled={busy} onClick={() => void refreshJob()}>{t("重试读取")}</button></p>}
        {(!availability || loadingJobs) && !error && <p role="status">{t("正在检查本机处理服务…")}</p>}
        {availability && !availability.available && <p role="status">{t("本机抠图暂不可用。")}{availability.reason && <> {availability.reason}</>}</p>}
        {availability?.available && !loadingJobs && !job && !error && <div className="actions"><button type="button" className="primary" disabled={busy} onClick={async () => {
          setBusy(true); setError("");
          try {const result = await removal.start(photo.id); setJob({id: result.jobId, status: result.status as BackgroundRemovalJob["status"]});}
          catch (reason) {setError((reason as Error).message);} finally {setBusy(false);}
        }}>{t("开始移除背景")}</button></div>}
        {job && ["queued", "processing"].includes(job.status) && <div role="status"><p>{job.status === "queued" ? t("正在排队处理…") : t("正在移除背景…")}</p><p className="hint">{t("本机后台处理可能较慢；可以关闭窗口继续浏览，返回后查看结果。")}</p></div>}
        {job?.status === "failed" && <p className="error" role="alert">{t("移除背景失败。")}{job.error && <> {job.error}</>}</p>}
        {job?.status === "expired" && <p role="status">{t("处理结果已过期，请重新开始。")}</p>}
        {job && ["failed", "expired"].includes(job.status) && <button type="button" onClick={() => {setJob(null); setError("");}}>{t("重新开始")}</button>}
        {job?.status === "ready" && <div className="background-removal-result">
          <p className="hint">{t("请检查发丝、肢体及细小配件，确认后再下载或另存；结果也可能保留部分背景。")}</p>
          {job.expiresAt && <p className="hint">{tf("临时结果保留至 {0}；下载或另存会延长保留时间。", formatSiteDate(job.expiresAt, branding, {dateStyle: "medium", timeStyle: "short"}))}</p>}
          <div className="background-removal-comparison">
            <figure><figcaption>{t("原始图片")}</figcaption><img src={`${photo.original}?inline=1`} alt={t("原图预览")} /></figure>
            <figure><figcaption>{t("抠图结果")}</figcaption><div className={checker ? "background-removal-checker" : "background-removal-solid"}><img src={removal.preview(job.id)} alt={t("透明结果预览")} onError={() => setError(t("处理结果加载失败，请刷新状态。"))} /></div></figure>
          </div>
          <button type="button" aria-pressed={checker} onClick={() => setChecker(value => !value)}>{checker ? t("使用浅色预览") : t("使用棋盘预览")}</button>
          <div className="actions"><button type="button" disabled={busy} onClick={() => void downloadResult(job.id)}>{t("下载透明 PNG")}</button>
            {!savedId && !job.savedMediaId && <button type="button" onClick={() => setPicker(true)}>{t("另存到我的相册")}</button>}
            <button type="button" onClick={() => {setJob(null); setSavedId(null); setTargetId(null); setError("");}}>{t("重新处理")}</button></div>
          {(savedId || job.savedMediaId) && <p role="status">{tf("已另存为图片 {0}，原图未更改。", savedId || job.savedMediaId)}</p>}
          {targetId && !savedId && !job.savedMediaId && <div className="background-removal-confirm">
            {!target && !error ? <p role="status">{t("正在读取目标相册…")}</p> : target && <>
              <p>{tf("另存到：{0}", target.path.map(item => item.name).join(" / "))}</p>
              <p>{target.effectivePublic ? t("此相册对外公开，新素材也将公开。") : t("此相册当前不对外公开。")}</p>
              <p className="hint">{t("将新建透明 PNG，原图不会被替换。")}</p>
              <button type="button" className="primary" disabled={busy || !target.canEdit} onClick={async () => {
                setBusy(true); setError(""); try {
                  const value = await removal.save(job.id, targetId); setSavedId(value.mediaId); setTargetId(null);
                  try {setJob(await removal.job(job.id));} catch (reason) {setError(`${t("已另存，但无法刷新保留时间：")}${(reason as Error).message}`);}
                } catch (reason) {setError((reason as Error).message);} finally {setBusy(false);}
              }}>{t("确认另存")}</button> <button type="button" disabled={busy} onClick={() => {setTargetId(null); setTarget(null);}}>{t("取消")}</button>
            </>}
          </div>}
        </div>}
      </>}
    </Modal>
    {picker && <UploadAlbumPicker allowCreate={false} title={t("选择另存相册")} description={t("选择本人可写相册，确认后另存新素材。")}
      close={() => setPicker(false)} choose={id => {setTargetId(id); setPicker(false);}} />}
  </>;
}
