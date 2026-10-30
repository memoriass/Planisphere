import { t, tf } from "../../locales/i18n";
import { useState } from "react";
import { ChevronLeft, ChevronRight, MoreHorizontal } from "lucide-react";
import type { Ancestor } from "../../services/api";

export function AlbumBreadcrumbs({ path, scope, go }: { path: Ancestor[]; scope: string; go: (id: number | null) => void }) {
  const [expanded, setExpanded] = useState(false);
  const rootName = scope === "mine" ? t("我的相册") : t("公开相册");
  const parent = path.at(-2);
  const collapsed = path.length > 3 && !expanded;
  const shown: (Ancestor | null)[] = collapsed ? [path[0], null, ...path.slice(-2)] : path;
  return <div className="breadcrumbs-bar">
    <button type="button" className="back-button" aria-label={tf("返回父层：{0}", parent?.name || rootName)}
      title={tf("返回父层：{0}", parent?.name || rootName)} onClick={() => go(parent?.id || null)}>
      <ChevronLeft size={16} /><span className="btn-text">{t("返回父层")}</span>
    </button>
    <nav className="breadcrumbs" aria-label={t("相册路径")}>
      <button type="button" onClick={() => go(null)}>{rootName}</button>
      {shown.map((part, index) => <span className="breadcrumb-segment" key={part?.id || "ellipsis"}>
        <ChevronRight size={13} className="breadcrumb-sep" aria-hidden="true" />
        {part ? <button type="button" aria-current={index === shown.length - 1 ? "page" : undefined}
          title={part.name} onClick={() => go(part.id)}>{part.name}</button> :
          <button type="button" className="breadcrumb-ellipsis-btn" title={t("展开完整相册路径")} aria-label={t("展开完整相册路径")}
            onClick={() => setExpanded(true)}><MoreHorizontal size={14} /></button>}
      </span>)}
    </nav>
  </div>;
}
