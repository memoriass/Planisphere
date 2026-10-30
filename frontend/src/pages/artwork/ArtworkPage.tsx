import { t, tf } from "../../locales/i18n";
import { useEffect, useRef, useState } from "react";
import { ArrowLeft, ArrowUpRight, Download, Folder, UserRound } from "lucide-react";
import { api, albumsUrl, formatBytes, photoTitle, type AlbumPage, type MediaDetails, type Photo, type PhotoPage, type User } from "../../services/api";
import { PhotoViewer } from "./PhotoViewer";
import { BackgroundRemoval } from "./BackgroundRemoval";
import { Modal } from "../../components/Modal";
import { useTransparency } from "../../components/TransparencyPreferences";
import { ArtworkMetadataEditor } from "./ArtworkMetadataEditor";
import { MediaTagBatchEditor } from "../../components/MediaTagBatchEditor";
import { MediaDuplicatePanel } from "./MediaDuplicatePanel";
import { MediaTrashPanel } from "./MediaTrashPanel";
import { formatSiteDate, useBranding } from "../../app/branding";

export function ArtworkPage({ id, initialPhoto, user, scope, back, openPhoto, openAlbum, searchTag, openLocalTags, metadataSaved, mediaTrashed, mediaRestored }: {
  id: number; initialPhoto: Photo | null; back: () => void; openPhoto: (photo: Photo) => void;
  openAlbum: (id: number) => void; searchTag: (tag: string) => void;
  openLocalTags: () => void;
  user: User | null; scope: "public" | "mine"; metadataSaved: (details: MediaDetails) => void;
  mediaTrashed: (details: MediaDetails) => void; mediaRestored: () => void;
}) {
  const [details, setDetails] = useState<MediaDetails | null>(null);
  const branding = useBranding();
  const transparency = useTransparency();
  const imageBackground = transparency;
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const [related, setRelated] = useState<Photo[]>([]);
  const [relatedError, setRelatedError] = useState("");
  const [original, setOriginal] = useState(false);
  const [removingBackground, setRemovingBackground] = useState(false);
  const [moreOpen, setMoreOpen] = useState(false);
  const [moreAction, setMoreAction] = useState<"duplicates" | "trash" | null>(null);
  const moreSummary = useRef<HTMLElement>(null);
  const [imageError, setImageError] = useState(false);
  const [animationPlaying, setAnimationPlaying] = useState(false);
  const [animationLoading, setAnimationLoading] = useState(false);
  const [animationError, setAnimationError] = useState("");
  const [animationAttempt, setAnimationAttempt] = useState(0);
  const [editing, setEditing] = useState(false);
  const [editingTags, setEditingTags] = useState(false);
  const [savedMessage, setSavedMessage] = useState("");
  const [tagCategories, setTagCategories] = useState<Record<string, string>>({});
  const [tagCategoryError, setTagCategoryError] = useState("");
  const [trashedVersion, setTrashedVersion] = useState<number | null>(null);
  const [restorePreview, setRestorePreview] = useState(false);
  const [restoreError, setRestoreError] = useState("");
  const [restoreBusy, setRestoreBusy] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    api<MediaDetails>(`/media/${id}/details?scope=${scope}`, "GET", undefined, controller.signal)
      .then(async data => {
        if (scope === "public") {
          const albumPage = await api<AlbumPage>(albumsUrl(data.albumId, "public", null, 1), "GET", undefined, controller.signal);
          if (!albumPage.effectivePublic) throw new Error(t("找不到公开作品，或此作品的相册尚未公开。"));
        }
        setDetails(data);
        return api<PhotoPage>(`/albums/${data.albumId}/media?scope=${scope}&limit=7`, "GET", undefined, controller.signal)
          .then(page => setRelated(page.items.filter(photo => photo.id !== id && photo.status === "ready").slice(0, 6)))
          .catch(reason => { if (!controller.signal.aborted) setRelatedError(reason.message); });
      }).catch(reason => { if (!controller.signal.aborted) setError(reason.message); });
    return () => controller.abort();
  }, [id, retry, user?.id, scope]);
  useEffect(() => {
    if (!details?.tags.length) { setTagCategories({}); setTagCategoryError(""); return; }
    const controller = new AbortController();
    let active = true;
    const tags = details.tags;
    Promise.allSettled(tags.map(tag => api<{items: {name: string; aliases: string[]; categoryName: string}[]}>(
      `/tags/suggest?scope=${scope}&limit=20&q=${encodeURIComponent(tag)}`, "GET", undefined, controller.signal)))
      .then(results => {
        if (!active) return;
        setTagCategories(Object.fromEntries(results.flatMap((result, index) => {
          if (result.status !== "fulfilled") return [];
          const match = result.value.items.find(item => item.name === tags[index] || item.aliases.includes(tags[index]));
          return match ? [[tags[index], match.categoryName]] : [];
        })));
        setTagCategoryError(results.some(result => result.status === "rejected") ? t("部分标签类型读取失败，请重试作品页。") : "");
      });
    return () => { active = false; controller.abort(); };
  }, [details?.tags, scope]);
  const photo: Photo | null = details ? {...details, albumPath: details.albumPath.map(album => album.name).join(" / ")}
    : scope === "mine" && initialPhoto?.id === id ? initialPhoto : null;
  const animationAvailable = photo?.animationStatus === "ready" && !!photo.animationPreview;
  const album = details?.albumPath.at(-1);
  const canEdit = scope === "mine" && !!user && details?.canEdit && details.metadataVersion !== undefined;
  const canTag = scope === "mine" && !!user && !!details?.canEdit;
  const canManage = !!user && !!details?.canEdit;
  const source = details?.sourceUrl?.trim() || details?.source?.trim();
  let sourceUrl: string | null = null;
  try { const parsed = new URL(source || ""); if (["https:", "http:"].includes(parsed.protocol)) sourceUrl = parsed.href; } catch { /* Non-URL source text is displayed verbatim. */ }

  if (trashedVersion !== null) return <main className="artwork-page artwork-trashed">
    <h1>{t("图片已移入回收状态")}</h1>
    <p>{t("原图及引用仍保留；恢复后会重新出现在允许浏览的范围。")}</p>
    {restoreError && <p className="error" role="alert">{restoreError}</p>}
    {!restorePreview ? <button type="button" onClick={() => setRestorePreview(true)}>{t("恢复这张图片")}</button> : <div className="media-trash-preview">
      <p>{t("确认恢复这张图片及其原有标签、集合引用？")}</p>
      <button type="button" className="primary" disabled={restoreBusy} onClick={async () => {
        setRestoreBusy(true); setRestoreError("");
        try {
          await api(`/media/${id}/restore`, "POST", {version: trashedVersion, confirm: true});
          setTrashedVersion(null); setRestorePreview(false); setDetails(null); setRetry(value => value + 1); mediaRestored();
        } catch (reason) { setRestoreError((reason as Error).message); }
        finally { setRestoreBusy(false); }
      }}>{t("确认恢复")}</button><button type="button" onClick={() => setRestorePreview(false)}>{t("取消")}</button>
    </div>}
    <button type="button" onClick={back}>{t("返回图片墙")}</button>
  </main>;

  return <main className="artwork-page">
    <button className="artwork-back" onClick={back}><ArrowLeft size={18} />{t("返回图片墙")}</button>
    {error ? <div className="error banner" role="alert">{error}<button onClick={() => {setError(""); setRetry(value => value + 1);}}>{t("重试")}</button></div> :
    <div className="artwork-layout">
      <article className="artwork-content">
        <div className="artwork-image-stage">
          {photo ? <button className="artwork-image" aria-label={t("单击查看原图")} onClick={() => { setAnimationPlaying(false); setAnimationLoading(false); setOriginal(true); }}>
            <img key={retry} style={imageBackground} src={photo.preview || photo.thumbnail || undefined} alt={photoTitle(photo)}
              width={photo.width} height={photo.height} onError={() => setImageError(true)} />
            {animationAvailable && animationPlaying && <img key={animationAttempt} className="artwork-animation"
              style={{...imageBackground, opacity: animationLoading ? 0 : 1}} src={photo.animationPreview!} alt=""
              width={photo.width} height={photo.height} onLoad={() => setAnimationLoading(false)}
              onError={() => {setAnimationPlaying(false); setAnimationLoading(false); setAnimationError(t("动画预览加载失败；请重试或下载原图。"));}} />}
          </button> : <p role="status">{t("正在加载作品…")}</p>}
          {imageError && <p className="error" role="alert">{t("图片加载失败")}<button onClick={() => {setImageError(false); setRetry(value => value + 1);}}>{t("重试")}</button></p>}
        </div>
        <div className="artwork-description">
          <div className="artwork-actions">
            <span>{t("单击图片查看原图")}</span>
            {animationAvailable && <button type="button" aria-pressed={animationPlaying} onClick={() => {
              if (animationPlaying) {setAnimationPlaying(false); setAnimationLoading(false);}
              else {setAnimationError(""); setAnimationLoading(true); setAnimationAttempt(value => value + 1); setAnimationPlaying(true);}
            }}>{animationPlaying ? t("暂停动画") : t("播放动画")}</button>}
            {photo && <a href={photo.original} download><Download size={17} />{t("下载原图")}</a>}
            {photo && <button type="button" onClick={() => setRemovingBackground(true)}>{t("二次元抠图（试用）")}</button>}
            {canManage && <details className="artwork-more" open={moreOpen} onBlur={event => {
              if (!event.currentTarget.contains(event.relatedTarget)) setMoreOpen(false);
            }} onKeyDown={event => {
              if (event.key === "Escape" && moreOpen) {event.preventDefault(); setMoreOpen(false); moreSummary.current?.focus();}
            }}>
              <summary ref={moreSummary} onClick={event => {event.preventDefault(); setMoreOpen(value => !value);}}>⋯ {t("更多")}</summary>
              <div className="artwork-more-options">
                <button type="button" onClick={() => {setMoreOpen(false); setMoreAction("duplicates");}}>{t("检查重复图片")}</button>
                <button type="button" onClick={() => {setMoreOpen(false); setMoreAction("trash");}}>{t("回收这张图片")}</button>
              </div>
            </details>}
          </div>
          {animationLoading && <p role="status" className="artwork-metadata-note">{t("正在加载动画预览…")}</p>}
          {animationError && <p role="alert" className="error">{animationError}<button type="button" onClick={() => {
            setAnimationError(""); setAnimationLoading(true); setAnimationAttempt(value => value + 1); setAnimationPlaying(true);
          }}>{t("重试")}</button></p>}
          <h1>{photo ? photoTitle(photo) : t("作品")}</h1>
          {photo?.creatorName && <p className="artwork-creator">{t("作者：")}<strong>{photo.creatorName}</strong></p>}
          {photo?.sourceId && <p className="artwork-source-id">{photo.sourceProvider === "pixiv" ? "Pixiv ID" : t("来源作品 ID")}：{photo.sourceId}</p>}
          {canEdit && <button onClick={() => { setSavedMessage(""); setEditing(true); }}>{t("编辑作品资料")}</button>}
          {canTag && <button onClick={() => { setSavedMessage(""); setEditingTags(true); }}>{t("维护正式标签")}</button>}
          {canEdit && user?.admin && <button onClick={openLocalTags}>{t("查看本地打标")}</button>}
          {savedMessage && <p role="status">{savedMessage}</p>}
          {details?.metadataStatus === "ambiguous" && <p className="artwork-metadata-note">{t("档名中的作者或标题有歧义，等待人工确认。")}</p>}
          {details?.animated === true && !animationAvailable && <p className="artwork-metadata-note">{t("此动画目前只有静态预览。")}
            {details.animationReason && <> {t(details.animationReason)}</>}</p>}
          {details?.tags.length ? <div className="artwork-tags" aria-label={t("作品标签")}>
            {details.tags.map(tag => <span className="artwork-tag" key={tag}><button onClick={() => searchTag(tag)}>#{tag}</button>
              {tagCategories[tag] && <small>{t(tagCategories[tag])}</small>}</span>)}
          </div> : null}
          {tagCategoryError && <p className="error" role="alert">{tagCategoryError}</p>}
          {details && <>
            <p className="artwork-date">{t("上传于")}<time dateTime={details.createdAt}>{formatSiteDate(details.createdAt, branding, { dateStyle: "medium", timeStyle: "short" })}</time></p>
            {details.sourcePublishedAt && <p className="artwork-date">{t("原作发布于")}<time dateTime={details.sourcePublishedAt}>{formatSiteDate(details.sourcePublishedAt, branding, { dateStyle: "medium", timeStyle: "short" })}</time></p>}
            {source && <div className="artwork-source"><strong>{t("来源")}</strong>{sourceUrl ?
              <a href={sourceUrl} target="_blank" rel="noreferrer">{details.sourceProvider === "pixiv" ? t("在 Pixiv 查看原作品") : t("查看原作品")}<ArrowUpRight size={15} /></a> : <p>{source}</p>}</div>}
            {details.source && details.sourceUrl && details.source.trim() !== details.sourceUrl.trim() &&
              <div className="artwork-source"><strong>{t("原始来源记录")}</strong><p>{details.source}</p></div>}
            <div className="artwork-owner"><UserRound size={24} /><div><strong>{details.ownerName}</strong><span>{t("上传者")}</span></div></div>
            <nav className="artwork-path" aria-label={t("作品相册路径")}>
              <Folder size={16} />{details.albumPath.map((part, index) => <span key={part.id}>
                {index > 0 && <span aria-hidden="true"> / </span>}<button onClick={() => openAlbum(part.id)}>{part.name}</button>
              </span>)}
            </nav>
            <details className="artwork-file-info"><summary>{t("文件信息")}</summary>
              <dl><dt>{t("原始档名")}</dt><dd>{details.name}</dd><dt>{t("尺寸")}</dt><dd>{details.width} × {details.height}</dd><dt>{t("格式")}</dt><dd>{details.mime}</dd>
                <dt>{t("大小")}</dt><dd>{formatBytes(details.sizeBytes)}</dd></dl>
            </details>
          </>}
        </div>
      </article>
      {details && <aside className="artwork-collection" aria-label={t("相册与其他作品")}>
        {album && <button className="artwork-album" onClick={() => openAlbum(album.id)}><Folder size={18} /><span>{album.name}</span><ArrowUpRight size={16} /></button>}
        <div className="artwork-related-heading"><h2>{t("同相册作品")}</h2>{album && <button onClick={() => openAlbum(album.id)}>{t("查看全部")}</button>}</div>
        {relatedError ? <p role="alert" className="error">{t("同相册作品加载失败")}<button onClick={() => {setRelatedError(""); setRetry(value => value + 1);}}>{t("重试")}</button></p> :
          related.length ? <div className="artwork-related">{related.map(item => <button key={item.id} aria-label={tf("查看作品：{0}", photoTitle(item))} title={photoTitle(item)} onClick={() => openPhoto(item)}>
            <img src={item.thumbnail!} alt={photoTitle(item)} loading="lazy" />
          </button>)}</div> : <p className="muted">{t("此相册没有其他已就绪的图片。")}</p>}
      </aside>}
    </div>}
    {original && photo && <PhotoViewer photo={photo} background={imageBackground} close={() => setOriginal(false)} />}
    {photo && <BackgroundRemoval photo={photo} open={removingBackground} signedIn={!!user} close={() => setRemovingBackground(false)} />}
    {moreAction && details && <Modal title={moreAction === "duplicates" ? t("检查重复图片") : t("回收这张图片")}
      description={moreAction === "duplicates" ? t("查看可能重复的图片，由你决定如何处理。") : t("先查看回收影响，再决定是否确认。")}
      close={() => {setMoreAction(null); window.requestAnimationFrame(() => moreSummary.current?.focus());}}>
      {moreAction === "duplicates" ? <MediaDuplicatePanel mediaId={details.id} /> : <MediaTrashPanel id={details.id}
        title={details.displayTitle || details.name} trashed={version => {setMoreAction(null); setTrashedVersion(version); setDetails(null); mediaTrashed(details);}} />}
    </Modal>}
    {editing && details && <ArtworkMetadataEditor details={details} close={() => setEditing(false)} saved={updated => {
      setDetails(updated); setEditing(false); setSavedMessage(t("已加载最新作品资料。")); metadataSaved(updated);
    }} />}
    {editingTags && details && <MediaTagBatchEditor media={[{id: details.id, title: photo ? photoTitle(photo) : details.name}]}
      currentTags={(details.tagIds || []).map((tagId, index) => ({id: tagId, name: details.tags[index] || String(tagId)}))}
      close={() => setEditingTags(false)} saved={() => {
        void api<MediaDetails>(`/media/${id}/details?scope=mine`).then(updated => {
          setDetails(updated); metadataSaved(updated); setSavedMessage(t("正式标签已更新。"));
        }).catch(reason => { setSavedMessage(`${t("标签已更新，但重读失败：")}${(reason as Error).message}`); });
      }} />}
  </main>;
}
