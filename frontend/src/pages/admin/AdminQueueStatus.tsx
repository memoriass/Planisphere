import { formatInterfaceDate, formatInterfaceNumber, t, tf } from "../../locales/i18n";
import type { QueueHealth } from "../../services/api";

const queueNames: Record<string, string> = {
  thumbnail: "缩略图", alpha: "透明检测", email: "邮件", rebuild: "衍生图重建",
  storage: "存储迁移", import: "文件夹导入", metadata: "元数据", local_tags: "本地打标", background_removal: "移除背景",
};
const groupNames: Record<string, string> = {
  all: "全部队列", general: "通用队列", analysis: "分析队列", metadata: "元数据", "local-tags": "本地打标", import: "文件夹导入", thumbnail: "缩略图",
};

export function AdminQueueStatus({queues}: {queues?: QueueHealth}) {
  return <section className="queue-status" aria-labelledby="queue-status-heading">
    <h3 id="queue-status-heading">{t("后台队列健康与积压")}</h3>
    {!queues ? <p>{t("当前服务未提供逐队列状态。")}</p> : "status" in queues ? <p role="alert" className="error">
      {t("队列状态暂不可用，请检查数据库并刷新。")}{queues.errorType && <> ({queues.errorType})</>}
    </p> : <>
      <p className="hint">{tf("心跳超过 {0} 秒未更新时标为过期；长时间运行的同步任务也可能造成过期，请结合进程和日志检查。", queues.heartbeatExpirySeconds)}</p>
      <p className="hint">{t("失败数为数据库中保留的终态失败；最近成功时间来自已完成任务或可确认的成功标记。")}</p>
      <ul className="resource-status-list">{queues.items.map(queue => <li key={queue.id}>
        <strong>{queueNames[queue.id] ? t(queueNames[queue.id]) : tf("未知队列：{0}", queue.id)}</strong>
        <span>{queue.status === "ready" ? t("心跳正常") : queue.status === "stale" ? t("心跳过期或尚未收到") : t("状态未知")}</span>
        <small>{tf("待处理 {0}，终态失败 {1}。", formatInterfaceNumber(queue.pendingCount), formatInterfaceNumber(queue.failedCount))}</small>
        <small>{queue.pendingCount === 0 ? t("没有待处理项目。") : queue.oldestPendingAt && queue.oldestPendingAgeSeconds !== null
          ? tf("最旧待处理：{0}（约 {1} 秒，按媒体或作业创建时间）", formatInterfaceDate(queue.oldestPendingAt), formatInterfaceNumber(queue.oldestPendingAgeSeconds))
          : t("最旧待处理时间不可用。")}</small>
        <small>{queue.activeGroups.length ? tf("有效心跳来自：{0}", queue.activeGroups.map(group => t(groupNames[group] || group)).join("、"))
          : t("没有有效的覆盖组心跳。")}</small>
        {queue.heartbeatAt && <small>{tf("最近心跳：{0}", formatInterfaceDate(queue.heartbeatAt))}</small>}
        <small>{queue.lastSuccessfulAt ? tf("最近可确认成功：{0}", formatInterfaceDate(queue.lastSuccessfulAt)) : t("没有可用的最近成功记录。")}
          {queue.id === "email" && <> {t("邮件成功记录从升级后开始；缺失不代表从未成功。")}</>}</small>
        {queue.status === "stale" && <small>{t("请检查后台服务与日志，按部署环境的服务管理方式恢复对应队列。")}{" "}
          <code>{queue.restartQueue}</code></small>}
      </li>)}</ul>
      <details className="resource-status-more"><summary>{t("查看 worker 组心跳")}</summary>
        <ul className="resource-status-list">{queues.groups.map(group => <li key={group.id}>
          <strong>{t(groupNames[group.id] || group.id)}</strong>
          <span>{group.status === "ready" ? t("心跳正常") : t("心跳过期或尚未收到")}</span>
          <small>{group.heartbeatAt ? tf("最近心跳：{0}", formatInterfaceDate(group.heartbeatAt)) : t("尚无心跳时间。")}</small>
          <small>{tf("覆盖：{0}", group.queues.map(queue => t(queueNames[queue] || queue)).join("、"))}</small>
        </li>)}</ul>
      </details>
    </>}
  </section>;
}
