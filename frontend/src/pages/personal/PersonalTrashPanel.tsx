import { useEffect, useRef, useState } from "react";
import { api, formatBytes, type Photo } from "../../services/api";
import { formatInterfaceDate, t, tf } from "../../locales/i18n";

type TrashItem = { id: number; name: string; album: {id: number; name: string};
  version: number; sizeBytes: number; createdAt: string };
type TrashDetail = TrashItem & {albumPath: {id: number; name: string}[]};
type TrashPage = {items: TrashItem[]; next: number | null};

export function PersonalTrashPanel({ restored }: { restored: () => void }) {
  const confirmButton = useRef<HTMLButtonElement>(null);
  const restoredLink = useRef<HTMLAnchorElement>(null);
  const [items, setItems] = useState<TrashItem[]>([]);
  const [next, setNext] = useState<number | null>(null);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [detail, setDetail] = useState<TrashDetail | null>(null);
  const [confirm, setConfirm] = useState(false);
  const [loading, setLoading] = useState(true);
  const [detailLoading, setDetailLoading] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState<{id: number; albumId: number; name: string} | null>(null);
  const [revision, setRevision] = useState(0);
  const [detailRevision, setDetailRevision] = useState(0);

  useEffect(() => { if (confirm) confirmButton.current?.focus(); }, [confirm]);
  useEffect(() => { if (success) restoredLink.current?.focus(); }, [success]);

  useEffect(() => {
    let active = true;
    setLoading(true); setItems([]); setNext(null);
    api<TrashPage>("/me/trash?limit=30")
      .then(result => { if (active) {setItems(result.items); setNext(result.next); setError("");} })
      .catch(reason => { if (active) setError((reason as Error).message); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [revision]);

  useEffect(() => {
    if (selectedId === null) { setDetail(null); setDetailLoading(false); return; }
    let active = true;
    setDetail(null); setDetailLoading(true); setConfirm(false); setError("");
    api<TrashDetail>(`/me/trash/${selectedId}`)
      .then(result => { if (active) setDetail(result); })
      .catch(reason => { if (active) setError((reason as Error).message); })
      .finally(() => { if (active) setDetailLoading(false); });
    return () => { active = false; };
  }, [selectedId, detailRevision]);

  return <section className="account-section personal-trash" aria-labelledby="personal-trash-heading">
    <h2 className="account-section-title" id="personal-trash-heading">{t("我的回收图片")}</h2>
    <p className="hint">{t("只列本人回收的图片。原图及容量仍保留；恢复后原相册和集合引用会重新可见。")}</p>
    {error && <p className="error" role="alert">{error}
      <button type="button" onClick={() => selectedId === null ? setRevision(value => value + 1) : setDetailRevision(value => value + 1)}>{t("重试读取")}</button>
    </p>}
    {success && <p role="status">{tf("图片「{0}」已恢复。", success.name)} <a ref={restoredLink} href={`/?scope=mine&album=${success.albumId}&photo=${success.id}`}>{t("查看已恢复图片")}</a></p>}
    {loading && <p role="status">{t("正在读取回收图片…")}</p>}
    {!loading && !error && !items.length && <p role="status">{t("暂无回收图片。")}</p>}
    {!!items.length && <ul className="personal-trash-list">{items.map(item => <li key={item.id}>
      <button type="button" aria-pressed={selectedId === item.id} disabled={busy}
        onClick={() => {setSelectedId(item.id); setSuccess(null);}}>
        <strong>{item.name}</strong><span>{tf("图片 ID {0} · {1}", item.id, item.album.name)}</span>
      </button>
    </li>)}</ul>}
    {next !== null && <button type="button" disabled={busy || loading} onClick={async () => {
      setBusy(true); setError("");
      try { const page = await api<TrashPage>(`/me/trash?limit=30&after=${next}`);
        setItems(current => [...current, ...page.items]); setNext(page.next); }
      catch (reason) { setError((reason as Error).message); }
      finally { setBusy(false); }
    }}>{t("加载更多回收图片")}</button>}
    {detailLoading && <p role="status">{t("正在读取回收详情…")}</p>}
    {detail && <div className="personal-trash-detail">
      <h3>{detail.name}</h3>
      <p>{tf("图片 ID {0} · 原图容量 {1}", detail.id, formatBytes(detail.sizeBytes))}</p>
      <p>{t("原相册路径：")}{detail.albumPath.map(part => part.name).join(" / ")}</p>
      <p>{tf("上传时间：{0}", formatInterfaceDate(detail.createdAt))}</p>
      {!confirm ? <div className="actions"><button type="button" onClick={() => setConfirm(true)}>{t("预览恢复")}</button>
        <button type="button" onClick={() => setSelectedId(null)}>{t("关闭详情")}</button></div>
        : <div className="personal-trash-confirm">
          <p>{tf("确认把「{0}」恢复到「{1}」？原有标签与集合引用会恢复可见。", detail.name, detail.album.name)}</p>
          <button ref={confirmButton} type="button" className="primary" disabled={busy} onClick={async () => {
            setBusy(true); setError("");
            try {
              const photo = await api<Photo>(`/media/${detail.id}/restore`, "POST", {version: detail.version, confirm: true});
              setSuccess({id: photo.id, albumId: photo.albumId, name: detail.name});
              setSelectedId(null); setConfirm(false); setItems(current => current.filter(item => item.id !== detail.id));
              setNext(null); setRevision(value => value + 1); restored();
            } catch (reason) { setError((reason as Error).message); setConfirm(false); }
            finally { setBusy(false); }
          }}>{t("确认恢复")}</button>
          <button type="button" onClick={() => setConfirm(false)}>{t("取消")}</button>
        </div>}
    </div>}
  </section>;
}
