import { t } from "../../locales/i18n";
import { useEffect, useState } from "react";
import { ChevronLeft, ChevronRight, Folder } from "lucide-react";
import { api, albumsUrl, type AlbumPage } from "../../services/api";
import { Modal } from "../../components/Modal";

export function UploadAlbumPicker({ close, choose, create, allowCreate = true, title = t("选择上传相册"), description, emptyHint }: {
  close: () => void; choose: (id: number) => void; create?: (parent: number | null) => void;
  allowCreate?: boolean; title?: string; description?: string; emptyHint?: string;
}) {
  const [parent, setParent] = useState<number | null>(null);
  const [cursors, setCursors] = useState<(number | null)[]>([null]);
  const [page, setPage] = useState<AlbumPage | null>(null);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    let active = true;
    setPage(null); setError("");
    api<AlbumPage>(albumsUrl(parent, "mine", cursors.at(-1) ?? null)).then(value => {
      if (active) setPage(value);
    }).catch(e => { if (active) setError(e.message); });
    return () => { active = false; };
  }, [parent, cursors, revision]);
  function enter(id: number | null) { setParent(id); setCursors([null]); }
  return <Modal title={title} description={description || (allowCreate ? t("先选择图片要存放的相册，也可以建立新的相册。") : t("逐层开启相册，选择个人默认上传位置。"))} close={close}>
    {error ? <p className="error" role="alert">{error} <button onClick={() => setRevision(v => v + 1)}>{t("重试")}</button></p>
      : !page ? <p role="status">{t("正在加载相册…")}</p> : <>
        <div className="upload-picker-heading">
          {parent && <button className="icon" aria-label={t("返回上一层")} onClick={() => enter(page.path.at(-2)?.id ?? null)}><ChevronLeft size={18} /></button>}
          <strong>{page.path.at(-1)?.name || t("我的相册")}</strong>
        </div>
        <div className="upload-album-list">
          {page.items.map(album => <button key={album.id} onClick={() => enter(album.id)}><Folder size={18} /><span>{album.name}</span><ChevronRight size={16} /></button>)}
          {!page.items.length && <p className="hint">{emptyHint || (parent ? t("这一层没有子相册，可直接上传到当前相册。") : t("尚无相册，先建立一本开始收藏。"))}</p>}
        </div>
        <div className="appearance-controls">
          {cursors.length > 1 && <button onClick={() => setCursors(v => v.slice(0, -1))}>{t("上一批相册")}</button>}
          {page.next && <button onClick={() => setCursors(v => [...v, page.next])}>{t("下一批相册")}</button>}
        </div>
        <div className="actions">{allowCreate && create && <button onClick={() => create(parent)}>{t("建立相册")}</button>}
          <button className="primary" disabled={!parent || !page.canEdit} onClick={() => parent && choose(parent)}>{t("选择此相册")}</button></div>
      </>}
  </Modal>;
}
