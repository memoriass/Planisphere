import { useEffect, useState } from "react";
import { api } from "../../services/api";
import { t } from "../../locales/i18n";
import { AdminTagCategories } from "./AdminTagCategories";
import { AdminTags } from "./AdminTags";
import { AdminTagMerge } from "./AdminTagMerge";
import type { AdminTagCategory } from "../../services/tag-governance-api";

export function AdminTagGovernance({dirtyChanged}: {dirtyChanged: (dirty: boolean) => void}) {
  const [view, setView] = useState<"categories" | "tags" | "merge">("tags");
  const [categories, setCategories] = useState<AdminTagCategory[]>([]);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [revision, setRevision] = useState(0);
  const [dirty, setDirty] = useState({categories: false, tags: false});
  useEffect(() => { dirtyChanged(dirty.categories || dirty.tags); }, [dirty]);
  useEffect(() => () => dirtyChanged(false), []);
  const refreshCategories = async () => {
    try {
      const result = await api<{items: AdminTagCategory[]}>("/admin/tag-categories");
      setCategories(result.items); setError("");
    } catch (reason) { setError((reason as Error).message); }
  };
  useEffect(() => { void refreshCategories(); }, []);
  return <div className="admin-tag-governance">
    <nav className="admin-subtabs" aria-label={t("正式标签治理页面")}>
      {(["tags", "categories", "merge"] as const).map((item, index) => <button type="button" key={item}
        className={`admin-tab ${view === item ? "active" : ""}`} aria-current={view === item ? "page" : undefined}
        onClick={() => setView(item)}>{[t("正式标签"), t("标签分类"), t("合并标签")][index]}</button>)}
    </nav>
    {error && <p className="error" role="alert">{t("标签分类读取失败：")}{error}<button type="button" onClick={() => void refreshCategories()}>{t("重试")}</button></p>}
    {notice && <p role="status">{notice}</p>}
    <div hidden={view !== "categories"}><AdminTagCategories dirtyChanged={value => setDirty(previous => ({...previous, categories: value}))}
      changed={() => void refreshCategories()} /></div>
    <div hidden={view !== "tags"}><AdminTags key={revision} categories={categories}
      dirtyChanged={value => setDirty(previous => ({...previous, tags: value}))} /></div>
    <div hidden={view !== "merge"}><AdminTagMerge blocked={dirty.tags} merged={() => { setRevision(value => value + 1); setView("tags"); setNotice(t("标签已合并。")); }} /></div>
  </div>;
}
