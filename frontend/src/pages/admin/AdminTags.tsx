import { useEffect, useRef, useState } from "react";
import { api } from "../../services/api";
import { t, tf } from "../../locales/i18n";
import { AdminTagPicker } from "./AdminTagPicker";
import type { AdminTag, AdminTagCategory } from "../../services/tag-governance-api";

type Draft = {names: string; categoryId: number; description: string; suggestionIds: number[]; implicationIds: number[]; published: boolean};
const draftOf = (item: AdminTag): Draft => ({names: item.names.join("\n"), categoryId: item.categoryId,
  description: item.description || "", suggestionIds: item.suggestionIds, implicationIds: item.implicationIds, published: item.published});
const namesOf = (draft: Draft) => draft.names.split(/\r?\n/).map(value => value.trim()).filter(Boolean);

export function AdminTags({categories, dirtyChanged}: {
  categories: AdminTagCategory[]; dirtyChanged: (dirty: boolean) => void;
}) {
  const [items, setItems] = useState<AdminTag[]>([]);
  const [next, setNext] = useState<number | null>(null);
  const [search, setSearch] = useState("");
  const [appliedSearch, setAppliedSearch] = useState("");
  const [selected, setSelected] = useState<AdminTag | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [relationNames, setRelationNames] = useState<Record<number, string>>({});
  const [preview, setPreview] = useState<"save" | "delete" | null>(null);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const listRequest = useRef(0);
  const mayReplaceDraft = () => !draft || JSON.stringify(draft) === JSON.stringify(selected && draftOf(selected)) ||
    window.confirm(t("切换编辑对象会舍弃当前未保存草稿，是否继续？"));
  const loadList = async (q: string, after: number | null = null) => {
    const request = ++listRequest.current;
    setLoading(true); setError("");
    try {
      const args = new URLSearchParams({q, limit: "30", ...(after ? {after: String(after)} : {})});
      const result = await api<{items: AdminTag[]; next: number | null}>(`/admin/tags?${args}`);
      if (request === listRequest.current) {
        setItems(previous => after ? [...previous, ...result.items] : result.items);
        setNext(result.next);
      }
    } catch (reason) { if (request === listRequest.current) setError((reason as Error).message); }
    finally { if (request === listRequest.current) setLoading(false); }
  };
  useEffect(() => { void loadList(""); }, []);
  useEffect(() => { dirtyChanged(!!draft && JSON.stringify(draft) !== JSON.stringify(selected && draftOf(selected))); }, [draft, selected]);
  useEffect(() => () => dirtyChanged(false), []);
  const loadTag = async (id: number, preserveDraft = false) => {
    setBusy(true); setError("");
    try {
      const item = await api<AdminTag>(`/admin/tags/${id}`);
      setSelected(item); if (!preserveDraft) { setDraft(draftOf(item)); setNotice(""); }
      setPreview(null);
      const ids = [...new Set([...item.suggestionIds, ...item.implicationIds])];
      const results = await Promise.allSettled(ids.map(tagId => api<AdminTag>(`/admin/tags/${tagId}`)));
      setRelationNames(previous => ({...previous, ...Object.fromEntries(results.flatMap(result =>
        result.status === "fulfilled" ? [[result.value.id, result.value.names[0]]] : []))}));
    } catch (reason) { setError((reason as Error).message); }
    finally { setBusy(false); }
  };
  const edit = (nextDraft: Draft) => { setDraft(nextDraft); setPreview(null); };
  const save = async () => {
    if (!draft || preview !== "save") return;
    setBusy(true); setError("");
    try {
      const values = {names: namesOf(draft), categoryId: draft.categoryId, description: draft.description,
        suggestionIds: draft.suggestionIds, implicationIds: draft.implicationIds, published: draft.published,
        confirm: true, ...(selected ? {version: selected.version} : {})};
      const item = await api<AdminTag>(selected ? `/admin/tags/${selected.id}` : "/admin/tags", selected ? "PATCH" : "POST", values);
      setSelected(item); setDraft(draftOf(item)); setPreview(null); setNotice(t("标签已保存。"));
      await loadList(appliedSearch);
    } catch (reason) { setError((reason as Error).message); setPreview(null); }
    finally { setBusy(false); }
  };
  const remove = async () => {
    if (!selected || preview !== "delete") return;
    setBusy(true); setError("");
    try {
      await api(`/admin/tags/${selected.id}`, "DELETE", {version: selected.version, confirm: true});
      setSelected(null); setDraft(null); setPreview(null); setNotice(t("标签已删除。"));
      await loadList(appliedSearch);
    } catch (reason) { setError((reason as Error).message); setPreview(null); }
    finally { setBusy(false); }
  };
  const relationText = (ids: number[]) => ids.map(id => `#${relationNames[id] || id} (ID ${id})`).join("、") || t("无");
  return <section className="admin-tag-section" aria-labelledby="admin-tags-heading">
    <h2 id="admin-tags-heading">{t("正式标签")}</h2>
    <p>{t("主名写在第一行，其余每行一个别名。建议关系仅提供联想；蕴含关系会在添加标签时扩展。未发布且无可见图片的标签不会出现在普通建议中。")}</p>
    {error && <p className="error" role="alert">{error} {t("草稿已保留；如版本冲突，请重读当前标签。")}</p>}
    {notice && <p role="status">{notice}</p>}
    <form className="admin-tag-search" onSubmit={event => { event.preventDefault(); setAppliedSearch(search.trim()); void loadList(search.trim()); }}>
      <label>{t("按主名或别名查找")}<input value={search} maxLength={80} onChange={event => setSearch(event.target.value)} /></label>
      <button type="submit">{t("搜索标签")}</button>
      <button type="button" disabled={!categories.length} onClick={() => { if (!mayReplaceDraft()) return; setSelected(null); setDraft({names: "", categoryId: categories.find(item => item.default)?.id || categories[0]?.id || 0,
        description: "", suggestionIds: [], implicationIds: [], published: false}); setPreview(null); setError(""); setNotice(""); }}>{t("新建标签")}</button>
    </form>
    <div className="admin-tag-list" aria-label={t("标签列表")}>
      {items.map(item => <button type="button" key={item.id} aria-pressed={selected?.id === item.id}
        onClick={() => { if (mayReplaceDraft()) void loadTag(item.id); }}>{item.names[0]} <small>{item.categoryName} · {tf("{0} 张图片", item.postCount)}{item.published ? ` · ${t("已发布")}` : ""}</small></button>)}
    </div>
    {loading && <p role="status">{t("加载中…")}</p>}
    {!loading && !items.length && <p>{t("暂无正式标签")}</p>}
    {next && <button type="button" disabled={loading} onClick={() => void loadList(appliedSearch, next)}>{t("加载更多标签")}</button>}
    {draft && <div className="admin-tag-editor">
      <h3>{selected ? tf("编辑标签：{0}", selected.names[0]) : t("新建标签")}</h3>
      {selected && <p>{t("当前版本：")}{selected.version} · {tf("{0} 张图片", selected.postCount)}</p>}
      <div className="admin-tag-fields">
        <label>{t("主名及别名（每行一个）")}<textarea rows={Math.min(6, Math.max(2, draft.names.split("\n").length))} value={draft.names}
          onChange={event => edit({...draft, names: event.target.value})} /></label>
        <label>{t("标签分类")}<select value={draft.categoryId} onChange={event => edit({...draft, categoryId: Number(event.target.value)})}>
          {categories.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
        </select></label>
        <label>{t("说明")}<textarea maxLength={5000} rows={4} value={draft.description} onChange={event => edit({...draft, description: event.target.value})} /></label>
        <label className="admin-tag-checkbox"><input type="checkbox" checked={draft.published} onChange={event => edit({...draft, published: event.target.checked})} />{t("发布为可选标签")}</label>
      </div>
      <div className="admin-tag-relations">
        {(["suggestionIds", "implicationIds"] as const).map(key => <fieldset key={key}><legend>{key === "suggestionIds" ? t("建议关系") : t("蕴含关系")}</legend>
          <p>{key === "suggestionIds" ? t("选择当前标签建议的其他标签") : t("添加当前标签时自动带上的标签；目标须已发布")}</p>
          <div className="admin-tag-list">{draft[key].map(id => <button type="button" key={id} onClick={() => edit({...draft, [key]: draft[key].filter(value => value !== id)})}
            aria-label={tf("移除关系 {0}", relationNames[id] || id)}>{relationNames[id] || `#${id}`} ×</button>)}</div>
          <AdminTagPicker label={key === "suggestionIds" ? t("查找建议目标") : t("查找蕴含目标")}
            publishedOnly={key === "implicationIds"}
            exclude={[...draft[key], ...(selected ? [selected.id] : [])]}
            onPick={item => { setRelationNames(previous => ({...previous, [item.id]: item.names[0]})); edit({...draft, [key]: [...draft[key], item.id]}); }} />
        </fieldset>)}
      </div>
      <div className="actions"><button type="button" disabled={busy || !categories.length || !namesOf(draft).length} onClick={() => setPreview("save")}>{t("预览变更")}</button>
        {selected && <button type="button" disabled={busy} onClick={() => setPreview("delete")}>{t("预览删除")}</button>}
        {selected && <button type="button" disabled={busy} onClick={() => void loadTag(selected.id, true)}>{t("重读当前标签")}</button>}
        <button type="button" onClick={() => { setSelected(null); setDraft(null); setPreview(null); }}>{t("取消")}</button></div>
      {preview && <div className="admin-tag-preview" role="status">
        <h4>{preview === "delete" ? t("确认删除标签") : t("确认标签变更")}</h4>
        {selected && <><p>{t("当前：")}{selected.names.join("、")} · {selected.categoryName} · {selected.published ? t("已发布") : t("未发布")}</p>
          <p>{t("当前说明：")}{selected.description || t("无")}</p>
          <p>{t("当前建议关系：")}{relationText(selected.suggestionIds)}</p>
          <p>{t("当前蕴含关系：")}{relationText(selected.implicationIds)}</p></>}
        {preview === "save" ? <><p>{t("提交：")}{namesOf(draft).join("、")} · {categories.find(item => item.id === draft.categoryId)?.name || draft.categoryId} · {draft.published ? t("已发布") : t("未发布")}</p>
          <p>{t("说明：")}{draft.description || t("无")}</p>
          <p>{t("建议关系：")}{relationText(draft.suggestionIds)}</p><p>{t("蕴含关系：")}{relationText(draft.implicationIds)}</p>
          <button type="button" className="primary" disabled={busy} onClick={() => void save()}>{t("确认保存")}</button></> :
          <><p>{tf("此标签被 {0} 张图片使用；风格、关系和旧 ID 引用也会阻止删除，服务端会再次检查。", selected?.postCount || 0)}</p>
            <button type="button" className="primary" disabled={busy} onClick={() => void remove()}>{t("确认删除")}</button></>}
      </div>}
    </div>}
  </section>;
}
