import { useEffect, useState } from "react";
import { api, photoTitle, type Photo } from "../../services/api";
import { t, tf } from "../../locales/i18n";

type Candidate = { media: Photo; score: number; algorithmVersion: number };
type Page = { items: Candidate[]; next: number | null; analysisAvailable: boolean };

export function MediaDuplicatePanel({ mediaId }: { mediaId: number }) {
  const [kind, setKind] = useState<"exact" | "similar">("exact");
  const [items, setItems] = useState<Candidate[]>([]);
  const [next, setNext] = useState<number | null>(null);
  const [available, setAvailable] = useState(true);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    let active = true;
    setItems([]); setNext(null); setBusy(true); setError("");
    api<Page>(`/media/${mediaId}/duplicates?kind=${kind}&limit=20`)
      .then(result => { if (active) {setItems(result.items); setNext(result.next); setAvailable(result.analysisAvailable);} })
      .catch(reason => { if (active) setError((reason as Error).message); })
      .finally(() => { if (active) setBusy(false); });
    return () => { active = false; };
  }, [mediaId, kind, revision]);
  return <section className="media-duplicates" aria-labelledby="media-duplicates-heading">
    <h2 id="media-duplicates-heading">{t("重复候选")}</h2>
    <p className="hint">{t("只显示本人或当前公开可见的图片；相似结果仅供人工判断，不会自动合并或删除。")}</p>
    <div role="group" aria-label={t("重复候选类型")}>
      <button type="button" aria-pressed={kind === "exact"} onClick={() => setKind("exact")}>{t("原图完全相同")}</button>
      <button type="button" aria-pressed={kind === "similar"} onClick={() => setKind("similar")}>{t("视觉相似")}</button>
    </div>
    {busy && <p role="status">{t("正在读取候选…")}</p>}
    {error && <p className="error" role="alert">{error}<button type="button" onClick={() => setRevision(value => value + 1)}>{t("重试")}</button></p>}
    {!busy && !error && !available && <p role="status">{kind === "exact" ? t("暂时无法检查这张图片是否完全相同。") : t("暂时无法检查这张图片的视觉相似性。")}</p>}
    {!busy && !error && available && !items.length && <p role="status">{t("当前没有可见候选。")}</p>}
    {!!items.length && <ul>{items.map(item => <li key={item.media.id}>
      <a href={`/?scope=${item.media.canEdit ? "mine" : "public"}&photo=${item.media.id}`}>
        {item.media.thumbnail && <img src={item.media.thumbnail} alt="" loading="lazy" />}
        <span>{photoTitle(item.media)} · ID {item.media.id}</span></a>
      <small>{kind === "exact" ? t("原图完全相同") : tf("相似分数 {0}% · 算法版本 {1}", Math.round(item.score * 100), item.algorithmVersion)}</small>
    </li>)}</ul>}
    {next && <button type="button" disabled={busy} onClick={async () => {
      setBusy(true); setError("");
      try { const result = await api<Page>(`/media/${mediaId}/duplicates?kind=${kind}&limit=20&after=${next}`);
        setItems(current => [...current, ...result.items]); setNext(result.next); setAvailable(result.analysisAvailable); }
      catch (reason) { setError((reason as Error).message); } finally { setBusy(false); }
    }}>{t("加载更多候选")}</button>}
  </section>;
}
