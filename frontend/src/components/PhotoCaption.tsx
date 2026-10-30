import { t, tf } from "../locales/i18n";
import { photoTitle, type Photo } from "../services/api";
import { formatSiteDate, useBranding } from "../app/branding";

/** Shared, compact image overlay; technical metadata belongs in the viewer. */
export function PhotoCaption({ photo, albumName, onAlbumSearch }: {
  photo: Photo; albumName?: string; onAlbumSearch?: () => void;
}) {
  const branding = useBranding();
  const time = formatSiteDate(photo.createdAt, branding, { year: "numeric", month: "2-digit", day: "2-digit" });
  const name = albumName || photo.albumName;
  return <div className="photo-caption">
    <strong title={photoTitle(photo)}>{photoTitle(photo)}</strong>
    {photo.creatorName && <span className="photo-creator" title={photo.creatorName}>{photo.creatorName}</span>}
    <div className="photo-caption-meta">
    {photo.animated === true && <span className="animated-badge">{t("动图")}</span>}
    {time && <time dateTime={photo.createdAt} title={formatSiteDate(photo.createdAt, branding, { dateStyle: "medium", timeStyle: "short" })}>{time}</time>}
    {name && (onAlbumSearch ? <button type="button" className="photo-album" title={tf("搜寻「{0}」及子相册", name)}
      onClick={onAlbumSearch}>{name}</button> : <span className="photo-album" title={name}>{name}</span>)}
    </div>
  </div>;
}
