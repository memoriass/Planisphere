import { useEffect, useState } from "react";
import { api, formatBytes, type AdminResourcesStatus, type ResourceCheck } from "../../services/api";
import { t } from "../../locales/i18n";
import { AdminQueueStatus } from "./AdminQueueStatus";

function stateLabel(check: ResourceCheck) {
  switch (check.status) {
    case "ready": return t("就绪");
    case "files_present": return t("文件已就位");
    case "missing": return t("缺失");
    case "not_writable": return t("不可写");
    case "stopped": return t("未运行");
    default: return t("状态未知");
  }
}

function issueHint(key: string, check: ResourceCheck) {
  if (key === "storage" && check.status === "missing") return t("图片目录不存在；请在服务器本机检查资源配置。");
  if (key === "storage" && check.status === "not_writable") return t("图片目录不可写；请在服务器本机检查路径权限。");
  if (key === "worker" && check.status === "stopped") return t("后台任务未运行；请检查本机 worker 进程。");
  if (key === "model" && check.status === "missing") return t("本地模型文件缺失；相关打标功能暂不可用。");
  return check.status === "ready" || check.status === "files_present" ? "" : t("请在服务器本机运行 python -m app doctor 查看详情。");
}

export function AdminResources() {
  const [status, setStatus] = useState<AdminResourcesStatus | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    let active = true;
    setLoading(true); setError("");
    api<AdminResourcesStatus>("/admin/resources")
      .then(result => { if (active) setStatus(result); })
      .catch(reason => { if (active) { setStatus(null); setError((reason as Error).message); } })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [revision]);

  const rows = status ? ([
    ["database", "数据库", status.database],
    ["web", "Web 服务", status.web],
    ["storage", "图片存储", status.storage],
    ["worker", "共享 worker 心跳", status.worker],
    ["model", "本地模型", status.model],
  ] as const) : [];
  const directoryNames = {config: "实例配置", tmp: "临时文件", cache: "缓存", logs: "日志", backups: "备份"} as const;

  return <section className="admin-form resource-status" aria-labelledby="resource-status-heading">
    <div className="resource-status-head"><h2 id="resource-status-heading" className="admin-form-subtitle">{t("资源与运行状态")}</h2>
      <button type="button" disabled={loading} onClick={() => setRevision(value => value + 1)}>{t("刷新状态")}</button></div>
    {loading ? <p role="status">{t("正在检查资源状态…")}</p> : error ? <>
      <p role="alert" className="error">{t("资源状态读取失败：")}{error}</p>
      <p className="hint">{t("服务不可用时，请在服务器本机运行 python -m app doctor。")}</p>
    </> : status && <>
      <p className="hint">{t("实例目录：")}{status.instance.path || t("未提供路径")}
        {" · "}{status.instance.status === "ready" ? t("可写") : stateLabel(status.instance)}
        {typeof status.instance.freeBytes === "number" && <>{" · "}{t("可用空间：")}{formatBytes(status.instance.freeBytes)}</>}</p>
      <ul className="resource-status-list">{rows.map(([key, label, check]) => <li key={key}>
        <strong>{t(label)}</strong><span>{key === "storage" && check.status === "ready" ? t("可写") : stateLabel(check)}</span>
        {check.path && <small>{check.path}</small>}
        {typeof check.freeBytes === "number" && <small>{t("可用空间：")}{formatBytes(check.freeBytes)}</small>}
        {key === "worker" && <small>{t("共享心跳仅表示至少一个后台进程活动，不代表每个队列正常。")}</small>}
        {check.message && <small>{t(check.message)}</small>}
        {issueHint(key, check) && <small>{issueHint(key, check)}</small>}
      </li>)}</ul>
      <AdminQueueStatus queues={status.queues} />
      <details className="resource-status-more"><summary>{t("其他资源目录")}</summary>
        <ul className="resource-status-list">{Object.entries(directoryNames).map(([key, label]) => {
          const check = status.directories[key];
          return check && <li key={key}><strong>{t(label)}</strong><span>{check.status === "ready" ? t("可写") : stateLabel(check)}</span>
            {check.path && <small>{check.path}</small>}
            {typeof check.freeBytes === "number" && <small>{t("可用空间：")}{formatBytes(check.freeBytes)}</small>}
          </li>;
        })}</ul>
      </details>
    </>}
  </section>;
}
