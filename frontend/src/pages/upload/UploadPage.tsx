import { t, tf } from "../../locales/i18n";
import { useCallback, useEffect, useRef, useState } from "react";
import { Check, Copy, Folder, ImagePlus, Upload, X } from "lucide-react";
import { api, ApiError, albumsUrl, baseUploadFormats, formatBytes, photoTitle, uploadMimeByFormat, type Album, type AlbumPage, type Photo, type SiteInfo, type UploadFormat, type UploadPreferences, type User } from "../../services/api";
import { UploadAlbumPicker } from "./UploadAlbumPicker";
import { AlbumEditor } from "../albums/AlbumEditor";
import { formatSiteNumber, useBranding } from "../../app/branding";

type QueueItem = { id: number; file: File; preview: string; status: "queued" | "uploading" | "done" | "error";
  error?: string; photo?: Photo; duplicateCandidates?: Photo[]; canKeep?: boolean; keepPreview?: boolean };
type BatchResult = { results: {index: number; status: number; media?: Photo; error?: string;
  candidates?: Photo[]; canKeep?: boolean}[]; created: number; failed: number };
const formatByMime: Record<string, UploadFormat> = {
  "image/jpeg": "JPEG", "image/png": "PNG", "image/apng": "PNG", "image/webp": "WEBP",
  "image/gif": "GIF", "image/avif": "AVIF",
};
const formatByExtension: Record<string, UploadFormat> = {
  jpg: "JPEG", jpeg: "JPEG", png: "PNG", apng: "PNG", webp: "WEBP", gif: "GIF", avif: "AVIF",
};

function fileFormat(file: File): UploadFormat | null {
  const mime = file.type.toLowerCase();
  if (formatByMime[mime]) return formatByMime[mime];
  if (mime && mime !== "application/octet-stream") return null;
  return formatByExtension[file.name.split(".").at(-1)?.toLowerCase() || ""] || null;
}

export function UploadPage({ user, siteInfo, albumId, preferences, preferencesError, preferencesLoading, login, navigate, uploaded, retryPreferences }: {
  user: User | null; siteInfo: SiteInfo | null; albumId: number | null;
  preferences: UploadPreferences | null; preferencesError: string; preferencesLoading: boolean;
  login: () => void; navigate: (query: string) => void; uploaded: () => void; retryPreferences: () => void;
}) {
  const [items, setItems] = useState<QueueItem[]>([]);
  const branding = useBranding();
  const [target, setTarget] = useState<AlbumPage | null>(null);
  const [targetId, setTargetId] = useState(albumId);
  const [targetSource, setTargetSource] = useState<"explicit" | "preference" | "none">(albumId ? "explicit" : "none");
  const [picker, setPicker] = useState(false);
  const [create, setCreate] = useState<{parent: number | null} | null>(null);
  const [busy, setBusy] = useState(false);
  const [dragging, setDragging] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [lastUploadedAlbumId, setLastUploadedAlbumId] = useState<number | null>(null);
  const [lastCompletedCount, setLastCompletedCount] = useState(0);
  const [targetRevision, setTargetRevision] = useState(0);
  const [batchConfirmation, setBatchConfirmation] = useState("");
  const input = useRef<HTMLInputElement>(null);
  const nextId = useRef(0);
  const previews = useRef(new Set<string>());
  const request = useRef<AbortController | null>(null);
  const previousAlbumId = useRef(albumId);
  const groupLimits = preferences?.effectiveUploadLimits;
  const limit = groupLimits?.maxUploadBytes ?? siteInfo?.maxUploadBytes ?? 100 * 1024 ** 2;
  const supportedFormats = siteInfo?.uploadCapabilities?.formats ?? baseUploadFormats;
  const allowedFormats = (groupLimits?.allowedFormats ?? siteInfo?.upload?.allowedFormats ?? baseUploadFormats)
    .filter(format => supportedFormats.includes(format));
  const allowedMimes = allowedFormats.map(format => uploadMimeByFormat[format]);
  const accept = [...allowedMimes, ...(allowedFormats.includes("PNG") ? ["image/apng", ".apng"] : [])].join(",");
  const uploadEnabled = siteInfo?.upload?.enabled !== false;
  const limitsReady = !user || (!!groupLimits && !preferencesLoading && !preferencesError);
  const canAccept = uploadEnabled && limitsReady && allowedFormats.length > 0;
  const batchFiles = siteInfo?.upload?.maxBatchFiles;
  const batchBytes = siteInfo?.upload?.maxBatchBytes;
  const batchSignature = `${targetId}:${items.filter(item => item.status === "queued" || item.status === "error" && !item.duplicateCandidates).map(item => item.id).join(",")}:${batchFiles}:${batchBytes}`;
  const batchConfirmed = batchConfirmation === batchSignature;
  const rateSummary = groupLimits && ([
    [t("分钟"), groupLimits.uploadRateLimits.minute], [t("小时"), groupLimits.uploadRateLimits.hour],
    [t("24 小时"), groupLimits.uploadRateLimits.day], [t("7 天"), groupLimits.uploadRateLimits.week],
    [t("30 天"), groupLimits.uploadRateLimits.month],
  ] as [string, number | null][]).filter(([, count]) => count !== null)
    .map(([window, count]) => tf("{0} {1} 张", window, count)).join(" · ");

  useEffect(() => {
    if (previousAlbumId.current === albumId) return;
    previousAlbumId.current = albumId;
    setTargetId(albumId);
    setTargetSource(albumId ? "explicit" : "none");
  }, [albumId]);
  useEffect(() => {
    if (albumId || targetSource === "explicit" || !preferences) return;
    setTargetId(preferences.effective.defaultAlbumId);
    setTargetSource(preferences.effective.defaultAlbumId ? "preference" : "none");
  }, [albumId, targetSource, preferences]);

  useEffect(() => () => {
    request.current?.abort();
    previews.current.forEach(url => URL.revokeObjectURL(url));
  }, []);
  useEffect(() => {
    let active = true;
    setTarget(null);
    if (!user || !targetId) return;
    api<AlbumPage>(albumsUrl(targetId, "mine", null)).then(value => {
      if (active) { setTarget(value); setError(""); }
    }).catch(e => { if (active) setError(e.message); });
    return () => { active = false; };
  }, [user?.id, targetId, targetRevision]);

  const addFiles = useCallback((files: File[]) => {
    if (busy || !canAccept) return [];
    const rejected: string[] = [];
    const available = Math.max(0, 100 - items.length);
    const accepted = files.filter(file => {
      const format = fileFormat(file);
      if (!format || !allowedFormats.includes(format)) {
        rejected.push(tf("{0}：当前不支持此图片格式。允许：{1}。", file.name, allowedFormats.join("、") || t("无"))); return false;
      }
      if (file.size > limit) {
        rejected.push(tf("{0}：超过单张大小上限 {1}。", file.name, formatBytes(limit))); return false;
      }
      return true;
    });
    const added = accepted.slice(0, available).map(file => {
      const preview = URL.createObjectURL(file); previews.current.add(preview);
      return {id: ++nextId.current, file, preview, status: "queued" as const};
    });
    setItems(current => [...current, ...added]); setNotice("");
    setError([rejected.join(" "),
      accepted.length > available ? t("每批最多 100 张，超出的图片未加入。") : ""].filter(Boolean).join(" "));
    return added;
  }, [busy, items.length, limit, canAccept, allowedFormats.join(",")]);

  useEffect(() => {
    const paste = (event: ClipboardEvent) => {
      const node = event.target as HTMLElement | null;
      if (node?.closest("input, textarea, [contenteditable=true]") || document.querySelector('[role="dialog"]')) return;
      const files = Array.from(event.clipboardData?.files || []);
      if (canAccept && files.length) {
        event.preventDefault();
        const added = addFiles(files);
        if (added.length && preferences?.values.pasteMode === "direct") {
          if (user && targetId && target?.canEdit) {
            if (batchFiles && batchBytes) void uploadServerBatch(added, targetId, batchFiles, batchBytes);
            else void uploadBatch(added, targetId, targetSource === "preference");
          }
          else setNotice(t("默认相册不可用，图片已加入预览；请先选择可上传的相册。"));
        }
      }
    };
    document.addEventListener("paste", paste);
    return () => document.removeEventListener("paste", paste);
  }, [addFiles, canAccept, preferences, user, targetId, target, targetSource]);
  useEffect(() => {
    if (!items.some(item => item.status !== "done")) return;
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = ""; };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [items]);

  function remove(id?: number) {
    setItems(current => current.filter(item => {
      if (id !== undefined && item.id !== id) return true;
      URL.revokeObjectURL(item.preview); previews.current.delete(item.preview); return false;
    }));
    setNotice("");
  }
  async function uploadBatch(pending: QueueItem[], destinationId: number, useDefault: boolean, keep = false) {
    if (request.current || !canAccept || !pending.length) return;
    const controller = new AbortController(); request.current = controller;
    setBusy(true); setNotice("");
    const successful: QueueItem[] = [];
    for (const item of pending) {
      if (controller.signal.aborted) break;
      setItems(current => current.map(row => row.id === item.id ? {...row, status: "uploading", error: undefined} : row));
      const data = new FormData(); data.set("file", item.file);
      if (keep) data.set("duplicateAction", "keep");
      try {
        const photo = await api<Photo>(useDefault ? "/media/default" : `/albums/${destinationId}/media`, "POST", data, controller.signal);
        setItems(current => current.map(row => row.id === item.id ? {...row, status: "done", photo, duplicateCandidates: undefined, keepPreview: false, error: undefined} : row));
        successful.push(item);
        setLastUploadedAlbumId(photo.albumId);
      } catch (e) {
        if (controller.signal.aborted) break;
        const duplicate = e instanceof ApiError && e.status === 409 && e.body.error === "duplicate" && Array.isArray(e.body.candidates);
        setItems(current => current.map(row => row.id === item.id ? {...row, status: "error",
          error: duplicate ? t("发现相同原图，请检查可见候选后决定是否保留独立副本。") : (e as Error).message,
          duplicateCandidates: duplicate ? e.body.candidates as Photo[] : undefined,
          canKeep: duplicate && e.body.canKeep === true, keepPreview: false} : row));
      }
    }
    setLastCompletedCount(successful.length);
    if (successful.length) uploaded();
    if (preferences?.values.clearPreviewAfterUpload && successful.length) {
      const doneIds = new Set(successful.map(item => item.id));
      setItems(current => current.filter(row => !doneIds.has(row.id)));
      successful.forEach(item => { URL.revokeObjectURL(item.preview); previews.current.delete(item.preview); });
      setNotice(tf("已清除 {0} 张成功上传的预览；失败项目仍留在队列。", successful.length));
    }
    setBusy(false); request.current = null;
  }
  async function start() {
    if (busy || !canAccept || !targetId || !target?.canEdit) return;
    setError("");
    const pendingItems = items.filter(item => item.status === "queued" || item.status === "error" && !item.duplicateCandidates);
    if (!pendingItems.length) return;
    if (batchFiles && batchBytes) {
      if (!batchConfirmed) { setBatchConfirmation(batchSignature); return; }
      setBatchConfirmation("");
      await uploadServerBatch(pendingItems, targetId, batchFiles, batchBytes);
    } else await uploadBatch(pendingItems, targetId, targetSource === "preference");
  }
  async function uploadServerBatch(pendingItems: QueueItem[], destinationId: number, maxFiles: number, maxBytes: number) {
    if (request.current) return;
    const groups: QueueItem[][] = [];
    for (const item of pendingItems) {
      if (item.file.size > maxBytes) {
        setError(tf("{0} 超过服务端每批总量 {1}。", item.file.name, formatBytes(maxBytes)));
        return;
      }
      const last = groups.at(-1);
      if (!last || last.length >= maxFiles || last.reduce((sum, row) => sum + row.file.size, 0) + item.file.size > maxBytes)
        groups.push([item]);
      else last.push(item);
    }
    const controller = new AbortController(); request.current = controller;
    setBusy(true); setNotice("");
    const successful: QueueItem[] = [];
    let failed = 0;
    for (const group of groups) {
      if (controller.signal.aborted) break;
      const ids = new Set(group.map(item => item.id));
      setItems(current => current.map(row => ids.has(row.id) ? {...row, status: "uploading", error: undefined} : row));
      const form = new FormData(); group.forEach(item => form.append("files", item.file)); form.set("confirm", "true");
      try {
        const result = await api<BatchResult>(`/albums/${destinationId}/media/batch`, "POST", form, controller.signal);
        for (const outcome of result.results) {
          if (outcome.status === 201 && outcome.media && group[outcome.index]) {
            successful.push(group[outcome.index]); setLastUploadedAlbumId(outcome.media.albumId);
          } else failed++;
        }
        setItems(current => current.map(row => {
          const index = group.findIndex(item => item.id === row.id);
          if (index < 0) return row;
          const outcome = result.results.find(entry => entry.index === index);
          if (outcome?.status === 201 && outcome.media) {
            return {...row, status: "done", photo: outcome.media, error: undefined, duplicateCandidates: undefined};
          }
          const duplicate = outcome?.error === "duplicate" && Array.isArray(outcome.candidates);
          return {...row, status: "error", error: duplicate
            ? t("发现相同原图，请检查可见候选后决定是否保留独立副本。") : outcome?.error || t("批次上传失败。"),
            duplicateCandidates: duplicate ? outcome.candidates : undefined,
            canKeep: duplicate && outcome?.canKeep === true, keepPreview: false};
        }));
      } catch (reason) {
        if (controller.signal.aborted) break;
        failed += group.length;
        setItems(current => current.map(row => ids.has(row.id) ? {...row, status: "error", error: (reason as Error).message} : row));
      }
    }
    setLastCompletedCount(successful.length);
    if (successful.length) uploaded();
    if (preferences?.values.clearPreviewAfterUpload && successful.length) {
      const doneIds = new Set(successful.map(item => item.id));
      setItems(current => current.filter(row => !doneIds.has(row.id)));
      successful.forEach(item => { URL.revokeObjectURL(item.preview); previews.current.delete(item.preview); });
    }
    setNotice(tf("服务端批次完成：成功 {0} 张，失败 {1} 张。", successful.length, failed));
    setBusy(false); request.current = null;
  }
  async function copyLinks(photo?: Photo) {
    const photos = photo ? [photo] : items.flatMap(item => item.photo ? [item.photo] : []);
    try {
      await navigator.clipboard.writeText(photos.map(item => new URL(item.original, location.origin).href).join("\n"));
      setNotice(t("图片链接已复制。"));
    } catch { setError(t("浏览器未允许复制，请开启原图后复制网址。")); }
  }
  const completed = items.filter(item => item.status === "done").length;
  const pending = items.some(item => item.status === "queued" || item.status === "error" && !item.duplicateCandidates);
  const currentAlbum = target?.path.at(-1);
  const storageName = preferences?.availableStorageLocations.find(item => item.id === preferences.effective.defaultStorageLocationId)?.name;
  if (!uploadEnabled) return <section className="upload-page" aria-labelledby="upload-title">
    <header className="upload-page-heading"><h1 id="upload-title">{t("上传与分享图片")}</h1></header>
    <p className="hint">{t("本站当前暂停上传。已有相册与图片仍可浏览。")}</p>
  </section>;
  return <section className="upload-page" aria-labelledby="upload-title">
    <header className="upload-page-heading"><h1 id="upload-title">{t("上传与分享图片")}</h1><p>{t("先选择图片，再整理到你的相册。")}</p></header>
    <div className={"upload-drop" + (dragging ? " is-dragging" : "")}
      onDragOver={event => { event.preventDefault(); if (!busy && canAccept) setDragging(true); }}
      onDragLeave={event => { if (!event.currentTarget.contains(event.relatedTarget as Node)) setDragging(false); }}
      onDrop={event => { event.preventDefault(); setDragging(false); addFiles(Array.from(event.dataTransfer.files)); }}>
      <ImagePlus size={44} strokeWidth={1.4} />
      <h2>{items.length ? t("继续加入图片") : t("拖放图片到这里")}</h2>
      <p>{t("也可以直接贴上，或")}<button className="upload-browse" disabled={busy || !canAccept} onClick={() => input.current?.click()}>{t("选择文件")}</button></p>
      <span>{!limitsReady ? preferencesError ? t("角色组限制暂不可用，请重新读取。") : t("正在读取角色组有效上传限制…") : !allowedFormats.length ? t("当前账号没有可上传的图片格式。") : <>{allowedFormats.map(format => format === "WEBP" ? "WebP" : format === "PNG" ? "PNG/APNG" : format === "AVIF" ? t("AVIF（仅静态）") : format).join("、")}{t("· 每张最多")}{formatBytes(limit)}{t("· 最多")}{formatSiteNumber(siteInfo?.upload?.maxPixels || 40000000, branding)}{t("像素")}</>}</span>
      <input ref={input} type="file" hidden multiple disabled={!canAccept} accept={accept} aria-label={t("选择上传图片")}
        onChange={event => { addFiles(Array.from(event.target.files || [])); event.target.value = ""; }} />
    </div>
    {groupLimits && <p className="hint">{t("角色组：")}{groupLimits.groupName}{t("· 原图逻辑容量：")}{groupLimits.quotaBytes === null ? t("不限") : tf("{0} 剩余", formatBytes(Math.max(0, groupLimits.quotaBytes - groupLimits.usedBytes)))}{t("· 同时处理图片（含等待及处理中）：")}{groupLimits.maxConcurrentUploads ?? t("不限")}{t("· 频率：")}{rateSummary || t("不限")}</p>}
    {error && <p className="error" role="alert">{error}</p>}
    {preferencesError && user && <p className="error" role="alert">{t("个人上传偏好与角色组限制读取失败：")}{preferencesError}{t("。请重试后上传。")}<button onClick={retryPreferences}>{t("重新读取限制")}</button></p>}
    {preferences?.invalidFields.includes("defaultAlbumId") && <p className="error" role="alert">{t("个人默认相册已失效，请明确选择一本可上传相册。")}<button onClick={() => setPicker(true)}>{t("重新选择相册")}</button></p>}
    {preferences?.invalidFields.includes("defaultStorageLocationId") && <p className="error" role="alert">{t("个人存储位置已失效，本次将使用当前有效位置「")}{storageName || tf("位置 {0}", preferences.effective.defaultStorageLocationId)}」。</p>}
    {notice && <p className="success-banner" role="status">{notice}</p>}
    {!!items.length && <>
      <div className="upload-queue-heading"><h2>{items.length}{t("张图片")}<span>· {formatBytes(items.reduce((sum, item) => sum + item.file.size, 0))}</span></h2>
        <button disabled={busy} onClick={() => remove()}>{t("清空队列")}</button></div>
      <div className="upload-queue">{items.map(item => <article key={item.id} className={`upload-item ${item.status}${item.duplicateCandidates ? " has-duplicates" : ""}`}>
        <div className="upload-preview"><img src={item.preview} alt={item.file.name} />
          <button className="icon" disabled={busy} aria-label={tf("移除 {0}", item.file.name)} onClick={() => remove(item.id)}><X size={16} /></button></div>
        <strong title={item.file.name}>{item.file.name}</strong>
        <span>{formatBytes(item.file.size)} · {({queued: t("待上传"), uploading: t("上传中…"), done: t("已上传"), error: t("上传失败")})[item.status]}</span>
        {item.error && <p className="error">{item.error}</p>}
        {item.duplicateCandidates && <div className="upload-duplicates">
          <p>{tf("找到 {0} 张本人或公开可见的相同原图。其他人的私密图片不会列出。", item.duplicateCandidates.length)}</p>
          <ul>{item.duplicateCandidates.map(candidate => <li key={candidate.id}>
            {candidate.thumbnail && <img src={candidate.thumbnail} alt="" loading="lazy" />}
            <a href={`/?scope=${candidate.canEdit || candidate.uploadOwner?.id === user?.id ? "mine" : "public"}&photo=${candidate.id}`}>{photoTitle(candidate)} · ID {candidate.id}</a>
          </li>)}</ul>
          {item.canKeep && !item.keepPreview && <button type="button" disabled={busy} onClick={() => setItems(current => current.map(row => row.id === item.id ? {...row, keepPreview: true} : row))}>
            {t("仍要保留独立副本")}</button>}
          {item.canKeep && item.keepPreview && <div className="upload-duplicate-confirm">
            <p>{t("确认另存一份原图？这会占用一份上传容量。")}</p>
            <button type="button" className="primary" disabled={busy || !targetId || !target?.canEdit} onClick={() => void uploadBatch([item], targetId!, targetSource === "preference", true)}>{t("确认保留副本")}</button>
            <button type="button" onClick={() => setItems(current => current.map(row => row.id === item.id ? {...row, keepPreview: false} : row))}>{t("取消")}</button>
          </div>}
        </div>}
        {item.photo && <div className="upload-result-links"><a href={item.photo.original} target="_blank" rel="noreferrer">{t("原图")}</a><button onClick={() => copyLinks(item.photo)}><Copy size={13} />{t("复制链接")}</button></div>}
      </article>)}</div>
    </>}
    <div className="upload-options">
      <div><h2><Folder size={18} />{t("目标相册")}</h2>
        <p>{user ? currentAlbum?.name || (targetId ? t("正在加载目标相册…") : t("选择相册或建立一本新相册")) : t("登录后选择相册，已选图片会保留在这一页。")}</p>
        {currentAlbum && <span className="hint">{target?.effectivePublic ? t("公开相册 · 访客可浏览") : t("私密相册 · 链接仍需权限，不会公开到首页")}</span>}
        {user && preferences && <span className="hint">{targetSource === "preference" ? t("个人默认相册") : targetSource === "explicit" ? t("本次明确选择") : t("尚未指定相册")}{t("· 新图存储：")}{storageName || tf("位置 {0}", preferences.effective.defaultStorageLocationId)}{t("· 贴上后")}{preferences.values.pasteMode === "direct" ? t("直接上传") : t("等待确认")}</span>}
      </div>
      <button disabled={busy || completed > 0} title={completed ? t("清空本批队列后可改选相册") : undefined} onClick={() => user ? setPicker(true) : login()}>{user ? t("选择／建立相册") : t("登录账号")}</button>
    </div>
    {targetId && !target && user && <button onClick={() => setTargetRevision(v => v + 1)}>{t("重新加载相册")}</button>}
    <footer className="upload-submit">
      <div aria-live="polite">{busy ? tf("正在上传 · 已完成 {0} / {1}", completed, items.length) : completed ? tf("已上传 {0} / {1} 张，缩略图在背景处理。", completed, items.length) : lastCompletedCount ? tf("本次成功 {0} 张，缩略图在背景处理。", lastCompletedCount) : t("确认图片与存储位置后开始上传。")}</div>
      {batchFiles && batchBytes && <p className="hint">{tf("服务端每批最多 {0} 张、总量 {1}；超出会分批提交，每张结果单独显示。", batchFiles, formatBytes(batchBytes))}</p>}
      {batchConfirmed && targetId && <p role="status">{tf("确认向「{0}」上传待处理的 {1} 张图片？服务端逐批检查格式、容量及重复候选。", currentAlbum?.name || targetId,
        items.filter(item => item.status === "queued" || item.status === "error" && !item.duplicateCandidates).length)}</p>}
      <div className="upload-submit-actions">
        {!!completed && <button onClick={() => copyLinks()}><Copy size={15} />{t("复制全部链接")}</button>}
        {!!(completed || lastCompletedCount) && lastUploadedAlbumId && <button onClick={() => navigate(`scope=mine&album=${lastUploadedAlbumId}`)}>{t("查看相册")}</button>}
        <button className="primary" disabled={busy || !pending || !canAccept || (!!user && !target?.canEdit)} onClick={() => user ? void start() : login()}>
          {pending ? <Upload size={17} /> : <Check size={17} />}{busy ? t("上传中…") : !user ? t("登录后上传") : batchConfirmed ? t("确认服务端批次上传") : items.some(item => item.status === "error") ? t("重试未完成图片") : t("开始上传")}</button>
        {batchConfirmed && <button type="button" onClick={() => setBatchConfirmation("")}>{t("取消")}</button>}
      </div>
    </footer>
    {picker && <UploadAlbumPicker close={() => setPicker(false)} choose={id => { setTargetId(id); setTargetSource("explicit"); setPicker(false); }} create={parent => { setPicker(false); setCreate({parent}); }} />}
    {create && <AlbumEditor parent={create.parent} defaultVisibility={preferences?.effective.defaultVisibility || siteInfo?.upload?.defaultVisibility}
      close={() => setCreate(null)} saved={(album?: Album) => { setCreate(null); if (album) { setTargetId(album.id); setTargetSource("explicit"); } }} />}
  </section>;
}
