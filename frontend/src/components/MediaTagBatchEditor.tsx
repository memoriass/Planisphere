import { useEffect, useState } from "react";
import { api } from "../services/api";
import { formatInterfaceDate, t, tf } from "../locales/i18n";
import { Modal } from "./Modal";

type TagOption = {tagId: number; name: string; aliases: string[]; categoryName: string; usageCount: number};
type SelectedTag = {id: number; name: string};
type BatchPreview = {previewId: string; expiresAt: string; mediaCount: number; willAddCount: number; willRemoveCount: number;
  items: {mediaId: number; addTagIds: number[]; removeTagIds: number[]}[]};

export function MediaTagBatchEditor({media, currentTags = [], close, saved}: {
  media: {id: number; title: string}[]; currentTags?: SelectedTag[]; close: () => void; saved: () => void;
}) {
  const [mode, setMode] = useState<"add" | "remove">("add");
  const [query, setQuery] = useState("");
  const [result, setResult] = useState<{key: string; items: TagOption[]; error: string; loading: boolean}>({key: "", items: [], error: "", loading: false});
  const [addTags, setAddTags] = useState<SelectedTag[]>([]);
  const [removeTags, setRemoveTags] = useState<SelectedTag[]>([]);
  const [preview, setPreview] = useState<BatchPreview | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const term = query.trim();
  const options = result.key === term ? result.items : [];
  const optionError = result.key === term ? result.error : "";
  const loading = result.key !== term || result.loading;
  const knownNames = Object.fromEntries([...currentTags, ...addTags, ...removeTags].map(item => [item.id, item.name]));
  useEffect(() => {
    if (!term) { setResult({key: "", items: [], error: "", loading: false}); return; }
    const controller = new AbortController();
    setResult({key: term, items: [], error: "", loading: true});
    const timer = window.setTimeout(() => {
      api<{items: TagOption[]}>(`/tags/suggest?${new URLSearchParams({scope: "mine", q: term, limit: "20"})}`, "GET", undefined, controller.signal)
        .then(response => { if (!controller.signal.aborted) setResult({key: term, items: response.items, error: "", loading: false}); })
        .catch(reason => { if (!controller.signal.aborted) setResult({key: term, items: [], error: (reason as Error).message, loading: false}); });
    }, 120);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [term]);
  const pick = (item: TagOption) => {
    const selected = {id: item.tagId, name: item.name};
    if (mode === "add") {
      setAddTags(previous => previous.some(tag => tag.id === selected.id) ? previous : [...previous, selected]);
      setRemoveTags(previous => previous.filter(tag => tag.id !== selected.id));
    } else {
      setRemoveTags(previous => previous.some(tag => tag.id === selected.id) ? previous : [...previous, selected]);
      setAddTags(previous => previous.filter(tag => tag.id !== selected.id));
    }
    setQuery(""); setPreview(null);
  };
  const inspect = async () => {
    setBusy(true); setError(""); setPreview(null);
    try {
      const result = await api<BatchPreview>("/media/tags/batch-preview", "POST", {
        mediaIds: media.map(item => item.id), addTagIds: addTags.map(item => item.id), removeTagIds: removeTags.map(item => item.id),
      });
      setPreview(result);
    } catch (reason) { setError((reason as Error).message); }
    finally { setBusy(false); }
  };
  const apply = async () => {
    if (!preview) return;
    setBusy(true); setError("");
    try {
      await api("/media/tags/batch", "POST", {previewId: preview.previewId, confirm: true});
      saved(); close();
    } catch (reason) { setError((reason as Error).message); setPreview(null); }
    finally { setBusy(false); }
  };
  const tagName = (id: number) => knownNames[id] ? `#${knownNames[id]}` : tf("正式标签 ID {0}（含蕴含标签）", id);
  return <Modal title={t("维护本人图片的正式标签")} description={tf("已选择 {0} 张图片。新增会展开蕴含标签；移除只移除指定标签。", media.length)} close={close} wide>
    <div className="media-tag-batch">
      {error && <p className="error" role="alert">{error} {t("预览失效或图片已改变时，请重读后重新预览。")}</p>}
      <p>{t("目标图片：")}{media.map(item => `${item.title} (ID ${item.id})`).join("、")}</p>
      {!!currentTags.length && <div><strong>{t("当前标签")}</strong><div className="admin-tag-list">{currentTags.map(item => <button type="button" key={item.id}
        aria-pressed={removeTags.some(tag => tag.id === item.id)}
        onClick={() => { setRemoveTags(previous => previous.some(tag => tag.id === item.id) ? previous.filter(tag => tag.id !== item.id) : [...previous, item]);
          setAddTags(previous => previous.filter(tag => tag.id !== item.id)); setPreview(null); }}>#{item.name} · {t("标记移除")}</button>)}</div></div>}
      <div className="media-tag-mode" role="group" aria-label={t("标签操作")}>{(["add", "remove"] as const).map(item => <button type="button" key={item}
        aria-pressed={mode === item} onClick={() => { setMode(item); setQuery(""); }}>{item === "add" ? t("新增标签") : t("移除标签")}</button>)}</div>
      <label>{mode === "add" ? t("查找要新增的正式标签") : t("查找要移除的正式标签")}
        <input value={query} maxLength={100} onChange={event => setQuery(event.target.value)} placeholder={t("输入标签名称或别名")} /></label>
      {loading && term && <p role="status">{t("搜寻中…")}</p>}
      {optionError && <p className="error" role="alert">{optionError}</p>}
      {!!options.length && <div className="admin-tag-picker-results" role="listbox" aria-label={t("正式标签候选")}>
        {options.map(item => <button type="button" role="option" aria-selected={false} key={item.tagId} onClick={() => pick(item)}>
          <strong>#{item.name}</strong><small>{item.aliases.join("、")}{item.aliases.length ? " · " : ""}{item.categoryName}</small></button>)}
      </div>}
      {!!term && !loading && !optionError && !options.length && <p>{t("暂无匹配正式标签")}</p>}
      <div><strong>{t("待新增：")}</strong><div className="admin-tag-list">{addTags.length ? addTags.map(item => <button type="button" key={item.id}
        aria-label={tf("移除待新增标签 {0}", item.name)} onClick={() => { setAddTags(previous => previous.filter(tag => tag.id !== item.id)); setPreview(null); }}>#{item.name} ×</button>) : t("无")}</div></div>
      <div><strong>{t("待移除：")}</strong><div className="admin-tag-list">{removeTags.length ? removeTags.map(item => <button type="button" key={item.id}
        aria-label={tf("移除待移除标签 {0}", item.name)} onClick={() => { setRemoveTags(previous => previous.filter(tag => tag.id !== item.id)); setPreview(null); }}>#{item.name} ×</button>) : t("无")}</div></div>
      <div className="actions"><button type="button" disabled={busy || !media.length || media.length > 100 || !addTags.length && !removeTags.length}
        onClick={() => void inspect()}>{t("预览标签变更")}</button><button type="button" onClick={close}>{t("取消")}</button></div>
      {preview && <div className="admin-tag-preview" role="status">
        <h3>{t("确认标签变更")}</h3>
        <p>{tf("涉及 {0} 张图片，新增 {1} 个关联，移除 {2} 个关联。", preview.mediaCount, preview.willAddCount, preview.willRemoveCount)}</p>
        <ul>{preview.items.map(item => <li key={item.mediaId}>
          <strong>{media.find(value => value.id === item.mediaId)?.title || `ID ${item.mediaId}`}</strong>：
          {t("新增：")}{item.addTagIds.map(tagName).join("、") || t("无")}；{t("移除：")}{item.removeTagIds.map(tagName).join("、") || t("无")}
        </li>)}</ul>
        <p>{t("预览有效至：")}{formatInterfaceDate(preview.expiresAt)}</p>
        <button type="button" className="primary" disabled={busy || !preview.willAddCount && !preview.willRemoveCount} onClick={() => void apply()}>{t("确认应用")}</button>
      </div>}
    </div>
  </Modal>;
}
