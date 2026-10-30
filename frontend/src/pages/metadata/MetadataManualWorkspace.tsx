import { t, tf, formatInterfaceDate } from "../../locales/i18n";
import { useEffect, useState } from "react";
import { FolderOpen, RefreshCw } from "lucide-react";
import { api, albumsUrl, type AlbumPage, type MediaDetails, type Photo, type PhotoPage } from "../../services/api";
import { UploadAlbumPicker } from "../upload/UploadAlbumPicker";
import { Modal } from "../../components/Modal";
import { MetadataCandidateReview } from "./MetadataCandidateReview";
import type { MetadataJob, MetadataPreview, MetadataProviderName, MetadataProviderStatus } from "../../services/metadata-api";

const providerNames: Record<MetadataProviderName, string> = {
  filename: "本地文件名解析", vision: "AI 视觉接口", danbooru: "Danbooru MD5", saucenao: "SauceNAO 搜图",
};
const providerData: Record<MetadataProviderName, string> = {
  filename: "仅在本站解析，不外发", vision: "向配置的 AI 接入点发送缩小图片",
  danbooru: "向 Danbooru 发送原件 MD5", saucenao: "向 SauceNAO 发送缩小图片",
};
const jobStatus = { queued: "排队中", running: "处理中", ready: "已完成", partial: "部分完成",
  failed: "失败", cancelled: "已取消" } as const;

export function MetadataManualWorkspace({ initialAlbumId, initialMediaId, ownerId, openSettings }: {
  initialAlbumId: number | null;
  initialMediaId: number | null;
  ownerId: number;
  openSettings: (section: string) => void;
}) {
  const [albumId, setAlbumId] = useState(initialAlbumId);
  const [mediaId, setMediaId] = useState(initialMediaId);
  const [range, setRange] = useState<"media" | "album">(initialMediaId ? "media" : "album");
  const [limit, setLimit] = useState("20");
  const [album, setAlbum] = useState<AlbumPage | null>(null);
  const [photos, setPhotos] = useState<Photo[]>([]);
  const [next, setNext] = useState<number | null>(null);
  const [picker, setPicker] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [mediaError, setMediaError] = useState("");
  const [mediaName, setMediaName] = useState("");
  const [mediaChecking, setMediaChecking] = useState(false);
  const [revision, setRevision] = useState(0);
  const [providers, setProviders] = useState<MetadataProviderStatus[] | null>(null);
  const [providerError, setProviderError] = useState("");
  const [providerRevision, setProviderRevision] = useState(0);
  const [selectedProviders, setSelectedProviders] = useState<MetadataProviderName[]>(["filename"]);
  const [preview, setPreview] = useState<MetadataPreview | null>(null);
  const [previewBusy, setPreviewBusy] = useState(false);
  const [previewError, setPreviewError] = useState("");
  const [confirmExternal, setConfirmExternal] = useState(false);
  const [jobs, setJobs] = useState<MetadataJob[]>([]);
  const [jobsLoaded, setJobsLoaded] = useState(false);
  const [activeJob, setActiveJob] = useState<MetadataJob | null>(null);
  const [jobBusy, setJobBusy] = useState(false);
  const [jobError, setJobError] = useState("");
  const [retryJob, setRetryJob] = useState<MetadataJob | null>(null);
  const [reviewMediaId, setReviewMediaId] = useState<number | null>(null);

  useEffect(() => {
    let active = true;
    setAlbum(null); setPhotos([]); setNext(null); setError("");
    if (!albumId) return;
    setLoading(true);
    Promise.all([
      api<AlbumPage>(albumsUrl(albumId, "mine")),
      api<PhotoPage>(`/albums/${albumId}/media?scope=mine&limit=48`),
    ]).then(([albumPage, mediaPage]) => {
      if (!albumPage.canEdit) throw new Error(t("当前账户不能管理这个相册。"));
      if (active) { setAlbum(albumPage); setPhotos(mediaPage.items); setNext(mediaPage.next); }
    }).catch(reason => { if (active) setError((reason as Error).message); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [albumId, revision]);

  useEffect(() => {
    let active = true;
    setMediaError(""); setMediaName("");
    if (range !== "media" || !mediaId) { setMediaChecking(false); return; }
    if (!albumId) {
      setMediaError(t("无法确认所打开作品的相册或编辑权限，请更换相册后选择素材。"));
      setMediaChecking(false);
      return;
    }
    setMediaChecking(true);
    api<MediaDetails>(`/media/${mediaId}/details?scope=mine`)
      .then(details => {
        if (active) {
          if (!details.canEdit || details.albumId !== albumId)
            setMediaError(t("当前账户不能处理这张素材，或它不属于所选相册。请更换相册或素材。"));
          else setMediaName(details.displayTitle || details.name);
        }
      })
      .catch(reason => { if (active) setMediaError(tf("无法处理这张素材：{0}。请更换相册或素材。", (reason as Error).message)); })
      .finally(() => { if (active) setMediaChecking(false); });
    return () => { active = false; };
  }, [albumId, mediaId, range]);

  useEffect(() => {
    let active = true;
    setProviderError("");
    api<{items: MetadataProviderStatus[]}>("/admin/metadata/providers")
      .then(result => { if (active) setProviders(result.items); })
      .catch(reason => { if (active) setProviderError((reason as Error).message); });
    return () => { active = false; };
  }, [providerRevision]);

  useEffect(() => {
    let active = true;
    api<{items: MetadataJob[]}>("/admin/metadata/jobs?limit=20")
      .then(result => { if (active) {
        setJobs(result.items); setJobsLoaded(true);
        if (initialMediaId) setActiveJob(current => current || result.items.find(item => item.mediaIds.includes(initialMediaId)) || null);
      } })
      .catch(reason => { if (active) setJobError((reason as Error).message); });
    return () => { active = false; };
  }, [initialMediaId]);

  useEffect(() => {
    if (!activeJob || !["queued", "running"].includes(activeJob.status)) return;
    let active = true;
    const timer = window.setTimeout(() => {
      api<MetadataJob>(`/admin/metadata/jobs/${activeJob.id}`)
        .then(result => { if (active) {
          setActiveJob(result);
          setJobs(current => [result, ...current.filter(item => item.id !== result.id)].slice(0, 20));
        } })
        .catch(reason => { if (active) setJobError((reason as Error).message); });
    }, 5000);
    return () => { active = false; window.clearTimeout(timer); };
  }, [activeJob]);

  useEffect(() => {
    if (activeJob && ["ready", "partial", "failed"].includes(activeJob.status) && !reviewMediaId)
      setReviewMediaId(activeJob.mediaIds[0] || null);
  }, [activeJob, reviewMediaId]);

  useEffect(() => { setPreview(null); setConfirmExternal(false); }, [albumId, mediaId, range, limit, selectedProviders]);

  useEffect(() => {
    if (!providers) return;
    setSelectedProviders(current => {
      const allowed = current.filter(name => name === "filename" || providers.some(item => item.provider === name &&
        (item.state === "ready" || item.state === "cooldown") && !!albumId &&
        item.allowedAlbumIds.includes(albumId) && item.allowedUserIds.includes(ownerId)));
      return allowed.length === current.length ? current : allowed;
    });
  }, [albumId, ownerId, providers]);

  const selectedAlbum = album?.path.at(-1);
  const jobTarget = (ids: number[]) => ids.length === 1
    ? ids[0] === mediaId && mediaName ? mediaName
      : photos.find(photo => photo.id === ids[0])?.displayTitle || photos.find(photo => photo.id === ids[0])?.name || t("其他作品")
    : tf("{0} 张作品", ids.length);
  const externalTransmissions = preview?.transmissions.filter(item => item.provider !== "filename") || [];
  const limitNumber = Number(limit);
  return <section className="metadata-manual" aria-labelledby="metadata-manual-heading">
    <header><h2 id="metadata-manual-heading">{t("手动处理")}</h2>
      <p>{t("为一张作品或当前相册补充资料。运行前先核对处理范围和发送内容。")}</p></header>

    <section className="metadata-section" aria-labelledby="metadata-target-heading">
      <div className="metadata-section-head"><div><span className="metadata-step">01</span>
        <h2 id="metadata-target-heading">{t("选择处理范围")}</h2></div>
        <button type="button" onClick={() => setPicker(true)}><FolderOpen size={16} />{albumId ? t("更换相册") : t("选择相册")}</button></div>
      {!albumId ? <><p className="hint">{t("先选择自己可管理的相册。打开作品或相册后从顶栏进入，可自动带入当前位置。")}</p>
          {mediaError && <p className="error" role="alert">{mediaError}</p>}</>
        : error ? <p className="error" role="alert">{t("无法处理当前相册：")}{error} <button type="button" onClick={() => setRevision(value => value + 1)}>{t("重试")}</button></p>
          : loading || !album ? <p role="status">{t("正在读取相册与素材…")}</p> : <>
            {initialAlbumId === albumId && <p className="hint">{t("已带入打开时的相册位置；尚未处理或发送任何素材。")}</p>}
            <p className="metadata-current"><strong>{selectedAlbum?.name || tf("相册 {0}", albumId)}</strong><span>{t("仅列出当前账户可管理的素材")}</span></p>
            <div className="metadata-range" role="group" aria-label={t("处理范围")}>
              <label><input type="radio" name="metadata-range" checked={range === "album"}
                onChange={() => { setRange("album"); setMediaId(null); }} />{t("当前相册")}</label>
              <label><input type="radio" name="metadata-range" checked={range === "media"}
                onChange={() => setRange("media")} />{t("单张素材")}</label>
            </div>
            {range === "album" && <label className="metadata-limit">{t("最多处理直属素材")}<input type="number" min={1} max={20} value={limit} onChange={event => setLimit(event.target.value)} />
              <span className="hint">{t("单次最多 20 张，不递归进入子相册。")}</span>
            </label>}
            {range === "media" && mediaId && <p className="hint">{t("已选作品：")}{mediaName || t("正在确认…")}</p>}
            {range === "media" && mediaChecking && <p role="status">{t("正在确认素材权限…")}</p>}
            {range === "media" && mediaError && <p className="error" role="alert">{mediaError}</p>}
            {range === "media" && <div className="metadata-media-list" role="group" aria-label={t("选择素材")}>
              {photos.map(photo => <button type="button" key={photo.id}
                className={mediaId === photo.id ? "selected" : ""} aria-pressed={mediaId === photo.id}
                onClick={() => setMediaId(photo.id)}>
                {photo.thumbnail && <img src={photo.thumbnail} alt="" loading="lazy" />}
                <span>{photo.displayTitle || photo.name}</span>
              </button>)}
              {!photos.length && <p className="hint">{t("此相册暂无素材。")}</p>}
            </div>}
            {range === "media" && next && <button type="button" className="metadata-more" onClick={async () => {
              setError("");
              try {
                const result = await api<PhotoPage>(`/albums/${albumId}/media?scope=mine&limit=48&before=${next}`);
                setPhotos(current => [...current, ...result.items]); setNext(result.next);
              } catch (reason) { setError((reason as Error).message); }
            }}><RefreshCw size={15} />{t("加载更多素材")}</button>}
          </>}
    </section>

    <section className="metadata-section" aria-labelledby="metadata-source-heading">
      <div className="metadata-section-head"><div><span className="metadata-step">02</span>
        <h2 id="metadata-source-heading">{t("选择补充方式")}</h2></div></div>
      {providerError && <p className="error" role="alert">{t("提供者状态读取失败：")}{providerError}
        <button type="button" onClick={() => setProviderRevision(value => value + 1)}>{t("重试")}</button></p>}
      {!providers && !providerError && <p role="status">{t("正在读取可用服务…")}</p>}
      {providers && <div className="metadata-provider-choices">{providers.map(provider => {
        const globallyReady = provider.provider === "filename" || provider.state === "ready" || provider.state === "cooldown";
        const allowed = provider.provider === "filename" || !!albumId &&
          provider.allowedAlbumIds.includes(albumId) && provider.allowedUserIds.includes(ownerId);
        const ready = globallyReady && allowed;
        const chosen = selectedProviders.includes(provider.provider);
        return <label key={provider.provider} className={chosen ? "selected" : ""}>
          <input type="checkbox" checked={chosen} disabled={!ready}
            onChange={event => setSelectedProviders(current => event.target.checked
              ? [...current, provider.provider] : current.filter(name => name !== provider.provider))} />
          <span><strong>{t(providerNames[provider.provider])}</strong><small>{t(providerData[provider.provider])}</small>
            {provider.state === "cooldown" && <small>{t("冷却至")}{provider.nextAllowedAt ? formatInterfaceDate(provider.nextAllowedAt) : t("稍后")}</small>}
            {!ready && <small>{!globallyReady ? tf("状态：{0}", provider.state === "disabled" ? t("未启用") :
              provider.state === "paused" ? t("认证失败后暂停，请到设置更新凭据或地址") : t("待配置"))
              : t("服务已启用，但当前账户或相册未在授权范围")}</small>}</span>
        </label>;
      })}</div>}
      <div className="metadata-settings-links"><button type="button" onClick={() => openSettings("metadata-ai")}>{t("AI 接入设置")}</button>
        <button type="button" onClick={() => openSettings("metadata-search")}>{t("搜图服务设置")}</button></div>
      <p className="hint">{t("文件名解析留在本站。AI 给出的是候选描述，不能据此认定原作者或来源。")}</p>
      {previewError && <p className="error" role="alert">{previewError}</p>}
      <div className="actions"><button type="button" className="primary"
        disabled={previewBusy || selectedAlbum?.id !== albumId || !!error || !albumId || range === "media" && (!mediaId || mediaChecking || !!mediaError) || !selectedProviders.length || !providers ||
          range === "album" && (!Number.isInteger(limitNumber) || limitNumber < 1 || limitNumber > 20)}
        onClick={async () => {
          setPreviewBusy(true); setPreviewError(""); setPreview(null);
          try {
            const result = await api<MetadataPreview>("/admin/metadata/preview", "POST", {
              scope: range === "media" ? {mediaIds: [mediaId]} : {albumId, limit: limitNumber},
              providers: selectedProviders,
            });
            setPreview(result); setConfirmExternal(false);
          } catch (reason) { setPreviewError((reason as Error).message); }
          finally { setPreviewBusy(false); }
        }}>{previewBusy ? t("准备中…") : t("预览范围与发送内容")}</button></div>
    </section>
    {preview && <section className="metadata-section" aria-label={t("运行前确认")}>
      <div className="metadata-section-head"><div><span className="metadata-step">03</span><h2>{t("确认运行")}</h2></div></div>
      <p className="hint">{t("这是待处理范围与发送内容的预览。当前仅供核对，尚未向外部服务发送任何数据。")}</p>
      <p>{t("选中")}{preview.counts.selected}{t("张，符合条件")}{preview.counts.eligible}{t("张；预览有效至")}{formatInterfaceDate(preview.expiresAt)}。</p>
      {preview.excluded.length > 0 && <div className="metadata-exclusions"><strong>{t("已排除")}</strong>
        <ul>{preview.excluded.map((item, index) => <li key={item.mediaId}>{t("第")}{index + 1}{t("张作品：")}{item.reason}</li>)}</ul></div>}
      {externalTransmissions.length ? <>
        <p>{t("运行后将按下列范围发出数据；此时尚未发送：")}</p>
        <ul className="metadata-transmissions">{externalTransmissions.map((item, index) => <li key={`${item.provider}:${index}`}>
          <strong>{t(providerNames[item.provider])}</strong> → {item.destination}；{item.mediaCount}{t("张；发送")}{item.dataCategories.join("、")}
        </li>)}</ul>
        <label className="metadata-confirm"><input type="checkbox" checked={confirmExternal}
          onChange={event => setConfirmExternal(event.target.checked)} />{t("我确认向上述服务发送所列数据")}</label>
      </> : <p>{t("只在本站执行本地解析，不会向外部服务发送素材、MD5 或图片。")}</p>}
      {jobError && <p className="error" role="alert">{jobError}</p>}
      <div className="actions"><button type="button" onClick={() => setPreview(null)}>{t("返回修改")}</button>
        <button type="button" className="primary" disabled={jobBusy || !preview.counts.eligible || externalTransmissions.length > 0 && !confirmExternal}
          onClick={async () => {
            setJobBusy(true); setJobError("");
            try {
              const queued = await api<{jobId: string; status: "queued"}>("/admin/metadata/jobs", "POST", {previewId: preview.previewId, confirm: true});
              setReviewMediaId(null); setPreview(null);
              try {
                const result = await api<MetadataJob>(`/admin/metadata/jobs/${queued.jobId}`);
                setActiveJob(result); setJobs(current => [result, ...current.filter(item => item.id !== result.id)].slice(0, 20));
              } catch (reason) { setJobError(tf("任务 {0} 已排队，但详情读取失败：{1}", queued.jobId, (reason as Error).message)); }
            } catch (reason) { setJobError((reason as Error).message); }
            finally { setJobBusy(false); }
          }}>{jobBusy ? t("排队中…") : externalTransmissions.length ? t("确认并排队运行") : t("确认排队本地解析")}</button></div>
    </section>}
    <section className="metadata-section" aria-labelledby="metadata-jobs-heading">
      <div className="metadata-section-head"><div><span className="metadata-step">04</span><h2 id="metadata-jobs-heading">{t("任务进度")}</h2></div>
        {activeJob && <button type="button" onClick={async () => {
          setJobError("");
          try {
            const result = await api<MetadataJob>(`/admin/metadata/jobs/${activeJob.id}`);
            setActiveJob(result); setJobs(current => [result, ...current.filter(item => item.id !== result.id)].slice(0, 20));
          } catch (reason) { setJobError((reason as Error).message); }
        }}>{t("刷新任务")}</button>}</div>
      {jobError && <p className="error" role="alert">{t("任务读取失败：")}{jobError}</p>}
      {jobsLoaded && !jobs.length && !activeJob && <p className="hint">{t("尚无任务。先预览范围和发送内容，再确认运行。")}</p>}
      {jobsLoaded && !!jobs.length && !activeJob && <p className="hint">{initialMediaId
        ? t("暂无与当前作品匹配的任务；可点选历史任务查看其他素材。")
        : t("可点选历史任务查看目标素材与候选。")}</p>}
      {!!jobs.length && <div className="metadata-job-list" role="group" aria-label={t("最近任务")}>
        {jobs.map(item => <button type="button" key={item.id} aria-pressed={activeJob?.id === item.id}
          className={activeJob?.id === item.id ? "selected" : ""}
          onClick={() => { setActiveJob(item); setReviewMediaId(null); }}>
          {t(jobStatus[item.status])} · {jobTarget(item.mediaIds)} · {formatInterfaceDate(item.createdAt)} · {item.providers.map(name => t(providerNames[name])).join("、")}
        </button>)}
      </div>}
      {activeJob && <div className="metadata-job-detail">
        <p><strong>{t(jobStatus[activeJob.status])}</strong>{t("· 目标：")}{jobTarget(activeJob.mediaIds)}{t("· 已处理")}{activeJob.completed}/{activeJob.total}{t("，失败")}{activeJob.failed}</p>
        {activeJob.nextAllowedAt && <p className="hint">{t("冷却／预算等待至")}{formatInterfaceDate(activeJob.nextAllowedAt)}。</p>}
        {activeJob.error && <p className="error" role="alert">{activeJob.error}</p>}
        <div className="actions">
          {activeJob.status === "queued" && <button type="button" disabled={jobBusy} onClick={async () => {
            setJobBusy(true); setJobError("");
            try {
              const result = await api<MetadataJob>(`/admin/metadata/jobs/${activeJob.id}/cancel`, "POST");
              setActiveJob(result); setJobs(current => [result, ...current.filter(item => item.id !== result.id)].slice(0, 20));
            } catch (reason) { setJobError((reason as Error).message); }
            finally { setJobBusy(false); }
          }}>{t("取消排队")}</button>}
          {["failed", "partial"].includes(activeJob.status) && <button type="button" disabled={jobBusy}
            onClick={() => setRetryJob(activeJob)}>{t("重试失败项")}</button>}
        </div>
        {["ready", "partial", "failed"].includes(activeJob.status) && !!activeJob.mediaIds.length && <>
          <div className="metadata-review-media" role="group" aria-label={t("选择要核对的素材")}>
            {activeJob.mediaIds.map((id, index) => <button key={id} type="button" aria-pressed={reviewMediaId === id}
              className={reviewMediaId === id ? "selected" : ""} onClick={() => setReviewMediaId(id)}>
              {photos.find(photo => photo.id === id)?.displayTitle || photos.find(photo => photo.id === id)?.name || tf("第 {0} 张作品", index + 1)}</button>)}
          </div>
        </>}
      </div>}
    </section>
    {activeJob && reviewMediaId && ["ready", "partial", "failed"].includes(activeJob.status) &&
      <MetadataCandidateReview key={`${activeJob.id}:${reviewMediaId}`} mediaId={reviewMediaId} manual />}
    {retryJob && <Modal title={t("重试失败的元数据任务")} description={t("重试可能再次向已确认的服务发送 MD5 或缩小图片，仍受当前冷却与预算限制。")}
      close={() => setRetryJob(null)}><div className="actions">
        <button type="button" onClick={() => setRetryJob(null)}>{t("取消")}</button>
        <button type="button" className="primary" disabled={jobBusy} onClick={async () => {
          setJobBusy(true); setJobError("");
          try {
            const result = await api<MetadataJob>(`/admin/metadata/jobs/${retryJob.id}/retry`, "POST", {confirm: true});
            setActiveJob(result); setJobs(current => [result, ...current.filter(item => item.id !== result.id)].slice(0, 20));
            setReviewMediaId(null); setRetryJob(null);
          } catch (reason) { setJobError((reason as Error).message); }
          finally { setJobBusy(false); }
        }}>{t("确认重试")}</button>
      </div></Modal>}
    {picker && <UploadAlbumPicker allowCreate={false} title={t("选择补充范围的相册")}
      description={t("仅列出自己可管理的相册；选择后再决定处理整个相册或其中一张素材。")}
      close={() => setPicker(false)} choose={id => {
        setAlbumId(id); setMediaId(null); setRange("album"); setPicker(false);
      }} />}
  </section>;
}
