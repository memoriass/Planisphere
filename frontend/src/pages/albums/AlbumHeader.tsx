import { t } from "../../locales/i18n";
import { FolderPlus, Globe, Lock, Settings2, Upload } from "lucide-react";
import type { Album, AlbumPage } from "../../services/api";
import { AlbumBreadcrumbs } from "./AlbumBreadcrumbs";

export function AlbumHeader({ albumId, scope, page, photoCount, canCreate, go, setEditor, setUpload }: {
  albumId: number | null;
  scope: string;
  page: AlbumPage | null;
  photoCount: number;
  canCreate: boolean;
  go: (id: number | null) => void;
  setEditor: (album: Album | "new") => void;
  setUpload: (open: boolean) => void;
}) {
  const current = page?.path.at(-1);
  const title = current?.name ?? (albumId ? t("加载相册…") : scope === "mine" ? t("我的相册") : t("公开相册"));
  const canEdit = scope === "mine" && page?.canEdit;
  return <header className={`album-header${albumId ? "" : " root-header"}`}>
    <div className="album-header-toolbar">
      <div className="album-title-block">
        <div className="album-title-line">
          <h1 className="album-title" title={title}>{title}</h1>
          {albumId && current && <span className={`meta-badge ${page?.effectivePublic ? "public" : "private"}`}>
            {page?.effectivePublic ? <Globe size={12} /> : <Lock size={12} />}
            {page?.effectivePublic ? t("公开相册") : t("私密相册")}
          </span>}
        </div>
        {albumId && page && <AlbumBreadcrumbs key={`${scope}:${albumId}`} path={page.path} scope={scope} go={go} />}
      </div>
      <div className="heading-actions">
        {canEdit && current && <button type="button" className="secondary" aria-label={t("编辑相册")} title={t("名称、权限与移动")}
          onClick={() => setEditor({ id: current.id, name: current.name, parentId: current.parent_id,
            visibility: current.visibility, version: current.version, childCount: page.items.length, photoCount })}>
          <Settings2 size={15} /><span className="btn-text">{t("编辑相册")}</span>
        </button>}
        {canCreate && <button type="button" className={albumId ? "secondary" : "primary"}
          aria-label={albumId ? t("新增子相册") : t("建立相册")} title={albumId ? t("新增子相册") : t("建立相册")} onClick={() => setEditor("new")}>
          <FolderPlus size={15} /><span className="btn-text">{albumId ? t("新增子相册") : t("建立相册")}</span>
        </button>}
        {canEdit && <button type="button" className="primary" aria-label={t("上传图片")} title={t("上传图片")} onClick={() => setUpload(true)}>
          <Upload size={15} /><span className="btn-text">{t("上传图片")}</span>
        </button>}
      </div>
    </div>
  </header>;
}
