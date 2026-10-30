import { t, tf } from "../../locales/i18n";
import {
  Folder,
  Lock,
  Settings2,
} from "lucide-react";
import type { Album } from "../../services/api";
import { formatSiteDate, formatSiteNumber, useBranding } from "../../app/branding";

export function AlbumGrid({
  albums,
  go,
  canManage,
  edit,
}: {
  albums: Album[];
  go: (id: number) => void;
  canManage: boolean;
  edit: (album: Album) => void;
}) {
  const branding = useBranding();
  return (
    <div className="album-grid">
      {albums.map((album) => {
        const monthText = formatSiteDate(album.createdAt, branding, { year: "numeric", month: "short" });
        const fullDate = formatSiteDate(album.createdAt, branding, { year: "numeric", month: "numeric", day: "numeric" });
        return (
          <article
            className={"album-tile" + (album.childCount ? " nested" : "")}
            key={album.id}
          >
            <button
              type="button"
              className="album-card"
              onClick={() => go(album.id)}
              aria-label={tf("进入相册：{0}", album.name)}
            >
              {album.cover ? (
                <img
                  className="album-cover-img"
                  src={album.cover}
                  alt=""
                  loading="lazy"
                />
              ) : (
                <div className="album-placeholder">
                  <Folder size={32} strokeWidth={1.3} />
                  <span>{album.childCount ? t("相册") : t("空白相册")}</span>
                </div>
              )}

              <div className="album-top-badges">
                {album.visibility === "private" && (
                  <span
                    className="album-private"
                    aria-label={t("私密相册")}
                    title={t("私密相册")}
                  >
                    <Lock size={11} />
                  </span>
                )}
              </div>

              <div className="album-embedded-scrim">
                <strong className="album-embedded-title" title={album.name}>
                  {album.name}
                </strong>
                <div className="album-embedded-meta">
                  {monthText && (
                    <time
                      className="album-date"
                      dateTime={album.createdAt}
                      title={tf("建立日期：{0}", fullDate)}
                      aria-label={tf("建立日期：{0}", fullDate)}
                    >
                      {monthText}
                    </time>
                  )}
                  {album.photoCount > 0 ? (
                    <span className="album-stats">
                      {formatSiteNumber(album.photoCount, branding)} {t("张图片")}</span>
                  ) : !album.childCount ? (
                    <span className="album-stats">{t("空相册")}</span>
                  ) : null}
                </div>
              </div>
            </button>

            {canManage && (
              <div className="album-quick-actions">
                <button
                  type="button"
                  className="icon album-action-btn"
                  aria-label={tf("编辑或移动「{0}」", album.name)}
                  title={t("编辑或移动")}
                  onClick={(e) => {
                    e.stopPropagation();
                    edit(album);
                  }}
                >
                  <Settings2 size={14} />
                </button>
              </div>
            )}
          </article>
        );
      })}
    </div>
  );
}
