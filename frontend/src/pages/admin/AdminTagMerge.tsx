import { useEffect, useState } from "react";
import { api } from "../../services/api";
import { formatInterfaceDate, t, tf } from "../../locales/i18n";
import { AdminTagPicker } from "./AdminTagPicker";
import type { AdminTag, TagMergePreview, TagRelationEdge } from "../../services/tag-governance-api";

function RelationRows({label, rows}: {label: string; rows: TagRelationEdge[]}) {
  return <div className="admin-tag-merge-relations">
    <h4>{label} · {rows.length}</h4>
    {!rows.length ? <p>{t("无受影响关系")}</p> : <ul>{rows.map((edge, index) => <li key={`${edge.fromId}-${edge.toId}-${index}`}>
      <span>{edge.fromName} (ID {edge.fromId}) → {edge.toName} (ID {edge.toId})</span>
      <span> → {edge.action === "removeSelfEdge" ? t("移除自环") :
        `${edge.resultFromName || edge.resultFromId} (ID ${edge.resultFromId}) → ${edge.resultToName || edge.resultToId} (ID ${edge.resultToId}) · ${edge.action === "deduplicate" ? t("去重") : t("重写")}`}</span>
    </li>)}</ul>}
  </div>;
}

export function AdminTagMerge({merged, blocked}: {merged: () => void; blocked: boolean}) {
  const [source, setSource] = useState<AdminTag | null>(null);
  const [target, setTarget] = useState<AdminTag | null>(null);
  const [preview, setPreview] = useState<TagMergePreview | null>(null);
  const [error, setError] = useState("");
  const [styleNames, setStyleNames] = useState<Record<number, string>>({});
  const [styleError, setStyleError] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let active = true;
    api<{items: {id: number; name: string}[]}>("/admin/styles")
      .then(result => { if (active) setStyleNames(Object.fromEntries(result.items.map(item => [item.id, item.name]))); })
      .catch(reason => { if (active) setStyleError((reason as Error).message); });
    return () => { active = false; };
  }, []);
  const pick = async (item: AdminTag, side: "source" | "target") => {
    setBusy(true); setError(""); setPreview(null);
    try {
      const fresh = await api<AdminTag>(`/admin/tags/${item.id}`);
      if (side === "source") setSource(fresh); else setTarget(fresh);
    } catch (reason) { setError((reason as Error).message); }
    finally { setBusy(false); }
  };
  const inspect = async () => {
    if (!source || !target) return;
    setBusy(true); setError(""); setPreview(null);
    try {
      const result = await api<TagMergePreview>("/admin/tags/merge-preview", "POST", {
        sourceId: source.id, targetId: target.id, sourceVersion: source.version, targetVersion: target.version,
      });
      setPreview(result);
    } catch (reason) { setError((reason as Error).message); }
    finally { setBusy(false); }
  };
  const confirm = async () => {
    if (!preview || blocked) return;
    setBusy(true); setError("");
    try {
      await api("/admin/tags/merge", "POST", {previewId: preview.previewId, confirm: true});
      setPreview(null); setSource(null); setTarget(null); merged();
    } catch (reason) { setError((reason as Error).message); setPreview(null); }
    finally { setBusy(false); }
  };
  return <section className="admin-tag-section" aria-labelledby="admin-tag-merge-heading">
    <h2 id="admin-tag-merge-heading">{t("合并正式标签")}</h2>
    <p>{t("来源标签将并入目标，图片、风格和建议／蕴含关系会一起改写；预览十分钟有效。")}</p>
    {error && <p className="error" role="alert">{error} {t("如版本或引用已改变，请重新选择标签并生成预览。")}</p>}
    {styleError && <p className="error" role="alert">{t("风格名称读取失败：")}{styleError}</p>}
    {blocked && <p className="error" role="status">{t("标签编辑仍有未保存草稿；请先保存或取消，再确认合并。")}</p>}
    <div className="admin-tag-merge-pickers">
      <div><AdminTagPicker label={t("来源标签")} onPick={item => void pick(item, "source")} exclude={target ? [target.id] : []} />
        {source && <p>{source.names[0]} (ID {source.id}, v{source.version}) · {tf("{0} 张图片", source.postCount)}</p>}</div>
      <div><AdminTagPicker label={t("目标标签")} onPick={item => void pick(item, "target")} exclude={source ? [source.id] : []} />
        {target && <p>{target.names[0]} (ID {target.id}, v{target.version}) · {tf("{0} 张图片", target.postCount)}</p>}</div>
    </div>
    <button type="button" disabled={busy || !source || !target || source.id === target.id} onClick={() => void inspect()}>{t("预览合并影响")}</button>
    {preview && <div className="admin-tag-preview" role="status">
      <h3>{t("确认合并影响")}</h3>
      <p>{t("来源：")}{preview.source.names.join("、")} (ID {preview.source.id}, v{preview.source.version})</p>
      <p>{t("目标：")}{preview.target.names.join("、")} (ID {preview.target.id}, v{preview.target.version})</p>
      <p>{tf("来源关联 {0} 张图片，其中 {1} 张已同时关联目标。", preview.sourcePostCount, preview.duplicatePostCount)}</p>
      <p>{t("受影响风格：")}{preview.styleIds.map(id => `${styleNames[id] || t("未知风格")} (ID ${id})`).join("、") || t("无")} · {tf("{0} 个重复风格关联", preview.duplicateStyleCount)}</p>
      <p>{tf("将重定向 {0} 个旧标签 ID", preview.redirectedIdCount)} · {preview.publishedResult ? t("合并后已发布") : t("合并后未发布")}</p>
      <RelationRows label={t("建议关系边")} rows={preview.relationEdges.suggestions} />
      <RelationRows label={t("蕴含关系边")} rows={preview.relationEdges.implications} />
      <p>{t("预览有效至：")}{formatInterfaceDate(preview.expiresAt)}</p>
      <button type="button" className="primary" disabled={busy || blocked} onClick={() => void confirm()}>{t("确认合并")}</button>
    </div>}
  </section>;
}
