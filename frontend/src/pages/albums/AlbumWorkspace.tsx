import { Folder, Layers } from "lucide-react";
import { t } from "../../locales/i18n";
import { defaultBranding, formatSiteNumber } from "../../app/branding";
import type { Album, AlbumPage, Photo, PhotoPage, SiteInfo, User } from "../../services/api";
import type { PhotoFeedCache } from "../../hooks/usePhotoFeed";
import { Pager } from "../../components/Pager";
import { AlbumHeader } from "./AlbumHeader";
import { AlbumGrid } from "./AlbumGrid";
import { PhotoWall } from "./PhotoWall";

type Props = {
  albumId: number | null;
  scope: "mine" | "public";
  page: AlbumPage | null;
  photos: PhotoPage;
  user: User | null;
  siteInfo: SiteInfo | null;
  albumStack: number[];
  canCreate: boolean;
  loading: boolean;
  error: string;
  updatedPhoto: Photo | null;
  photoCache: PhotoFeedCache;
  listPageSize: number;
  go: (id: number | null) => void;
  openEditor: (value: Album | "new") => void;
  upload: () => void;
  refresh: () => void;
  setCursor: (key: string, values: number[]) => void;
  openPhoto: (photo: Photo) => void;
  setError: (error: string) => void;
  restoreAnchorId?: number | null;
  restoreAnchorY?: number;
};

export function AlbumWorkspace({ albumId, scope, page, photos, user, siteInfo, albumStack,
  canCreate, loading, error, updatedPhoto, photoCache, listPageSize, go, openEditor,
  upload, refresh, setCursor, openPhoto, setError, restoreAnchorId, restoreAnchorY }: Props) {
  return <>
    <AlbumHeader albumId={albumId} scope={scope} page={page} photoCount={photos.items.length}
      canCreate={canCreate} go={go} setEditor={openEditor} setUpload={upload} />
    {error && <div className="error banner" role="alert"><span>{error}</span>
      <button type="button" onClick={refresh}>{t("重新加载")}</button></div>}
    {loading ? <div className="empty"><Layers size={32} /><h2>{t("正在加载相册内容…")}</h2></div>
      : page && <>
        {(page.items.length > 0 || albumStack.length > 1 || !albumId) && <section
          className={"albums-section" + (!photos.items.length ? " albums-only" : "")}
          aria-label={albumId ? t("子相册") : t("相册")}>
          {albumId && <div className="section-title"><h2><Folder size={17} />{t("子相册")}
            <span>{formatSiteNumber(page.items.length, siteInfo?.branding || defaultBranding)}</span></h2></div>}
          {page.items.length ? <AlbumGrid albums={page.items} go={go}
            canManage={scope === "mine" && (!!page.canEdit || (!albumId && !!user))} edit={openEditor} />
            : <div className="empty compact"><Folder size={28} />
              <h3>{albumId ? t("此相册尚无子相册") : t("尚无相册")}</h3>
              <p>{canCreate ? t("建立子相册，分层整理素材。") : t("这里尚无可浏览的公开相册。")}</p>
            </div>}
          {(page.next || albumStack.length > 1) && <Pager stack={albumStack} next={page.next}
            label={t("相册")} change={values => setCursor("ac", values)} />}
        </section>}
        {albumId && page.path.at(-1)?.id === albumId &&
          (photos.items.length > 0 || !page.items.length) && <PhotoWall
            key={`${scope}:${user?.id ?? "guest"}:${albumId}:${listPageSize}`}
            scope={scope} photos={photos} updatedPhoto={updatedPhoto} albumId={albumId}
            albumName={page.path.at(-1)?.name || ""} viewerKey={`${scope}:${user?.id ?? "guest"}`}
            cache={photoCache} pageSize={listPageSize} canEdit={scope === "mine" && page.canEdit}
            setLightbox={openPhoto} setUpload={upload} refresh={refresh} setError={setError}
            restoreAnchorId={restoreAnchorId} restoreAnchorY={restoreAnchorY} />}
      </>}
  </>;
}
