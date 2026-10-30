import { useEffect, useState } from "react";
import { t, tf } from "../../locales/i18n";
import { alphaBackfillApi, type AlphaItem, type AlphaJob } from "../../services/alpha-backfill-api";

const labels: Record<string, string> = {
  pending: "待处理", processing: "处理中", completed: "已完成", unknown: "无法判定", failed: "失败", cancelled: "已取消",
};

export function AlphaBackfillItems({job}: {job: AlphaJob}) {
  const [open, setOpen] = useState(false);
  const [filter, setFilter] = useState<"" | "unknown" | "failed">("");
  const [cursors, setCursors] = useState<(number | null)[]>([null]);
  const [page, setPage] = useState<{items: AlphaItem[]; next: number | null} | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    if (!open) return;
    let active = true;
    setLoading(true); setError("");
    alphaBackfillApi.items(job.id, cursors.at(-1) ?? null, filter)
      .then(result => {if (active) setPage(result);})
      .catch(reason => {if (active) setError((reason as Error).message);})
      .finally(() => {if (active) setLoading(false);});
    return () => {active = false;};
  }, [open, job.id, job.status, job.completed, job.pending, job.failed, job.unknown, job.cancelled, cursors, filter, revision]);
  return <details className="alpha-backfill-items" onToggle={event => setOpen(event.currentTarget.open)}>
    <summary>{t("查看检测项目与失败")}</summary>
    <label>{t("项目状态")}<select value={filter} onChange={event => {
      setFilter(event.target.value as "" | "unknown" | "failed"); setCursors([null]); setPage(null);
    }}><option value="">{t("全部项目")}</option><option value="unknown">{t("无法判定")}</option><option value="failed">{t("失败")}</option></select></label>
    {error && <p role="alert" className="error">{t("检测项目读取失败：")}{error}{" "}
      <button type="button" onClick={() => setRevision(value => value + 1)}>{t("重试读取")}</button></p>}
    {loading && !page ? <p role="status">{t("正在读取检测项目…")}</p> : page?.items.length ? <ul>
      {page.items.map(item => <li key={item.mediaId}>{tf("图片 {0}", item.mediaId)} · {t(labels[item.status] || "未知状态")}
        {item.error && <span> · {item.error}</span>}</li>)}
    </ul> : !error && <p>{t("此页没有检测项目。")}</p>}
    <div className="actions">
      {cursors.length > 1 && <button type="button" disabled={loading} onClick={() => setCursors(value => value.slice(0, -1))}>{t("上一页")}</button>}
      {page?.next !== null && page?.next !== undefined && <button type="button" disabled={loading}
        onClick={() => setCursors(value => [...value, page.next])}>{t("下一页")}</button>}
    </div>
  </details>;
}
