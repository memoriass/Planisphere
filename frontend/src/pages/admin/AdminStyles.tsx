import { useEffect, useState } from "react";
import { api } from "../../services/api";
import { t, tf } from "../../locales/i18n";

type Style = {id: number; name: string; enabled: boolean; order: number; version: number; tagIds: number[]; needsRepair: boolean};
type Draft = {name: string; enabled: boolean; order: number; tagIds: string};
type Preview = {previewId: string; expiresAt: string; matchingMediaCount: number};
const draftOf = (style: Style): Draft => ({name: style.name, enabled: style.enabled, order: style.order, tagIds: style.tagIds.join(", ")});

export function AdminStyles({dirtyChanged}: {dirtyChanged: (dirty: boolean) => void}) {
  const [items, setItems] = useState<Style[]>([]);
  const [drafts, setDrafts] = useState<Record<number, Draft>>({});
  const [previews, setPreviews] = useState<Record<number, Preview>>({});
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let active = true;
    api<{items: Style[]}>("/admin/styles")
      .then(result => { if (active) { setItems(result.items); setDrafts(Object.fromEntries(result.items.map(item => [item.id, draftOf(item)]))); } })
      .catch(reason => { if (active) setError((reason as Error).message); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, []);
  useEffect(() => {
    dirtyChanged(items.some(item => JSON.stringify(drafts[item.id]) !== JSON.stringify(draftOf(item))));
  }, [items, drafts]);
  useEffect(() => () => dirtyChanged(false), []);
  const edit = (id: number, next: Draft) => {
    setDrafts(previous => ({...previous, [id]: next}));
    setPreviews(previous => { const updated = {...previous}; delete updated[id]; return updated; });
  };
  const preview = async (style: Style) => {
    const draft = drafts[style.id];
    const tokens = draft.tagIds.split(/[\s,]+/).filter(Boolean);
    if (tokens.some(value => !/^\d+$/.test(value))) { setError(t("请填写正式标签的数字 ID，用逗号分隔。")); return; }
    setError(""); setBusy(true);
    try {
      const result = await api<Preview>(`/admin/styles/${style.id}/preview`, "POST", {
        version: style.version, name: draft.name.trim(), enabled: draft.enabled, order: draft.order,
        tagIds: tokens.map(Number),
      });
      setPreviews(previous => ({...previous, [style.id]: result}));
    } catch (reason) { setError((reason as Error).message); }
    finally { setBusy(false); }
  };
  const save = async (style: Style) => {
    const current = previews[style.id];
    if (!current) return;
    setError(""); setBusy(true);
    try {
      const updated = await api<Style>(`/admin/styles/${style.id}`, "PATCH", {previewId: current.previewId, confirm: true});
      setItems(previous => previous.map(item => item.id === updated.id ? updated : item));
      setDrafts(previous => ({...previous, [updated.id]: draftOf(updated)}));
      setPreviews(previous => { const next = {...previous}; delete next[style.id]; return next; });
    } catch (reason) { setError((reason as Error).message); }
    finally { setBusy(false); }
  };
  return <section className="admin-style-settings">
    <h2>{t("风格标签映射")}</h2>
    <p>{t("风格由正式标签 ID 定义。启用的风格会出现在探索筛选中；预览后再确认保存。")}</p>
    {error && <p className="error" role="alert">{error}</p>}
    {loading ? <p>{t("加载中…")}</p> : items.map(style => {
      const draft = drafts[style.id];
      if (!draft) return null;
      return <section className="admin-style-row" key={style.id} aria-label={style.name}>
        <label>{t("风格名称")}<input maxLength={40} value={draft.name} onChange={event => edit(style.id, {...draft, name: event.target.value})} /></label>
        <label>{t("排序")}<input type="number" min={1} max={100} value={draft.order}
          onChange={event => edit(style.id, {...draft, order: Number(event.target.value)})} /></label>
        <label>{t("正式标签 ID（逗号分隔）")}<input value={draft.tagIds}
          onChange={event => edit(style.id, {...draft, tagIds: event.target.value})} /></label>
        <label className="admin-style-enable"><input type="checkbox" checked={draft.enabled}
          onChange={event => edit(style.id, {...draft, enabled: event.target.checked})} />{t("启用")}</label>
        {style.needsRepair && <p className="error">{t("此映射需要修复")}</p>}
        <div className="actions"><button type="button" disabled={busy} onClick={() => void preview(style)}>{t("预览变更")}</button>
          {previews[style.id] && <><span role="status">{tf("将匹配 {0} 张图片", previews[style.id].matchingMediaCount)}</span>
            <button type="button" className="primary" disabled={busy} onClick={() => void save(style)}>{t("确认保存")}</button></>}</div>
      </section>;
    })}
  </section>;
}
