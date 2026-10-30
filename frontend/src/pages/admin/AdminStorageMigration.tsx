import { useEffect, useState } from "react";
import { api, ApiError, formatBytes, type StorageLocation } from "../../services/api";
import { formatInterfaceDate, t, tf } from "../../locales/i18n";

type Preview = {previewId: string; expiresAt: string; sourceId: number; targetId: number;
  mediaCount: number; bytes: number; remaining: number; sampleIds: number[]};
type Job = {id: string; status: string; sourceId: number; targetId: number; total: number; bytes: number;
  completed: number; failed: number; pending: number; errors: {mediaId: number; message: string}[]; createdAt: string};
type Page = {items: Job[]; next: string | null};
const jobStatus: Record<string, string> = {
  running: "运行中", completed: "已完成", partial: "部分失败", cancelled: "已取消",
};

export function AdminStorageMigration({ locations }: { locations: StorageLocation[] }) {
  const [available, setAvailable] = useState(true);
  const [jobs, setJobs] = useState<Page>({items: [], next: null});
  const [after, setAfter] = useState<string | null>(null);
  const [sourceId, setSourceId] = useState<number | null>(null);
  const [targetId, setTargetId] = useState<number | null>(null);
  const [limit, setLimit] = useState(30);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [cancelId, setCancelId] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    let active = true;
    api<Page>(`/admin/storage/migrations?limit=30${after ? `&after=${after}` : ""}`)
      .then(result => { if (active) {setJobs(result); setError("");} })
      .catch(reason => { if (!active) return;
        if (reason instanceof ApiError && reason.status === 404) setAvailable(false);
        else setError((reason as Error).message);
      });
    return () => { active = false; };
  }, [after, revision]);
  const refresh = () => setRevision(value => value + 1);
  const name = (id: number) => locations.find(item => item.id === id)?.name || tf("位置 {0}", id);
  const sources = locations.filter(item => item.mediaCount > 0);
  const targets = locations.filter(item => item.enabled && (item.kind === "local" || item.lastTestedAt));
  const hasPair = sources.some(source => targets.some(target => source.id !== target.id &&
    !(source.kind === "local" && target.kind === "local")));
  const source = locations.find(item => item.id === sourceId);
  const target = locations.find(item => item.id === targetId);
  const canPreview = source && target && source.id !== target.id &&
    !(source.kind === "local" && target.kind === "local") && Number.isInteger(limit) && limit >= 1 && limit <= 500;
  if (!available) return null;
  return <section className="admin-form" aria-labelledby="admin-migration-heading">
    <h2 className="admin-form-subtitle" id="admin-migration-heading">{t("已有图片存储迁移")}</h2>
    <p className="hint">{t("预览有界范围后才建立后台作业。每张图片复制并核对成功后切换位置；旧来源物件仍保留，不会在此删除。")}</p>
    {error && <p className="error" role="alert">{error} <button type="button" onClick={refresh}>{t("重试读取")}</button></p>}
    {notice && <p className="success-banner" role="status">{notice}</p>}
    <button type="button" disabled={busy} onClick={refresh}>{t("刷新迁移状态")}</button>
    {hasPair ? <div className="admin-fields">
      <div className="homepage-action-fields">
        <label>{t("来源位置")}<select value={sourceId ?? ""} onChange={event => {setSourceId(Number(event.target.value) || null); setPreview(null);}}>
          <option value="">{t("选择来源位置")}</option>
          {sources.map(item => <option key={item.id} value={item.id}>{item.name} · {item.mediaCount}{t("张")}</option>)}
        </select></label>
        <label>{t("已测试的目标位置")}<select value={targetId ?? ""} onChange={event => {setTargetId(Number(event.target.value) || null); setPreview(null);}}>
          <option value="">{t("选择目标位置")}</option>
          {targets.filter(item => item.id !== sourceId && !(source?.kind === "local" && item.kind === "local")).map(item => <option key={item.id} value={item.id}>
            {item.name} · {item.kind === "local" ? t("本机") : "S3"}</option>)}
        </select></label>
        <label>{t("本次最多迁移图片（1–500）")}<input type="number" min={1} max={500} step={1} value={limit}
          onChange={event => {setLimit(Number(event.target.value)); setPreview(null);}} /></label>
      </div>
      <button type="button" disabled={busy || !canPreview} onClick={async () => {
        if (!sourceId || !targetId) return;
        setBusy(true); setError(""); setNotice(""); setPreview(null);
        try { setPreview(await api<Preview>("/admin/storage/migrations/preview", "POST", {sourceId, targetId, limit})); }
        catch (reason) { setError((reason as Error).message); }
        finally { setBusy(false); }
      }}>{t("预览存储迁移")}</button>
    </div> : <p>{t("目前没有可迁移的来源与已测试目标；请先建立并测试另一存储位置。")}</p>}
    {preview && <div className="personal-trash-confirm">
      <p>{tf("从「{0}」复制 {1} 张、共 {2} 到「{3}」；范围外仍有 {4} 张。", name(preview.sourceId),
        preview.mediaCount, formatBytes(preview.bytes), name(preview.targetId), preview.remaining)}</p>
      <p className="hint">{tf("样本 ID：{0}；预览有效至 {1}。", preview.sampleIds.join(", ") || "—", formatInterfaceDate(preview.expiresAt))}</p>
      <button type="button" className="primary" disabled={busy || !preview.mediaCount} onClick={async () => {
        setBusy(true); setError("");
        try {
          const job = await api<Job>("/admin/storage/migrations", "POST", {previewId: preview.previewId, confirm: true});
          setPreview(null); setJobs(current => ({...current, items: [job, ...current.items]}));
          setNotice(tf("迁移作业 {0} 已建立；请刷新进度。", job.id)); refresh();
        } catch (reason) { setError((reason as Error).message); setPreview(null); }
        finally { setBusy(false); }
      }}>{t("确认建立迁移作业")}</button>
      <button type="button" onClick={() => setPreview(null)}>{t("取消")}</button>
    </div>}
    <h3>{t("最近的迁移作业")}</h3>
    {jobs.items.length ? <ul>{jobs.items.map(job => <li key={job.id}>
      <strong>{name(job.sourceId)} → {name(job.targetId)} · {
        jobStatus[job.status] ? t(jobStatus[job.status]) : tf("未知状态：{0}", job.status)}</strong>
      <p>{tf("已完成 {0} / {1}，失败 {2}，待处理 {3}。", job.completed, job.total, job.failed, job.pending)} · {formatBytes(job.bytes)}</p>
      <p className="hint">{job.id} · {formatInterfaceDate(job.createdAt)}</p>
      {job.errors.map(item => <p className="error" key={item.mediaId}>ID {item.mediaId} · {item.message}</p>)}
      <button type="button" disabled={busy} onClick={async () => {
        setBusy(true); setError("");
        try { const detail = await api<Job>(`/admin/storage/migrations/${job.id}`);
          setJobs(current => ({...current, items: current.items.map(row => row.id === job.id ? detail : row)})); }
        catch (reason) { setError((reason as Error).message); }
        finally { setBusy(false); }
      }}>{t("刷新进度")}</button>
      {job.status === "running" && job.pending > 0 && <>
        {cancelId === job.id ? <span><button type="button" disabled={busy} onClick={async () => {
          setBusy(true); setError("");
          try { const detail = await api<Job>(`/admin/storage/migrations/${job.id}/cancel`, "POST", {confirm: true});
            setJobs(current => ({...current, items: current.items.map(row => row.id === job.id ? detail : row)})); setCancelId(null); }
          catch (reason) { setError((reason as Error).message); }
          finally { setBusy(false); }
        }}>{t("确认停止未开始项目")}</button><button type="button" onClick={() => setCancelId(null)}>{t("取消")}</button></span>
          : <button type="button" onClick={() => setCancelId(job.id)}>{t("停止未开始项目")}</button>}
      </>}
    </li>)}</ul> : <p>{t("暂无迁移作业。")}</p>}
    {jobs.next !== null && <button type="button" disabled={busy} onClick={() => setAfter(jobs.next)}>{t("下一页迁移作业")}</button>}
    {after !== null && <button type="button" disabled={busy} onClick={() => setAfter(null)}>{t("返回最新迁移作业")}</button>}
  </section>;
}
