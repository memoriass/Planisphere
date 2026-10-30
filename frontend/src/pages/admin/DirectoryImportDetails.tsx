import { useEffect, useState } from "react";
import { t, tf } from "../../locales/i18n";
import { formatBytes } from "../../services/api";
import { directoryImportApi, type DirectoryImportFolder, type DirectoryImportItem,
  type DirectoryImportJob, type DirectoryImportPage } from "../../services/directory-import-api";

const itemLabels: Record<string, string> = {
  pending: "待处理", processing: "处理中", imported: "已导入", skipped: "已跳过", failed: "失败", ready: "已映射",
};

export function DirectoryImportDetails({job, busy, retryItem}: {
  job: DirectoryImportJob; busy: boolean; retryItem: (cursor: number) => void;
}) {
  const [folderCursors, setFolderCursors] = useState<(string | null)[]>([null]);
  const [itemCursors, setItemCursors] = useState<(number | null)[]>([null]);
  const [folders, setFolders] = useState<DirectoryImportPage<DirectoryImportFolder, string> | null>(null);
  const [items, setItems] = useState<DirectoryImportPage<DirectoryImportItem, number> | null>(null);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [revision, setRevision] = useState(0);
  const [confirmItem, setConfirmItem] = useState<number | null>(null);
  const [failedFolders, setFailedFolders] = useState(false);
  const [failedItems, setFailedItems] = useState(false);
  useEffect(() => {
    let active = true;
    setError(""); setLoading(true);
    Promise.all([
      directoryImportApi.folders(job.id, folderCursors.at(-1) ?? null, failedFolders),
      directoryImportApi.items(job.id, itemCursors.at(-1) ?? null, failedItems),
    ]).then(([nextFolders, nextItems]) => {
      if (active) {setFolders(nextFolders); setItems(nextItems);}
    }).catch(reason => {if (active) setError((reason as Error).message);})
      .finally(() => {if (active) setLoading(false);});
    return () => {active = false;};
  }, [job.id, job.updatedAt, folderCursors, itemCursors, failedFolders, failedItems, revision]);

  return <div className="directory-import-details" aria-busy={loading}>
    <p>{t("服务器来源目录：")}<code>{job.source}</code></p>
    <p>{tf("目标相册 #{0}；根目录中 {1} 张图片进入此相册，其可见性取决于目标及全部祖先。", job.parentId, job.rootFileCount)}{" "}
      <strong>{job.rootEffectivePublic ? t("根目录图片可公开访问") : t("根目录图片不公开")}</strong></p>
    <p>{job.visibility === "public" ? t("子目录映射为公开相册") : t("子目录映射为私密相册")}{" · "}
      {job.subfolderEffectivePublic ? t("新子相册有效公开") : t("新子相册有效不公开")}</p>
    <p>{t("目标相册及祖先快照：")}{job.parentPath.map(part =>
      `#${part.id} (${part.visibility === "public" ? t("公开") : t("私密")})`).join(" / ")}</p>
    <p>{tf("文件 {0} 项，共 {1}；目录 {2} 项。", Object.values(job.files).reduce((a, b) => a + b, 0),
      formatBytes(job.bytes), Object.values(job.folders).reduce((a, b) => a + b, 0))}</p>
    <p>{tf("本人图库已有相同文件 {0} 项；来源中重复 {1} 项（两项可能重叠）。", job.duplicateOwnerCount, job.duplicateEarlierCount)}</p>
    <p>{job.duplicatePolicy === "skip" ? t("重复策略：跳过相同文件") : t("重复策略：保留相同文件")}{" · "}
      {tf("忽略非图片文件 {0} 项，跳过链接 {1} 项。", job.ignoredFiles, job.skippedLinks)}</p>
    <p>{tf("已导入 {0}，跳过 {1}，失败 {2}，待处理 {3}，处理中 {4}。", job.files.imported || 0,
      job.files.skipped || 0, job.files.failed || 0, job.files.pending || 0, job.files.processing || 0)}</p>
    {error && <p className="error" role="alert">{t("目录或文件清单读取失败：")}{error}{" "}
      <button type="button" onClick={() => setRevision(value => value + 1)}>{t("重试读取")}</button></p>}
    <details>
      <summary>{t("查看目录映射与失败")}</summary>
      <label className="admin-checkbox-label"><input type="checkbox" checked={failedFolders} onChange={event => {
        setFailedFolders(event.target.checked); setFolderCursors([null]); setFolders(null);
      }} />{t("只显示失败目录")}</label>
      {!folders ? <p role="status">{t("正在读取目录…")}</p> : folders.items.length ? <ul className="directory-import-list">
        {folders.items.map(folder => <li key={folder.path}>
          <span><code>{folder.path}</code> · {tf("第 {0} 层", folder.depth)} · {t(itemLabels[folder.status] || "未知状态")}
            {folder.albumId && <> · {tf("相册 #{0}", folder.albumId)}</>}</span>
          {folder.error && <p className="error">{folder.error}</p>}
        </li>)}
      </ul> : <p>{t("此页没有子目录。")}</p>}
      <div className="actions">
        {folderCursors.length > 1 && <button type="button" disabled={loading} onClick={() => setFolderCursors(value => value.slice(0, -1))}>{t("上一页目录")}</button>}
        {folders?.next && <button type="button" disabled={loading} onClick={() => setFolderCursors(value => [...value, folders.next])}>{t("下一页目录")}</button>}
      </div>
    </details>
    <details>
      <summary>{t("查看文件、重复与失败")}</summary>
      <label className="admin-checkbox-label"><input type="checkbox" checked={failedItems} onChange={event => {
        setFailedItems(event.target.checked); setItemCursors([null]); setItems(null);
      }} />{t("只显示失败文件")}</label>
      {!items ? <p role="status">{t("正在读取文件清单…")}</p> : items.items.length ? <ul className="directory-import-list">
        {items.items.map(item => <li key={item.cursor}>
          <span><code>{item.path}</code> · {t(itemLabels[item.status] || "未知状态")}
            {item.size !== null && <> · {formatBytes(item.size)}</>}
            {item.duplicateOwner && <> · {t("本人图库重复")}</>}
            {item.duplicateEarlier && <> · {t("来源内重复")}</>}</span>
          {item.error && <p className="error">{item.error}</p>}
          {item.status === "failed" && !item.sha256 && <p className="hint">{t("扫描时未能读取此文件；修复来源后请重新扫描。")}</p>}
          {job.status === "failed" && item.status === "failed" && !!item.sha256 &&
            (confirmItem === item.cursor ? <div className="actions">
              <button type="button" disabled={busy} onClick={() => {retryItem(item.cursor); setConfirmItem(null);}}>{t("确认重试此文件")}</button>
              <button type="button" onClick={() => setConfirmItem(null)}>{t("取消")}</button>
            </div> : <button type="button" disabled={busy} onClick={() => setConfirmItem(item.cursor)}>{t("重试此文件")}</button>)}
        </li>)}
      </ul> : <p>{t("此页没有文件。")}</p>}
      <div className="actions">
        {itemCursors.length > 1 && <button type="button" disabled={loading} onClick={() => setItemCursors(value => value.slice(0, -1))}>{t("上一页文件")}</button>}
        {items?.next !== null && items?.next !== undefined && <button type="button" disabled={loading} onClick={() => setItemCursors(value => [...value, items.next])}>{t("下一页文件")}</button>}
      </div>
    </details>
  </div>;
}
