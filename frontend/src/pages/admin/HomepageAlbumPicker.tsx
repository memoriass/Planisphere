import { t, tf } from "../../locales/i18n";
import { useEffect, useState } from "react";
import { api, albumsUrl, type AlbumPage } from "../../services/api";

export function HomepageAlbumPicker({ value, onChange, disabled }: {
  value: number | null; onChange: (id: number | null) => void; disabled: boolean;
}) {
  const [parent, setParent] = useState<number | null>(null);
  const [cursors, setCursors] = useState<(number | null)[]>([null]);
  const [page, setPage] = useState<AlbumPage | null>(null);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    setPage(null); setError("");
    api<AlbumPage>(albumsUrl(parent, "public", cursors.at(-1) ?? null), "GET", undefined, controller.signal)
      .then(result => setPage(result))
      .catch(reason => { if (!controller.signal.aborted) setError(reason.message); });
    return () => controller.abort();
  }, [parent, cursors, revision]);
  function enter(id: number | null) { setParent(id); setCursors([null]); }
  return <div className="homepage-source">
    <p className="hint">{t("选定来源：")}{value === null ? t("所有公开相册") : tf("公开相册 #{0}", value)}{t("。保存后才会改变首页图片。")}</p>
    <button type="button" disabled={disabled} onClick={() => onChange(null)} aria-pressed={value === null}>{t("使用所有公开相册")}</button>
    <nav className="homepage-source-path" aria-label={t("浏览公开来源相册")}>
      <button type="button" disabled={disabled} onClick={() => enter(null)}>{t("公开相册")}</button>
      {page?.path.map(part => <button type="button" key={part.id} disabled={disabled} onClick={() => enter(part.id)}>{part.name}</button>)}
    </nav>
    {error ? <p role="alert" className="error">{error} <button type="button" onClick={() => setRevision(v => v + 1)}>{t("重试")}</button></p>
      : !page ? <p role="status">{t("正在读取公开相册…")}</p> : <>
        {parent && <button type="button" disabled={disabled} onClick={() => onChange(parent)} aria-pressed={value === parent}>{t("使用「")}{page.path.at(-1)?.name}」</button>}
        {page.items.length ? <div className="homepage-source-list">{page.items.map(album => <div key={album.id}>
          <button type="button" disabled={disabled} aria-pressed={value === album.id} onClick={() => onChange(album.id)}>
            {album.name} <span>#{album.id}</span></button>
          {album.childCount > 0 && <button type="button" disabled={disabled} onClick={() => enter(album.id)}
            aria-label={tf("查看「{0}」的子相册", album.name)}>{t("查看子相册")}</button>}
        </div>)}</div> : <p className="hint">{t("这里没有公开子相册。")}</p>}
        {cursors.length > 1 && <button type="button" disabled={disabled} onClick={() => setCursors(current => current.slice(0, -1))}>{t("上一页")}</button>}
        {page.next && <button type="button" disabled={disabled} onClick={() => setCursors(current => [...current, page.next])}>{t("下一页")}</button>}
      </>}
  </div>;
}
