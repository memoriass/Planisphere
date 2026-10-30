import { useState } from "react";
import { api, formatBytes } from "../../services/api";
import { t, tf } from "../../locales/i18n";

type Preview = {previewId: string; expiresAt: string; mediaId: number; version: number; bytesRetained: number;
  tagIds: number[]; collectionIds: number[]};

export function MediaTrashPanel({ id, title, trashed }: { id: number; title: string; trashed: (version: number) => void }) {
  const [preview, setPreview] = useState<Preview | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  return <section className="media-trash" aria-labelledby="media-trash-heading">
    <h2 id="media-trash-heading">{t("回收这张图片")}</h2>
    <p className="hint">{t("回收后图片不会出现在浏览、搜寻或候选中；原图与容量保留，可立即恢复。")}</p>
    {error && <p className="error" role="alert">{error}</p>}
    {!preview && <button type="button" disabled={busy} onClick={async () => {
      setBusy(true); setError("");
      try { setPreview(await api<Preview>(`/media/${id}/trash-preview`, "POST")); }
      catch (reason) { setError((reason as Error).message); } finally { setBusy(false); }
    }}>{t("预览回收影响")}</button>}
    {preview && <div className="media-trash-preview">
      <p>{tf("「{0}」将暂时从浏览和搜寻移除。", title)}</p>
      <p>{tf("保留原图容量 {0}；保留 {1} 个标签及 {2} 个集合引用以供恢复。", formatBytes(preview.bytesRetained), preview.tagIds.length, preview.collectionIds.length)}</p>
      {!!preview.tagIds.length && <p>{t("标签 ID：")}{preview.tagIds.join("、")}</p>}
      {!!preview.collectionIds.length && <p>{t("集合 ID：")}{preview.collectionIds.join("、")}</p>}
      <p className="hint">{tf("预览有效至：{0}", new Date(preview.expiresAt).toLocaleString())}</p>
      <button type="button" className="primary" disabled={busy} onClick={async () => {
        setBusy(true); setError("");
        try { const result = await api<{version: number}>(`/media/${id}/trash`, "POST", {previewId: preview.previewId, confirm: true});
          trashed(result.version); setPreview(null);
        } catch (reason) { setError((reason as Error).message); setPreview(null); }
        finally { setBusy(false); }
      }}>{t("确认移入回收状态")}</button>
      <button type="button" onClick={() => setPreview(null)}>{t("取消")}</button>
    </div>}
  </section>;
}
