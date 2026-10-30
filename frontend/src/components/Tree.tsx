import { t } from "../locales/i18n";
import { useEffect, useState } from "react";
import { ChevronDown, ChevronRight, Folder } from "lucide-react";
import { api, albumsUrl, type AlbumPage, type Album } from "../services/api";
function Branch({
  album,
  current,
  go,
  scope,
  ancestors,
}: {
  album: Album;
  current: number | null;
  go: (id: number | null) => void;
  scope: string;
  ancestors: number[];
}) {
  const [open, setOpen] = useState(ancestors.includes(album.id));
  useEffect(() => {
    if (ancestors.includes(album.id)) setOpen(true);
  }, [ancestors, album.id]);
  return (
    <div className="branch">
      <div className={"tree-row" + (current === album.id ? " selected" : "")}>
        <button
          className="icon"
          aria-label={`${open ? t("收起") : t("展开")} ${album.name}`}
          aria-expanded={open}
          onClick={() => setOpen(!open)}
        >
          {open ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
        </button>
        <button
          className="tree-label"
          onClick={() => go(album.id)}
          title={album.name}
        >
          <Folder size={15} />
          <span>{album.name}</span>
        </button>
      </div>
      {open && (
        <div className="tree-children">
          <Tree parent={album.id} {...{ current, go, scope, ancestors }} />
        </div>
      )}
    </div>
  );
}
export function Tree({
  parent = null,
  current,
  go,
  scope,
  ancestors = [],
}: {
  parent?: number | null;
  current: number | null;
  go: (id: number | null) => void;
  scope: string;
  ancestors?: number[];
}) {
  const [page, setPage] = useState<AlbumPage | null>(null);
  const [after, setAfter] = useState<number | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    setPage(null);
    api<AlbumPage>(albumsUrl(parent, scope, after, 20))
      .then((p) => {
        if (active) {
          setPage(p);
          setError("");
        }
      })
      .catch((e) => {
        if (active) setError(e.message);
      });
    return () => {
      active = false;
    };
  }, [parent, scope, after]);
  return (
    <>
      {error ? (
        <p className="error small">{error}</p>
      ) : !page ? (
        <p className="hint small">{t("加载中…")}</p>
      ) : (
        <>
          {page.items.map((a) => (
            <Branch
              key={a.id}
              album={a}
              {...{ current, go, scope, ancestors }}
            />
          ))}
          {!page.items.length && <p className="hint small">{t("没有子相册")}</p>}
          {page.next && (
            <button className="tree-more" onClick={() => setAfter(page.next)}>{t("下一页相册 →")}</button>
          )}
          {after && (
            <button className="tree-more" onClick={() => setAfter(null)}>{t("返回第一页")}</button>
          )}
        </>
      )}
    </>
  );
}
