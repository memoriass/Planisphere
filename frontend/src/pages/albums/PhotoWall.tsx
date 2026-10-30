import { t, tf } from "../../locales/i18n";
import { Image as ImageIcon, Upload } from "lucide-react";
import { api, photoTitle, type Photo, type PhotoPage } from "../../services/api";
import { useEffect, useRef, useState } from "react";
import { usePhotoFeed, type PhotoFeedCache } from "../../hooks/usePhotoFeed";
import { useMasonryWindow } from "../../hooks/useMasonryWindow";
import { PhotoCaption } from "../../components/PhotoCaption";
import { useTransparency } from "../../components/TransparencyPreferences";
import { MediaTagBatchEditor } from "../../components/MediaTagBatchEditor";
export function PhotoWall({
  photos,
  updatedPhoto,
  scope,
  albumId,
  albumName,
  viewerKey,
  cache,
  pageSize,
  canEdit,
  setLightbox,
  setUpload,
  refresh,
  setError,
  restoreAnchorId,
  restoreAnchorY,
}: {
  photos: PhotoPage;
  updatedPhoto: Photo | null;
  scope: "public" | "mine";
  albumId: number;
  albumName: string;
  viewerKey: string;
  cache: PhotoFeedCache;
  pageSize: number;
  canEdit: boolean;
  setLightbox: (p: Photo) => void;
  setUpload: (value: boolean) => void;
  refresh: () => void;
  setError: (message: string) => void;
  restoreAnchorId?: number | null;
  restoreAnchorY?: number;
}) {
  const feed = usePhotoFeed(albumId, scope, viewerKey, photos, cache, setError, updatedPhoto, pageSize,
    restoreAnchorId, restoreAnchorY);
  const transparency = useTransparency(true);
  const {wall, height: wallHeight, visible, setFocused, baseHeights, layoutWidth, firstTop, viewport} =
    useMasonryWindow(feed.items, false, feed.startIndex, feed.baseHeights, feed.baseWidth, restoreAnchorId);
  const sentinel = useRef<HTMLDivElement>(null);
  const previousSentinel = useRef<HTMLDivElement>(null);
  useEffect(() => {feed.checkpoint(baseHeights, layoutWidth);}, [feed.checkpoint, baseHeights, layoutWidth]);
  const [selectionMode, setSelectionMode] = useState(false);
  const [selectedMedia, setSelectedMedia] = useState<{id: number; title: string}[]>([]);
  const selectedIds = selectedMedia.map(item => item.id);
  const [editingTags, setEditingTags] = useState(false);
  const [selectionError, setSelectionError] = useState("");
  const [selectionStatus, setSelectionStatus] = useState("");
  useEffect(() => { setSelectionMode(false); setSelectedMedia([]); setEditingTags(false); setSelectionError(""); setSelectionStatus(""); }, [albumId, scope, viewerKey]);
  const toggleSelected = (photo: Photo) => {
    if (selectedIds.includes(photo.id)) { setSelectedMedia(previous => previous.filter(value => value.id !== photo.id)); setSelectionError(""); }
    else if (selectedIds.length < 100) { setSelectedMedia(previous => [...previous, {id: photo.id, title: photoTitle(photo)}]); setSelectionError(""); }
    else setSelectionError(t("一次最多维护 100 张图片。"));
  };
  useEffect(() => {
    const element = sentinel.current;
    if (!element || !feed.next || feed.loadingMore || feed.loadError) return;
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) void feed.loadMore();
    }, { rootMargin: "1600px" });
    observer.observe(element);
    return () => observer.disconnect();
  }, [feed.next, feed.loadingMore, feed.loadError, feed.loadMore]);
  useEffect(() => {
    const element = previousSentinel.current;
    if (!element || !feed.previousAvailable || feed.loadingPrevious || feed.previousError) return;
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) void feed.loadPrevious();
    }, {rootMargin: "2400px"});
    observer.observe(element);
    return () => observer.disconnect();
  }, [feed.previousAvailable, feed.loadingPrevious, feed.previousError, feed.loadPrevious]);
  useEffect(() => {
    if (restoreAnchorId || !feed.previousAvailable || feed.loadingPrevious || feed.loadingMore ||
        feed.loadingAnchor || feed.previousError || viewport.bottom >= firstTop - 2400) return;
    const timer = window.setTimeout(() => void feed.seekPrevious(viewport.top), 150);
    return () => window.clearTimeout(timer);
  }, [restoreAnchorId, feed.previousAvailable, feed.loadingPrevious, feed.loadingMore, feed.loadingAnchor,
    feed.previousError, feed.seekPrevious, viewport.top, viewport.bottom, firstTop]);
  return (
    <section className="photos-section" aria-label={t("当层图片")}>
      {selectionStatus && <p role="status">{selectionStatus}</p>}
      <div className="section-title">
        <h2><ImageIcon size={16} />{t("当层图片")}</h2>
        {feed.hasPending && (
          <span className="muted small">{t("缩略图正在背景处理…")}</span>
        )}
        {canEdit && !!feed.items.length && <button type="button" onClick={() => { setSelectionMode(value => !value); setSelectedMedia([]); setSelectionError(""); }}>
          {selectionMode ? t("取消批量选择") : t("批量维护标签")}</button>}
      </div>
      {selectionMode && <div className="photo-tag-selection" role="status">
        <span>{tf("已选择 {0} 张图片", selectedIds.length)}</span>
        <button type="button" disabled={!selectedMedia.length} onClick={() => setEditingTags(true)}>{t("维护所选标签")}</button>
        {selectionError && <span className="error" role="alert">{selectionError}</span>}
      </div>}
      {feed.previousError && <div className="photo-stream-status photo-stream-retry"><p role="alert">{t("加载上一批失败：")}{feed.previousError}</p>
        <button onClick={() => void (viewport.bottom < firstTop - 2400 ? feed.seekPrevious(viewport.top) : feed.loadPrevious())}>{t("重试加载")}</button></div>}
      {feed.items.length ? (
        <div className="photo-wall" ref={wall} style={{ height: wallHeight }}>
              {feed.previousAvailable && <div ref={previousSentinel} aria-hidden="true"
                style={{position: "absolute", top: Math.max(0, firstTop - 1), height: 1, width: 1}} />}
              {visible.map(({ photo: p, width: cardWidth, height, left, top }) => (
                <article
                  className="photo-card"
                  key={p.id}
                  data-photo-id={p.id}
                  onFocus={() => setFocused(p.id)}
                  style={{ width: cardWidth, height, left, top }}
                >
                  {p.status === "ready" ? (
                    <button
                      className="photo-open"
                      aria-label={selectionMode ? selectedIds.includes(p.id) ? tf("取消选择图片：{0}", photoTitle(p)) : tf("选择图片：{0}", photoTitle(p)) : tf("预览 {0}", photoTitle(p))}
                      onClick={() => selectionMode ? toggleSelected(p) : setLightbox(p)}
                      style={{ height }}
                    >
                      <img
                        style={transparency}
                        src={p.thumbnail!}
                        alt={photoTitle(p)}
                        loading="lazy"
                        width={p.width}
                        height={p.height}
                      />
                    </button>
                  ) : (
                    <div className="photo-pending" style={{ height }}>
                      <ImageIcon size={28} />
                      <span>
                        {p.status === "failed"
                          ? t("缩略图失败")
                          : p.status === "processing"
                            ? t("正在产生缩略图")
                            : t("等待背景处理")}
                      </span>
                      {p.status === "failed" && canEdit && (
                        <button
                          onClick={async () => {
                            try {
                              await api(`/media/${p.id}/retry`, "POST");
                              refresh();
                            } catch (e) {
                              setError((e as Error).message);
                            }
                          }}
                        >{t("重试")}</button>
                      )}
                    </div>
                  )}
                  {selectionMode && p.status === "ready" && <button type="button" className="photo-tag-select"
                    aria-pressed={selectedIds.includes(p.id)} aria-label={tf("选择图片：{0}", photoTitle(p))}
                    onClick={() => toggleSelected(p)}>{selectedIds.includes(p.id) ? "✓" : "+"}</button>}
                  <PhotoCaption photo={p} albumName={albumName} />
                </article>
              ))}
        </div>
      ) : (
        <div className="empty">
          <ImageIcon size={32} />
          <h3>{t("这本相册还没有图片")}</h3>
          <p>
            {canEdit
              ? t("上传图片，或从上方新增子相册。")
              : t("这本相册当前尚无可浏览的图片。")}
          </p>
          {canEdit && (
            <button className="primary" onClick={() => setUpload(true)}>
              <Upload size={15} />
              <span>{t("选择图片")}</span>
            </button>
          )}
        </div>
      )}
      <div ref={sentinel} className="photo-stream-status" aria-live="polite">
        {feed.loadError ? (
          <><p role="alert">{t("加载下一批失败：")}{feed.loadError}</p>
            <button onClick={() => void feed.loadMore()}>{t("重试加载")}</button></>
        ) : feed.loadingMore ? t("正在加载更多图片…") : feed.next ? (
          <button onClick={() => void feed.loadMore()}>{t("加载更多图片")}</button>
        ) : feed.items.length ? t("已到图片列表末尾") : null}
      </div>
      {editingTags && !!selectedMedia.length && <MediaTagBatchEditor media={selectedMedia} close={() => setEditingTags(false)}
        saved={() => { setSelectionMode(false); setSelectedMedia([]); setSelectionStatus(t("正式标签已更新。")); refresh(); }} />}
    </section>
  );
}
