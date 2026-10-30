import { useEffect, useState } from "react";
import { t, tf, formatInterfaceDate } from "../../locales/i18n";
import { api, ApiError, albumsUrl, type AlbumPage } from "../../services/api";
import { directoryImportApi, type DirectoryImportJob } from "../../services/directory-import-api";
import { UploadAlbumPicker } from "../upload/UploadAlbumPicker";
import { DirectoryImportDetails } from "./DirectoryImportDetails";

type Action = "pause" | "resume" | "retry" | "cancel";
const statusLabels: Record<string, string> = {
  preview: "等待确认", queued: "排队中", running: "运行中", paused: "已暂停", cancelled: "已取消", failed: "失败", completed: "已完成",
};
const actionLabels: Record<Action, string> = {pause: "暂停导入", resume: "继续导入", retry: "重试失败项目", cancel: "取消未开始项目"};

export function AdminDirectoryImport() {
  const [jobs, setJobs] = useState<DirectoryImportJob[] | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [source, setSource] = useState("");
  const [parentId, setParentId] = useState<number | null>(null);
  const [parentPath, setParentPath] = useState("");
  const [parentVisibility, setParentVisibility] = useState<string | null>(null);
  const [parentError, setParentError] = useState("");
  const [picker, setPicker] = useState(false);
  const [visibility, setVisibility] = useState<"private" | "public">("private");
  const [duplicatePolicy, setDuplicatePolicy] = useState<"skip" | "keep">("skip");
  const [confirmPreview, setConfirmPreview] = useState(false);
  const [pendingAction, setPendingAction] = useState<Action | null>(null);
  const [loading, setLoading] = useState(true);
  const [available, setAvailable] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [revision, setRevision] = useState(0);
  const selected = jobs?.find(job => job.id === selectedId) || null;

  useEffect(() => {
    let active = true;
    setLoading(true); setError("");
    directoryImportApi.list().then(result => {
      if (!active) return;
      setAvailable(true); setJobs(result.items);
      setSelectedId(current => result.items.some(job => job.id === current) ? current : result.items[0]?.id || null);
    }).catch(reason => {
      if (!active) return;
      if (reason instanceof ApiError && reason.status === 404) setAvailable(false);
      else setError((reason as Error).message);
    }).finally(() => {if (active) setLoading(false);});
    return () => {active = false;};
  }, [revision]);

  useEffect(() => {
    let active = true;
    setParentPath(""); setParentVisibility(null); setParentError("");
    if (parentId) api<AlbumPage>(albumsUrl(parentId, "mine")).then(page => {
      if (!active) return;
      if (!page.canEdit) setParentError(t("目标相册不可写，请重新选择。"));
      else {setParentPath(page.path.map(part => part.name).join(" / ")); setParentVisibility(page.path.at(-1)?.visibility || null);}
    }).catch(reason => {if (active) setParentError((reason as Error).message);});
    return () => {active = false;};
  }, [parentId]);

  useEffect(() => {setConfirmPreview(false); setPendingAction(null);}, [selectedId]);
  useEffect(() => {
    if (!selected || !["queued", "running"].includes(selected.status)) return;
    let active = true, polling = false;
    const timer = window.setInterval(async () => {
      if (document.hidden || polling) return;
      polling = true;
      try {
        const fresh = await directoryImportApi.detail(selected.id);
        if (active) setJobs(current => current?.map(job => job.id === fresh.id ? fresh : job) || null);
      } catch (reason) {if (active) setError((reason as Error).message);}
      finally {polling = false;}
    }, 5000);
    return () => {active = false; window.clearInterval(timer);};
  }, [selected?.id, selected?.status]);

  const updateJob = (fresh: DirectoryImportJob) => {
    setJobs(current => [fresh, ...(current || []).filter(job => job.id !== fresh.id)]);
    setSelectedId(fresh.id);
  };
  const runAction = async (action: Action) => {
    if (!selected) return;
    setBusy(true); setError(""); setNotice("");
    try {updateJob(await directoryImportApi.action(selected.id, action)); setPendingAction(null); setNotice(t("导入作业已更新。"));}
    catch (reason) {setError((reason as Error).message);}
    finally {setBusy(false);}
  };

  return <section className="admin-form directory-import" aria-labelledby="directory-import-heading">
    <div className="resource-status-head"><h2 id="directory-import-heading" className="admin-form-subtitle">{t("服务器文件夹导入")}</h2>
      <button type="button" disabled={busy || loading} onClick={() => setRevision(value => value + 1)}>{t("刷新导入作业")}</button></div>
    <p className="hint">{t("此操作读取服务器本机的绝对目录，不读取浏览器所在设备的文件。先扫描并核对权限与重复项，确认后才导入；原目录不会被删除。")}</p>
    {loading && !jobs && <p role="status">{t("正在读取导入作业…")}</p>}
    {!available && <p>{t("当前服务未提供文件夹导入。")}</p>}
    {error && <p className="error" role="alert">{error}{" "}
      {!jobs && <button type="button" onClick={() => setRevision(value => value + 1)}>{t("重试读取")}</button>}</p>}
    {notice && <p className="success-banner" role="status">{notice}</p>}
    {available && jobs && <>
      <div className="homepage-action-fields">
        <label>{t("服务器来源绝对路径")}
          <input value={source} disabled={busy} onChange={event => setSource(event.target.value)}
            aria-describedby="directory-import-source-hint" />
          <small id="directory-import-source-hint">{t("目录必须可由服务器读取，不能指向图库媒体存储目录。")}</small>
        </label>
        <div className="directory-import-target">
          <span>{t("目标相册")}</span>
          <strong>{parentPath || (parentId ? tf("正在核对相册 #{0}…", parentId) : t("尚未选择相册"))}</strong>
          <button type="button" disabled={busy} onClick={() => setPicker(true)}>{t("选择本人可写相册")}</button>
          {parentVisibility && <small>{tf("目标相册自身可见性：{0}", parentVisibility === "public" ? t("公开") : t("私密"))}</small>}
          {parentError && <p className="error" role="alert">{parentError}</p>}
        </div>
        <label>{t("子目录新建相册的可见性")}
          <select value={visibility} disabled={busy} aria-invalid={!!parentVisibility && parentVisibility !== visibility}
            aria-describedby={parentVisibility && parentVisibility !== visibility ? "directory-import-visibility-error" : undefined}
            onChange={event => setVisibility(event.target.value as "private" | "public")}>
            <option value="private">{t("私密")}</option><option value="public">{t("公开")}</option>
          </select>
        </label>
        <label>{t("相同文件处理方式")}
          <select value={duplicatePolicy} disabled={busy} onChange={event => setDuplicatePolicy(event.target.value as "skip" | "keep")}>
            <option value="skip">{t("跳过相同文件")}</option><option value="keep">{t("保留相同文件")}</option>
          </select>
        </label>
      </div>
      <p className="hint">{t("来源根层图片进入目标相册；子目录按上方可见性映射成子相册。目标相册自身可见性必须与选择一致。扫描会保存待确认的快照，不会开始导入。")}</p>
      {parentVisibility && parentVisibility !== visibility && <p id="directory-import-visibility-error" className="error">{t("目标相册自身可见性与导入选择不一致，请调整后扫描。")}</p>}
      <button type="button" disabled={busy || !source.trim() || !parentId || !parentPath || !!parentError || parentVisibility !== visibility} onClick={async () => {
        if (!parentId) return;
        setBusy(true); setError(""); setNotice("");
        try {updateJob(await directoryImportApi.preview(source.trim(), parentId, visibility, duplicatePolicy)); setNotice(t("扫描完成，请核对快照后确认。"));}
        catch (reason) {setError((reason as Error).message);}
        finally {setBusy(false);}
      }}>{busy ? t("正在处理…") : t("扫描并预览")}</button>
      <h3>{t("最近的文件夹导入作业")}</h3>
      {jobs.length ? <ul className="directory-import-jobs">{jobs.map(job => <li key={job.id}>
        <button type="button" aria-pressed={selectedId === job.id} onClick={() => {setSelectedId(job.id); setError(""); setNotice("");}}>
          {tf("相册 #{0}", job.parentId)} · {t(statusLabels[job.status] || "未知状态")} · {formatInterfaceDate(job.updatedAt)}
        </button>
      </li>)}</ul> : <p>{t("暂无文件夹导入作业。")}</p>}
      {selected && <section className="directory-import-selected" aria-labelledby="directory-import-selected-heading">
        <h3 id="directory-import-selected-heading">{t("作业详情")} · {t(statusLabels[selected.status] || "未知状态")}</h3>
        <p className="hint"><code>{selected.id}</code> · {tf("创建于 {0}", formatInterfaceDate(selected.createdAt))}</p>
        <DirectoryImportDetails key={selected.id} job={selected} busy={busy} retryItem={async cursor => {
          setBusy(true); setError(""); setNotice("");
          try {updateJob(await directoryImportApi.retryItem(selected.id, cursor)); setNotice(t("已重新排队此文件。"));}
          catch (reason) {setError((reason as Error).message);}
          finally {setBusy(false);}
        }} />
        {selected.status === "preview" && <div className="personal-trash-confirm">
          <label className="admin-checkbox-label"><input type="checkbox" checked={confirmPreview}
            onChange={event => setConfirmPreview(event.target.checked)} />
            {t("我已核对来源、目标、根层和子目录的实际可见性及重复策略。")}</label>
          <p className="hint">{t("确认后创建后台导入作业；请保持来源文件可读取且内容不变。")}</p>
          <button type="button" className="primary" disabled={busy || !confirmPreview} onClick={async () => {
            setBusy(true); setError(""); setNotice("");
            try {updateJob(await directoryImportApi.confirm(selected)); setConfirmPreview(false); setNotice(t("导入已确认并排队。"));}
            catch (reason) {setError((reason as Error).message);}
            finally {setBusy(false);}
          }}>{t("确认开始导入")}</button>
        </div>}
        {(selected.status === "queued" || selected.status === "running" || selected.status === "paused" || selected.status === "cancelled" || selected.status === "failed") && <div className="actions">
          {(selected.status === "queued" || selected.status === "running" ? ["pause", "cancel"] : selected.status === "paused" ? ["resume", "cancel"]
            : selected.status === "cancelled" ? ["resume"] : ["retry", "cancel"] as Action[]).map(action =>
            <button type="button" key={action} disabled={busy} onClick={() => setPendingAction(action as Action)}>{t(actionLabels[action as Action])}</button>)}
        </div>}
        {pendingAction && <div className="personal-trash-confirm">
          <p>{tf("确认执行：{0}？", t(actionLabels[pendingAction]))}</p>
          {pendingAction === "cancel" && <p className="hint">{t("已导入项目会保留，正在处理的项目可能完成；未开始项目可在以后继续。")}</p>}
          <button type="button" disabled={busy} onClick={() => void runAction(pendingAction)}>{t("确认")}</button>
          <button type="button" onClick={() => setPendingAction(null)}>{t("取消")}</button>
        </div>}
      </section>}
    </>}
    {picker && <UploadAlbumPicker allowCreate={false} title={t("选择导入目标相册")}
      description={t("选择本人可写的目标相册；根目录文件进入该相册，子目录映射为子相册。")}
      close={() => setPicker(false)} choose={id => {setParentId(id); setPicker(false);}} />}
  </section>;
}
