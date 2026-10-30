import { useEffect, useState } from "react";
import { api } from "../../services/api";
import { formatInterfaceDate, t, tf } from "../../locales/i18n";

type FailedMedia = {id: number; name: string; albumId: number; ownerId: number; attempts: number; error: string | null};
type Page<T> = {items: T[]; next: number | string | null};
type Preview = {kind: "retry" | "rebuild"; previewId: string; expiresAt: string;
  eligibleIds?: number[]; skippedIds?: number[]; albumId?: number; mediaIds?: number[]; count?: number};
type Job = {id: string; kind: "retry" | "rebuild"; status: string; total: number;
  completed: number; failed: number; pending: number; errors: {mediaId: number; message: string}[]; createdAt: string};
const jobStatus: Record<string, string> = {
  running: "运行中", completed: "已完成", partial: "部分失败", cancelled: "已取消",
};

export function AdminMaintenance() {
  const [failed, setFailed] = useState<Page<FailedMedia>>({items: [], next: null});
  const [failedAfter, setFailedAfter] = useState<number | null>(null);
  const [selected, setSelected] = useState<number[]>([]);
  const [jobs, setJobs] = useState<Page<Job>>({items: [], next: null});
  const [jobAfter, setJobAfter] = useState<string | null>(null);
  const [albumId, setAlbumId] = useState("");
  const [limit, setLimit] = useState(30);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [cancelId, setCancelId] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    let active = true;
    Promise.all([
      api<Page<FailedMedia>>(`/admin/maintenance/failed-media?limit=30${failedAfter ? `&after=${failedAfter}` : ""}`),
      api<Page<Job>>(`/admin/maintenance/jobs?limit=30${jobAfter ? `&after=${jobAfter}` : ""}`),
    ]).then(([media, history]) => {
      if (active) { setFailed(media); setJobs(history); setError(""); }
    }).catch(reason => { if (active) setError((reason as Error).message); });
    return () => { active = false; };
  }, [failedAfter, jobAfter, revision]);

  const refresh = () => setRevision(value => value + 1);
  const previewAction = async (kind: Preview["kind"]) => {
    setBusy(true); setError(""); setNotice(""); setPreview(null);
    try {
      const body = kind === "retry" ? {mediaIds: selected} : {albumId: Number(albumId), limit};
      const result = await api<Omit<Preview, "kind">>(`/admin/maintenance/${kind}-preview`, "POST", body);
      setPreview({...result, kind});
    } catch (reason) { setError((reason as Error).message); }
    finally { setBusy(false); }
  };
  const apply = async () => {
    if (!preview) return;
    setBusy(true); setError(""); setNotice("");
    try {
      const result = await api<Job>(`/admin/maintenance/${preview.kind}`, "POST", {previewId: preview.previewId, confirm: true});
      setPreview(null); setSelected([]); setJobs(current => ({...current, items: [result, ...current.items]}));
      setNotice(tf("维护作业 {0} 已建立；请刷新进度。", result.id)); refresh();
    } catch (reason) { setError((reason as Error).message); setPreview(null); }
    finally { setBusy(false); }
  };

  return <section className="admin-form" aria-labelledby="admin-maintenance-heading">
    <h2 id="admin-maintenance-heading" className="admin-form-subtitle">{t("失败任务与衍生图维护")}</h2>
    <p className="hint">{t("失败缩略图可选取后重新排队；现有缩略图与预览的重建按相册限量运行。所有操作先预览再确认，不改原图。")}</p>
    {error && <p role="alert" className="error">{error} <button type="button" onClick={refresh}>{t("重试读取")}</button></p>}
    {notice && <p role="status" className="success-banner">{notice}</p>}
    <button type="button" disabled={busy} onClick={refresh}>{t("刷新维护状态")}</button>
    <h3>{t("失败的缩略图任务")}</h3>
    {failed.items.length ? <ul>{failed.items.map(item => <li key={item.id}>
      <label><input type="checkbox" checked={selected.includes(item.id)} disabled={busy}
        onChange={event => {setPreview(null); setSelected(current => event.target.checked
          ? [...current, item.id] : current.filter(id => id !== item.id));}} />
        {item.name} · ID {item.id} · {tf("相册 {0}，已尝试 {1} 次", item.albumId, item.attempts)}</label>
      {item.error && <p className="hint">{item.error}</p>}
    </li>)}</ul> : <p>{t("当前页没有失败媒体。")}</p>}
    {failed.next !== null && <button type="button" disabled={busy} onClick={() => {setFailedAfter(failed.next as number); setSelected([]); setPreview(null);}}>
      {t("下一页失败媒体")}</button>}
    {failedAfter !== null && <button type="button" disabled={busy} onClick={() => {setFailedAfter(null); setSelected([]); setPreview(null);}}>{t("返回最新失败媒体")}</button>}
    <div className="actions"><button type="button" disabled={busy || selected.length === 0} onClick={() => void previewAction("retry")}>
      {tf("预览重试 {0} 张", selected.length)}</button></div>
    <h3>{t("重建衍生图片")}</h3>
    <div className="homepage-action-fields">
      <label>{t("目标相册 ID")}<input type="number" min={1} step={1} value={albumId}
        onChange={event => {setAlbumId(event.target.value); setPreview(null);}} /></label>
      <label>{t("本次最多重建图片（1–500）")}<input type="number" min={1} max={500} step={1} value={limit}
        onChange={event => {setLimit(Number(event.target.value)); setPreview(null);}} /></label>
    </div>
    <button type="button" disabled={busy || !Number.isInteger(Number(albumId)) || Number(albumId) < 1 || limit < 1 || limit > 500}
      onClick={() => void previewAction("rebuild")}>{t("预览衍生图重建")}</button>
    {preview && <div className="personal-trash-confirm">
      <p>{preview.kind === "retry"
        ? tf("可重试 {0} 张，跳过 {1} 张。", preview.eligibleIds?.length || 0, preview.skippedIds?.length || 0)
        : tf("相册 {0} 将重建 {1} 张衍生图。", preview.albumId, preview.count)}</p>
      <p className="hint">{tf("预览有效至 {0}。", formatInterfaceDate(preview.expiresAt))}
        {preview.kind === "retry" ? ` · ${t("可重试 ID：")}${preview.eligibleIds?.join(", ") || "—"}`
          : ` · ${t("样本 ID：")}${preview.mediaIds?.slice(0, 20).join(", ") || "—"}`}</p>
      <button type="button" className="primary" disabled={busy || preview.kind === "retry" && !preview.eligibleIds?.length || preview.kind === "rebuild" && !preview.count}
        onClick={() => void apply()}>{t("确认建立维护作业")}</button>
      <button type="button" onClick={() => setPreview(null)}>{t("取消")}</button>
    </div>}
    <h3>{t("最近的维护作业")}</h3>
    {jobs.items.length ? <ul>{jobs.items.map(job => <li key={job.id}>
      <strong>{job.kind === "retry" ? t("重试失败任务") : t("重建衍生图")} · {
        jobStatus[job.status] ? t(jobStatus[job.status]) : tf("未知状态：{0}", job.status)}</strong>
      <p>{tf("已完成 {0} / {1}，失败 {2}，待处理 {3}。", job.completed, job.total, job.failed, job.pending)}</p>
      <p className="hint">{job.id} · {formatInterfaceDate(job.createdAt)}</p>
      {job.errors.map(item => <p className="error" key={item.mediaId}>ID {item.mediaId} · {item.message}</p>)}
      <button type="button" disabled={busy} onClick={async () => {
        setBusy(true); setError("");
        try { const detail = await api<Job>(`/admin/maintenance/jobs/${job.id}`);
          setJobs(current => ({...current, items: current.items.map(row => row.id === job.id ? detail : row)})); }
        catch (reason) { setError((reason as Error).message); }
        finally { setBusy(false); }
      }}>{t("刷新进度")}</button>
      {job.kind === "rebuild" && job.status === "running" && job.pending > 0 && <>
        {cancelId === job.id ? <span><button type="button" disabled={busy} onClick={async () => {
          setBusy(true); setError("");
          try { const detail = await api<Job>(`/admin/maintenance/jobs/${job.id}/cancel`, "POST", {confirm: true});
            setJobs(current => ({...current, items: current.items.map(row => row.id === job.id ? detail : row)})); setCancelId(null); }
          catch (reason) { setError((reason as Error).message); }
          finally { setBusy(false); }
        }}>{t("确认停止未开始项目")}</button><button type="button" onClick={() => setCancelId(null)}>{t("取消")}</button></span>
          : <button type="button" onClick={() => setCancelId(job.id)}>{t("停止未开始项目")}</button>}
      </>}
    </li>)}</ul> : <p>{t("暂无维护作业。")}</p>}
    {jobs.next !== null && <button type="button" disabled={busy} onClick={() => setJobAfter(jobs.next as string)}>{t("下一页维护作业")}</button>}
    {jobAfter !== null && <button type="button" disabled={busy} onClick={() => setJobAfter(null)}>{t("返回最新维护作业")}</button>}
  </section>;
}
