import { useEffect, useState } from "react";
import { api } from "../../services/api";
import { t, tf } from "../../locales/i18n";
import type { AdminTagCategory } from "../../services/tag-governance-api";

type Draft = {name: string; color: string; order: number; default: boolean};
const draftOf = (item: AdminTagCategory): Draft => ({name: item.name, color: item.color, order: item.order, default: item.default});

export function AdminTagCategories({dirtyChanged, changed}: {
  dirtyChanged: (dirty: boolean) => void; changed: () => void;
}) {
  const [items, setItems] = useState<AdminTagCategory[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [preview, setPreview] = useState<"save" | "delete" | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const current = items.find(item => item.id === selectedId);
  const mayReplaceDraft = () => !draft || JSON.stringify(draft) === JSON.stringify(current && draftOf(current)) ||
    window.confirm(t("切换编辑对象会舍弃当前未保存草稿，是否继续？"));
  useEffect(() => {
    let active = true;
    api<{items: AdminTagCategory[]}>("/admin/tag-categories")
      .then(result => { if (active) setItems(result.items); })
      .catch(reason => { if (active) setError((reason as Error).message); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, []);
  useEffect(() => { dirtyChanged(!!draft && JSON.stringify(draft) !== JSON.stringify(current && draftOf(current))); }, [draft, current]);
  useEffect(() => () => dirtyChanged(false), []);
  const reload = async () => {
    const result = await api<{items: AdminTagCategory[]}>("/admin/tag-categories");
    setItems(result.items); changed();
  };
  const edit = (next: Draft) => { setDraft(next); setPreview(null); };
  const save = async () => {
    if (!draft || preview !== "save") return;
    if (selectedId !== null && !current) { setError(t("原分类已不存在，请取消当前编辑。")); setPreview(null); return; }
    setBusy(true); setError("");
    try {
      const values = {...draft, name: draft.name.trim(), confirm: true, ...(current ? {version: current.version} : {})};
      await api(current ? `/admin/tag-categories/${current.id}` : "/admin/tag-categories", current ? "PATCH" : "POST", values);
      setDraft(null); setSelectedId(null); setPreview(null); setNotice(t("分类已保存。"));
      await reload().catch(reason => setError(`${t("保存成功但重读失败：")}${(reason as Error).message}`));
    } catch (reason) { setError((reason as Error).message); setPreview(null); }
    finally { setBusy(false); }
  };
  const remove = async () => {
    if (!current || preview !== "delete") return;
    setBusy(true); setError("");
    try {
      await api(`/admin/tag-categories/${current.id}`, "DELETE", {version: current.version, confirm: true});
      setDraft(null); setSelectedId(null); setPreview(null); setNotice(t("分类已删除。"));
      await reload().catch(reason => setError(`${t("保存成功但重读失败：")}${(reason as Error).message}`));
    } catch (reason) { setError((reason as Error).message); setPreview(null); }
    finally { setBusy(false); }
  };
  return <section className="admin-tag-section" aria-labelledby="admin-tag-categories-heading">
    <h2 id="admin-tag-categories-heading">{t("标签分类")}</h2>
    <p>{t("分类名称和颜色用于正式标签。默认分类与仍被标签使用的分类不能删除。")}</p>
    {error && <p className="error" role="alert">{error} {t("草稿已保留；如版本冲突，请重读后核对再预览。")}
      <button type="button" onClick={() => void reload().then(() => setError("")).catch(reason => setError((reason as Error).message))}>{t("重试读取")}</button></p>}
    {notice && <p role="status">{notice}</p>}
    {loading ? <p>{t("加载中…")}</p> : <div className="admin-tag-list">
      {items.map(item => <button type="button" key={item.id} aria-pressed={selectedId === item.id}
        onClick={() => { if (!mayReplaceDraft()) return; setSelectedId(item.id); setDraft(draftOf(item)); setPreview(null); setError(""); setNotice(""); }}>
        <span className="admin-tag-color" style={{background: item.color}} />{item.name}{item.default ? ` · ${t("默认")}` : ""}
      </button>)}
      <button type="button" onClick={() => { if (!mayReplaceDraft()) return; setSelectedId(null); setDraft({name: "", color: "#888888", order: 100, default: false}); setPreview(null); setError(""); setNotice(""); }}>{t("新建分类")}</button>
    </div>}
    {draft && <div className="admin-tag-editor">
      <h3>{current ? tf("编辑分类：{0}", current.name) : selectedId !== null ? t("分类已失效") : t("新建分类")}</h3>
      {selectedId !== null && !current && <p className="error" role="alert">{t("原分类已不存在，请取消当前编辑。")}</p>}
      <div className="admin-tag-fields">
        <label>{t("分类名称")}<input maxLength={32} value={draft.name} onChange={event => edit({...draft, name: event.target.value})} /></label>
        <label>{t("颜色（#RRGGBB）")}<input type="color" value={draft.color} onChange={event => edit({...draft, color: event.target.value})} /></label>
        <label>{t("排序")}<input type="number" min={1} max={10000} value={draft.order} onChange={event => edit({...draft, order: Number(event.target.value)})} /></label>
        <label className="admin-tag-checkbox"><input type="checkbox" checked={draft.default} onChange={event => edit({...draft, default: event.target.checked})} />{t("设为默认分类")}</label>
      </div>
      <div className="actions"><button type="button" disabled={busy || !draft.name.trim() || selectedId !== null && !current} onClick={() => setPreview("save")}>{t("预览变更")}</button>
        {current && <button type="button" disabled={busy} onClick={() => setPreview("delete")}>{t("预览删除")}</button>}
        {current && <button type="button" disabled={busy} onClick={() => { setPreview(null); setError(""); void reload().catch(reason => setError((reason as Error).message)); }}>{t("重读当前分类")}</button>}
        <button type="button" onClick={() => { setDraft(null); setPreview(null); }}>{t("取消")}</button></div>
      {preview && <div className="admin-tag-preview" role="status">
        <h4>{preview === "delete" ? t("确认删除分类") : t("确认分类变更")}</h4>
        {current && <p>{t("当前：")}{current.name} · {current.color} · {current.order} · {current.default ? t("默认") : t("非默认")}{` · v${current.version}`}</p>}
        {preview === "save" ? <><p>{t("提交：")}{draft.name.trim()} · {draft.color} · {draft.order} · {draft.default ? t("默认") : t("非默认")}</p>
          <button type="button" className="primary" disabled={busy} onClick={() => void save()}>{t("确认保存")}</button></> :
          <><p>{t("只能删除非默认且没有标签引用的分类；服务端会再次检查。")}</p>
            <button type="button" className="primary" disabled={busy} onClick={() => void remove()}>{t("确认删除")}</button></>}
      </div>}
    </div>}
  </section>;
}
