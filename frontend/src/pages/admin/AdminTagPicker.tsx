import { useEffect, useState } from "react";
import { api } from "../../services/api";
import { t, tf } from "../../locales/i18n";
import type { AdminTag } from "../../services/tag-governance-api";

export function AdminTagPicker({label, onPick, exclude = [], publishedOnly = false}: {
  label: string; onPick: (tag: AdminTag) => void; exclude?: number[]; publishedOnly?: boolean;
}) {
  const [query, setQuery] = useState("");
  const [result, setResult] = useState<{query: string; items: AdminTag[]; error: string; loading: boolean}>({query: "", items: [], error: "", loading: false});
  const items = result.query === query.trim() ? result.items : [];
  const error = result.query === query.trim() ? result.error : "";
  const loading = result.query !== query.trim() || result.loading;
  useEffect(() => {
    if (!query.trim()) { setResult({query: "", items: [], error: "", loading: false}); return; }
    const controller = new AbortController();
    const term = query.trim();
    setResult({query: term, items: [], error: "", loading: true});
    const timer = window.setTimeout(() => {
      api<{items: AdminTag[]}>(`/admin/tags?${new URLSearchParams({q: term, limit: "20"})}`, "GET", undefined, controller.signal)
        .then(response => { if (!controller.signal.aborted) setResult({query: term, items: response.items, error: "", loading: false}); })
        .catch(reason => { if (!controller.signal.aborted) setResult({query: term, items: [], error: (reason as Error).message, loading: false}); });
    }, 120);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [query]);
  return <div className="admin-tag-picker">
    <label>{label}<input value={query} maxLength={80} onChange={event => setQuery(event.target.value)} placeholder={t("输入正式标签名称或别名")} /></label>
    {loading && <span role="status">{t("搜寻中…")}</span>}
    {error && <p className="error" role="alert">{error}</p>}
    {!!items.length && <div className="admin-tag-picker-results" role="listbox" aria-label={label}>
      {items.filter(item => !exclude.includes(item.id)).map(item => <button type="button" role="option" aria-selected={false} key={item.id}
        disabled={publishedOnly && !item.published}
        onClick={() => { onPick(item); setQuery(""); setResult({query: "", items: [], error: "", loading: false}); }}>
        <strong>#{item.names[0]}</strong><small>{item.names.slice(1).join("、")}{item.names.length > 1 ? " · " : ""}{tf("{0} 张图片", item.postCount)}{!item.published ? ` · ${t("未发布")}` : ""}</small>
      </button>)}
    </div>}
    {!!query && !loading && !error && !items.some(item => !exclude.includes(item.id)) && <p className="muted">{t("暂无匹配正式标签")}</p>}
  </div>;
}
