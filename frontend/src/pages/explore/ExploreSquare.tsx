import { t, tf } from "../../locales/i18n";
import { useEffect, useRef, useState } from "react";
import { Image as ImageIcon, Search, SlidersHorizontal, X, Grid2X2, Columns3, RefreshCw } from "lucide-react";
import clsx from "clsx";
import { useExploreFeed } from "../../hooks/useExploreFeed";
import type { PhotoFeedCache } from "../../hooks/feedWindow";
import { useMasonryWindow } from "../../hooks/useMasonryWindow";
import { api, photoTitle, type Photo, type User } from "../../services/api";
import { PhotoCaption } from "../../components/PhotoCaption";
import { useTransparency } from "../../components/TransparencyPreferences";
import { formatSiteNumber, useBranding } from "../../app/branding";

type TagSuggestion = {tagId: number; name: string; aliases: string[]; categoryId: number; categoryName: string; usageCount: number};
type TagCategory = {id: number; name: string; usageCount: number};
type StyleOption = {id: number; name: string; order: number; usageCount: number};
type TagChip = {id: number; name: string; excluded: boolean};

function searchParts(query: string): {keyword: string; chips: TagChip[]} {
  const chips: TagChip[] = [];
  const keyword = query.replace(/(^|\s)(-?)(?:tag:|#)(?:"([^"]+)"|([^\s]+))/gi, (_all, space: string, minus: string, quoted: string, bare: string) => {
    chips.push({id: 0, name: quoted || bare, excluded: minus === "-"});
    return space;
  }).trim().replace(/\s+/g, " ");
  return {keyword, chips};
}

function searchQuery(keyword: string, chips: TagChip[]): string {
  return [keyword.trim(), ...chips.map(chip => `${chip.excluded ? "-" : ""}tag:${JSON.stringify(chip.name)}`)].filter(Boolean).join(" ");
}

function normalizeHashTags(value: string): string {
  let quoted = false;
  let result = "";
  for (let index = 0; index < value.length;) {
    if (value[index] === '"') { quoted = !quoted; result += value[index++]; continue; }
    if (!quoted && (index === 0 || /\s/.test(value[index - 1]))) {
      const excluded = value[index] === "-";
      const marker = index + Number(excluded);
      if (value[marker] === "#") {
        let end = marker + 1;
        while (end < value.length && !/[\s"]/.test(value[end])) end++;
        if (end > marker + 1) {
          result += `${excluded ? "-" : ""}tag:${JSON.stringify(value.slice(marker + 1, end))}`;
          index = end;
          continue;
        }
      }
    }
    result += value[index++];
  }
  return result;
}

export function ExploreSquare({ onOpenPhoto, queryString, navigate, updatedPhoto, pageSize, user, alphaEnabled,
  cache, restoreAnchorId, restoreAnchorY }: {
  onOpenPhoto: (photo: Photo) => void; queryString: string; navigate: (query: string) => void; updatedPhoto: Photo | null;
  pageSize: number; user: User | null; alphaEnabled: boolean; cache: PhotoFeedCache;
  restoreAnchorId?: number | null; restoreAnchorY?: number;
}) {
  const params = new URLSearchParams(queryString);
  const initialSearch = params.get("q") || "";
  const [draft, setDraft] = useState("");
  const transparency = useTransparency(true);
  const branding = useBranding();
  const search = initialSearch;
  const restored = searchParts(search);
  let chips = restored.chips;
  try {
    const stored = JSON.parse(params.get("tagChips") || "null");
    if (Array.isArray(stored) && stored.length <= 20 && stored.every(item => Number.isInteger(item.id) && item.id >= 0 &&
      typeof item.name === "string" && item.name.length > 0 && item.name.length <= 100 && typeof item.excluded === "boolean") &&
      (searchQuery(restored.keyword, stored) === normalizeHashTags(search).trim() ||
        searchQuery(restored.keyword, stored.filter(item => item.id === 0)) === normalizeHashTags(search).trim())) chips = stored;
  } catch { /* Older shared links contain only q. */ }
  const keyword = restored.keyword;
  const legacyChips = chips.filter(chip => chip.id === 0);
  const queryText = searchQuery(keyword, legacyChips);
  const includeTagIds = chips.filter(chip => chip.id > 0 && !chip.excluded).map(chip => chip.id).join(",");
  const excludeTagIds = chips.filter(chip => chip.id > 0 && chip.excluded).map(chip => chip.id).join(",");
  const searchLabel = [keyword, ...chips.map(chip => `${chip.excluded ? t("排除") + " " : ""}#${chip.name}`)].filter(Boolean).join(" · ");
  const orientation = params.get("orientation") || "";
  const format = params.get("format") || "";
  const hasAlpha = alphaEnabled && ["true", "false"].includes(params.get("hasAlpha") || "") ? params.get("hasAlpha") || "" : "";
  const order = params.get("order") || "newest";
  const visibility = params.get("visibility") === "mine" && user ? "mine" : "public";
  const categoryId = params.get("category") || "";
  const styleIds = params.get("styleIds") || "";
  const title = params.get("title") || "";
  const creator = params.get("creator") || "";
  const source = params.get("source") || "";
  const pixivId = params.get("pixivId") || "";
  const [metadataDraft, setMetadataDraft] = useState({title, creator, source, pixivId});
  const selectedStyles = styleIds.split(",").filter(Boolean);
  const [categoryResult, setCategoryResult] = useState<{key: string; items: TagCategory[]; error: string}>({key: "", items: [], error: ""});
  const [styleResult, setStyleResult] = useState<{key: string; items: StyleOption[]; error: string}>({key: "", items: [], error: ""});
  const [suggestionResult, setSuggestionResult] = useState<{key: string; items: TagSuggestion[]; error: string; loading: boolean}>({key: "", items: [], error: "", loading: false});
  const [suggestionOpen, setSuggestionOpen] = useState(false);
  const [activeSuggestion, setActiveSuggestion] = useState(-1);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const cards = params.get("view") === "cards";
  const context = Number(params.get("searchAlbum")) > 0 ? {id: Number(params.get("searchAlbum")), name: params.get("searchAlbumName") || tf("相册 {0}", params.get("searchAlbum"))} : null;
  const composing = useRef(false);
  const compositionEndedAt = useRef(-Infinity);
  const searchInput = useRef<HTMLInputElement>(null);
  useEffect(() => { setMetadataDraft({title, creator, source, pixivId}); }, [title, creator, source, pixivId]);
  function update(values: Record<string, string>) {
    const next = new URLSearchParams(queryString);
    for (const [key, value] of Object.entries(values)) { if (value) next.set(key, value); else next.delete(key); }
    navigate(next.toString());
  }
  const query = new URLSearchParams({ scope: visibility,
    q: [categoryId && `tagCategory:${categoryId}`, normalizeHashTags(queryText)].filter(Boolean).join(" "),
    orientation, format, order, title, creator, source, pixivId, ...(hasAlpha ? {hasAlpha} : {}),
    ...(context ? {albumId: String(context.id)} : {}), ...(styleIds ? {styleIds} : {}),
    ...(includeTagIds ? {includeTagIds} : {}), ...(excludeTagIds ? {excludeTagIds} : {}) }).toString();
  const feed = useExploreFeed(query, updatedPhoto, pageSize, cache, String(user?.id || "guest"), restoreAnchorId, restoreAnchorY);
  const {wall, height: wallHeight, visible, setFocused, baseHeights, layoutWidth, firstTop, viewport} =
    useMasonryWindow(feed.items, cards, feed.startIndex, feed.baseHeights, feed.baseWidth, restoreAnchorId);
  const sentinel = useRef<HTMLDivElement>(null);
  const previousSentinel = useRef<HTMLDivElement>(null);
  useEffect(() => {feed.checkpoint(baseHeights, layoutWidth);}, [feed.checkpoint, baseHeights, layoutWidth]);
  const filtered = !!(search || chips.length || orientation || format || hasAlpha || context || categoryId || styleIds || title || creator || source || pixivId);
  const suggestionTerm = draft.trim();
  const metadataFilters = {title, creator, source, pixivId};
  const sharedFilters = {scope: visibility, ...metadataFilters, ...(hasAlpha ? {hasAlpha} : {}), ...(context ? {albumId: String(context.id)} : {}),
    ...(styleIds ? {styleIds} : {}), ...(includeTagIds ? {includeTagIds} : {}), ...(excludeTagIds ? {excludeTagIds} : {})};
  const categoryKey = new URLSearchParams({...sharedFilters, contextQ: normalizeHashTags(queryText)}).toString();
  const styleKey = new URLSearchParams({...sharedFilters,
    q: [categoryId && `tagCategory:${categoryId}`, normalizeHashTags(queryText)].filter(Boolean).join(" ")}).toString();
  const suggestionKey = new URLSearchParams({...sharedFilters, limit: "20", q: suggestionTerm,
    contextQ: normalizeHashTags([categoryId && `tagCategory:${categoryId}`, queryText].filter(Boolean).join(" "))}).toString();
  const categories = categoryResult.key === categoryKey ? categoryResult.items : [];
  const categoryError = categoryResult.key === categoryKey ? categoryResult.error : "";
  const styles = styleResult.key === styleKey ? styleResult.items : [];
  const styleError = styleResult.key === styleKey ? styleResult.error : "";
  const suggestions = suggestionResult.key === suggestionKey ? suggestionResult.items : [];
  const suggestionError = suggestionResult.key === suggestionKey ? suggestionResult.error : "";
  const suggestionLoading = suggestionResult.key !== suggestionKey || suggestionResult.loading;
  const applyTags = (next: TagChip[]) => update({q: searchQuery(keyword, next.filter(chip => chip.id === 0)), tagChips: next.length ? JSON.stringify(next) : ""});
  const reset = () => { setDraft(""); setMetadataDraft({title: "", creator: "", source: "", pixivId: ""}); setSuggestionOpen(false); update({q: "", tagChips: "", orientation: "", format: "", hasAlpha: "", category: "", styleIds: "", title: "", creator: "", source: "", pixivId: "", searchAlbum: "", searchAlbumName: ""}); };
  const appendTag = (item: TagSuggestion) => {
    const oldIndex = chips.findIndex(chip => chip.id === 0 && (chip.name === item.name || item.aliases.includes(chip.name)));
    if (oldIndex >= 0) applyTags(chips.map((chip, index) => index === oldIndex ? {...chip, id: item.tagId, name: item.name} : chip));
    else if (!chips.some(chip => chip.id === item.tagId || chip.name === item.name || item.aliases.includes(chip.name)))
      applyTags([...chips, {id: item.tagId, name: item.name, excluded: false}]);
    setDraft("");
    setSuggestionOpen(false); setActiveSuggestion(-1);
    requestAnimationFrame(() => searchInput.current?.focus());
  };
  const commitKeyword = () => {
    if (!draft.trim() || composing.current) return;
    update({q: searchQuery([keyword, draft.trim()].filter(Boolean).join(" "), legacyChips), tagChips: chips.length ? JSON.stringify(chips) : ""});
    setDraft(""); setSuggestionOpen(false); searchInput.current?.focus();
  };

  useEffect(() => {
    let active = true;
    setCategoryResult({key: categoryKey, items: [], error: ""});
    api<{items: TagCategory[]}>(`/tags/categories?${categoryKey}`)
      .then(result => { if (active) setCategoryResult({key: categoryKey, items: result.items, error: ""}); })
      .catch(reason => { if (active) setCategoryResult({key: categoryKey, items: [], error: (reason as Error).message}); });
    return () => { active = false; };
  }, [categoryKey]);
  useEffect(() => {
    let active = true;
    setStyleResult({key: styleKey, items: [], error: ""});
    api<{items: StyleOption[]}>(`/styles?${styleKey}`)
      .then(result => { if (active) setStyleResult({key: styleKey, items: result.items, error: ""}); })
      .catch(reason => { if (active) setStyleResult({key: styleKey, items: [], error: (reason as Error).message}); });
    return () => { active = false; };
  }, [styleKey]);
  useEffect(() => {
    if (!suggestionOpen || !suggestionTerm || composing.current) return;
    const controller = new AbortController();
    setSuggestionResult({key: suggestionKey, items: [], error: "", loading: true});
    setActiveSuggestion(-1);
    const timer = window.setTimeout(() => {
      api<{items: TagSuggestion[]}>(`/tags/suggest?${suggestionKey}`, "GET", undefined, controller.signal)
        .then(result => { if (!controller.signal.aborted) setSuggestionResult({key: suggestionKey, items: result.items, error: "", loading: false}); })
        .catch(reason => { if (!controller.signal.aborted) setSuggestionResult({key: suggestionKey, items: [], error: (reason as Error).message, loading: false}); });
    }, 120);
    return () => { window.clearTimeout(timer); controller.abort(); };
  }, [suggestionKey, suggestionOpen, suggestionTerm]);

  useEffect(() => {
    const el = sentinel.current;
    if (!el || !feed.next || feed.loadingMore || feed.loadError) return;
    const observer = new IntersectionObserver(
      ([entry]) => {
        if (entry.isIntersecting) void feed.loadMore();
      },
      { rootMargin: "1600px" },
    );
    observer.observe(el);
    return () => observer.disconnect();
  }, [feed.next, feed.loadingMore, feed.loadError, feed.loadMore]);
  useEffect(() => {
    const element = previousSentinel.current;
    if (!element || !feed.previousAvailable || feed.loadingPrevious || feed.previousError) return;
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) void feed.loadPrevious();
    }, {rootMargin: "2400px"});
    observer.observe(element);
    return () => observer.disconnect();
  }, [feed.previousAvailable, feed.loadingPrevious, feed.previousError, feed.loadPrevious]);
  useEffect(() => {
    if (restoreAnchorId || !feed.previousAvailable || feed.loading || feed.loadingPrevious || feed.loadingMore ||
        feed.loadingAnchor || feed.previousError || viewport.bottom >= firstTop - 2400) return;
    const timer = window.setTimeout(() => void feed.seekPrevious(viewport.top), 150);
    return () => window.clearTimeout(timer);
  }, [restoreAnchorId, feed.previousAvailable, feed.loading, feed.loadingPrevious, feed.loadingMore, feed.loadingAnchor,
    feed.previousError, feed.seekPrevious, viewport.top, viewport.bottom, firstTop]);
  return (
    <div className={clsx("explore-container", cards && "explore-cards")}>
      <div className="explore-tools">
        <div className="explore-toolbar">
          <form className="explore-search" role="search" onSubmit={event => {
            event.preventDefault();
            if (composing.current || performance.now() - compositionEndedAt.current < 200) return;
            if (suggestionOpen && activeSuggestion >= 0 && suggestions[activeSuggestion]) {
              appendTag(suggestions[activeSuggestion]); return;
            }
            if (!suggestionOpen) commitKeyword();
          }}>
            <button type="button" className="explore-tool" aria-label={t("搜寻筛选")} title={t("搜寻筛选")}
              aria-expanded={filtersOpen} aria-controls="explore-filters" onClick={() => setFiltersOpen(value => !value)}>
              <SlidersHorizontal size={19} />
            </button>
            {chips.map(chip => <span className="explore-inline-chip" key={`${chip.id}-${chip.name}`}>
              <button type="button" title={t("切换包含或排除")} aria-label={`${t("切换包含或排除")} #${chip.name}`}
                onClick={() => applyTags(chips.map(value => value === chip ? {...value, excluded: !value.excluded} : value))}>
                {chip.excluded ? t("排除") : "#"}{chip.name}</button>
              <button type="button" aria-label={`${t("移除")} #${chip.name}`} onClick={() => applyTags(chips.filter(value => value !== chip))}><X size={12} /></button>
            </span>)}
            {keyword && <span className="explore-inline-chip"><span>{keyword}</span><button type="button" aria-label={t("移除关键词")}
              onClick={() => update({q: searchQuery("", legacyChips), tagChips: chips.length ? JSON.stringify(chips) : ""})}><X size={12} /></button></span>}
            <input ref={searchInput} aria-label={visibility === "mine" ? t("搜寻本人图片") : t("搜寻公开图片")}
              role="combobox" aria-autocomplete="list" aria-expanded={suggestionOpen && !!suggestions.length}
              aria-controls={suggestionOpen && (suggestions.length > 0 || !!suggestionError) ? "explore-main-suggestions" : undefined}
              aria-activedescendant={suggestionOpen && suggestions[activeSuggestion] ? `explore-tag-${suggestions[activeSuggestion].tagId}` : undefined}
              placeholder={chips.length || keyword ? t("继续输入标签…") : context ? tf("在「{0}」及子相册中搜寻…", context.name) : t("输入标签，选择候选…")} value={draft}
              maxLength={180} onChange={event => { setDraft(event.target.value); setSuggestionOpen(true); setActiveSuggestion(-1); }}
              onFocus={() => setSuggestionOpen(true)}
              onCompositionStart={() => { composing.current = true; compositionEndedAt.current = -Infinity;
                setSuggestionOpen(false); setActiveSuggestion(-1); }}
              onCompositionEnd={() => { composing.current = false; compositionEndedAt.current = performance.now();
                setSuggestionOpen(true); setActiveSuggestion(-1); }}
              onKeyDown={event => {
                if (event.nativeEvent.isComposing || event.keyCode === 229 || composing.current ||
                  event.key === "Enter" && performance.now() - compositionEndedAt.current < 200) {
                  if (event.key === "Enter") event.preventDefault();
                  return;
                }
                if (event.key === "Escape") { setSuggestionOpen(false); setActiveSuggestion(-1); return; }
                if (suggestionOpen && suggestions.length && (event.key === "ArrowDown" || event.key === "ArrowUp")) {
                  event.preventDefault();
                  setActiveSuggestion(current => event.key === "ArrowDown"
                    ? (current + 1) % suggestions.length : (current + suggestions.length) % suggestions.length);
                }
              }} />
            {draft && <button type="button" className="explore-tool" aria-label={t("清除输入")}
              onClick={() => { setDraft(""); setSuggestionOpen(false); }}><X size={17} /></button>}
            <button type="button" className="explore-keyword-action" disabled={!draft.trim()} onClick={commitKeyword}><Search size={16} />{t("按关键词搜索")}</button>
            {suggestionOpen && (suggestions.length > 0 || suggestionError) && <div id="explore-main-suggestions"
              className="explore-main-suggestions" role="listbox" aria-label={t("标签补全结果")}>
              {suggestionError && <p className="error" role="alert">{t("标签补全失败：")}{suggestionError}</p>}
              {suggestions.map((item, index) => <div className="explore-main-suggestion" role="presentation" key={item.tagId}>
                <button id={`explore-tag-${item.tagId}`} role="option" type="button"
                  aria-selected={activeSuggestion === index} onClick={() => appendTag(item)}>
                  <strong>#{item.name}</strong><small>{t(item.categoryName)}{item.aliases.length ? ` · ${item.aliases.join("、")}` : ""}
                    {Number.isFinite(item.usageCount) ? ` · ${formatSiteNumber(item.usageCount, branding)} ${t("张图片")}` : ""}</small></button>
              </div>)}
            </div>}
            {suggestionOpen && !!suggestionTerm && !suggestions.length && !suggestionError && !suggestionLoading && <div className="explore-no-suggestions" role="status">{t("暂无匹配标签，可按关键词搜索")}</div>}
          </form>
          {user && <div className="explore-scope" role="group" aria-label={t("搜索可见范围")}>
            <button type="button" aria-pressed={visibility === "public"} onClick={() => update({visibility: ""})}>{t("公开")}</button>
            <button type="button" aria-pressed={visibility === "mine"} onClick={() => update({visibility: "mine"})}>{t("本人")}</button>
          </div>}
          {alphaEnabled && <button type="button" className="explore-alpha" aria-pressed={hasAlpha === "true"}
            onClick={() => update({hasAlpha: hasAlpha === "true" ? "" : "true"})}>{t("透明素材")}</button>}
          <div className="explore-view" role="group" aria-label={t("图片查看方式")}>
            <button className="explore-tool" aria-label={t("卡片查看")} title={t("卡片查看")} aria-pressed={cards} onClick={() => update({view:"cards"})}><Grid2X2 size={19} /></button>
            <button className="explore-tool" aria-label={t("原比例瀑布流")} title={t("原比例瀑布流")} aria-pressed={!cards} onClick={() => update({view:""})}><Columns3 size={19} /></button>
          </div>
          <select className="explore-order" aria-label={t("图片排序")} value={order} onChange={event => update({order:event.target.value})}>
            <option value="newest">{t("最新上传")}</option><option value="oldest">{t("最早上传")}</option>
          </select>
        </div>
        <div id="explore-filters" className="explore-filters" hidden={!filtersOpen}>
          <form className="explore-metadata-filters" onSubmit={event => { event.preventDefault();
            const values = {title: metadataDraft.title.trim(), creator: metadataDraft.creator.trim(),
              source: metadataDraft.source.trim(), pixivId: metadataDraft.pixivId.trim()};
            setMetadataDraft(values); update(values);
          }}>
            <label>{t("作品标题")}<input maxLength={200} value={metadataDraft.title} onChange={event => setMetadataDraft({...metadataDraft, title: event.target.value})} /></label>
            <label>{t("作者")}<input maxLength={200} value={metadataDraft.creator} onChange={event => setMetadataDraft({...metadataDraft, creator: event.target.value})} /></label>
            <label>{t("来源平台、ID 或链接")}<input maxLength={200} value={metadataDraft.source} onChange={event => setMetadataDraft({...metadataDraft, source: event.target.value})} /></label>
            <label>{t("Pixiv 作品 ID 或链接")}<input maxLength={200} value={metadataDraft.pixivId} onChange={event => setMetadataDraft({...metadataDraft, pixivId: event.target.value})} /></label>
            <button type="submit">{t("应用资料筛选")}</button>
          </form>
          <label>{t("图片方向")}<select value={orientation} onChange={event => update({orientation:event.target.value})}>
            <option value="">{t("全部方向")}</option><option value="landscape">{t("横幅")}</option><option value="portrait">{t("直幅")}</option><option value="square">{t("正方形")}</option>
          </select></label>
          <label>{t("文件格式")}<select value={format} onChange={event => update({format:event.target.value})}>
            <option value="">{t("全部格式")}</option><option value="jpeg">JPEG</option><option value="png">PNG</option><option value="webp">WebP</option><option value="gif">GIF</option>
          </select></label>
          {alphaEnabled && <label>{t("透明属性")}<select value={hasAlpha} onChange={event => update({hasAlpha: event.target.value})}>
            <option value="">{t("全部透明状态")}</option><option value="true">{t("已判定透明")}</option><option value="false">{t("已判定不透明")}</option>
          </select></label>}
          <label>{t("标签类型")}<select value={categoryId} onChange={event => update({category:event.target.value})}>
            <option value="">{t("全部类型")}</option>
            {categories.map(item => <option key={item.id} value={item.id}>{t(item.name)}{Number.isFinite(item.usageCount) ? ` (${formatSiteNumber(item.usageCount, branding)})` : ""}</option>)}
          </select></label>
          {categoryError && categoryError !== feed.loadError && <p className="error" role="alert">{t("标签类型读取失败：")}{categoryError}</p>}
          {styles.length > 0 && <fieldset className="explore-styles"><legend>{t("风格")}</legend>
            {styles.map(item => <button type="button" key={item.id} aria-pressed={selectedStyles.includes(String(item.id))}
              onClick={() => update({styleIds: (selectedStyles.includes(String(item.id))
                ? selectedStyles.filter(id => id !== String(item.id)) : [...selectedStyles, String(item.id)]).join(",")})}>
              {t(item.name)} <span>{formatSiteNumber(item.usageCount, branding)}</span></button>)}
          </fieldset>}
          {styleError && styleError !== categoryError && styleError !== feed.loadError && <p className="error" role="alert">{t("风格读取失败：")}{styleError}</p>}
          {filtered && <button onClick={reset}>{t("清除条件")}</button>}
          <details className="explore-search-help">
            <summary>{t("素材搜寻语法")}</summary>
            <p>{t("空格连接多个条件会取交集；以双引号搜寻完整词组，词前加减号表示排除。本人范围仅包含自己的图片。")}</p>
            <dl>
              <dt>{t("名称／路径")}</dt><dd><code>{t("name:背景 path:游戏 -草稿")}</code></dd>
              <dt>{t("标签／上传者")}</dt><dd><code>tag:风景 -tag:草稿 user:demo</code>{t("（正式标签及别名可组合、排除；类型可在上方筛选）")}</dd>
              <dt>{t("图片尺寸")}</dt><dd><code>width:&gt;=1920 height:&gt;=1080</code></dd>
              {alphaEnabled && <><dt>{t("透明属性")}</dt><dd><code>has:alpha -has:alpha</code>{t("（未知状态不计入不透明）")}</dd></>}
              <dt>{t("上传日期")}</dt><dd><code>after:2026-01-01 before:2026-12-31</code>{t("（UTC 日期，含当天）")}</dd>
            </dl>
          </details>
        </div>
        {context && <div className="explore-context" role="status"><span>{t("搜寻范围：")}{context.name}{t("（含子相册）")}</span>
          <button className="explore-tool" aria-label={t("移除相册搜寻范围")} onClick={() => update({searchAlbum:"", searchAlbumName:""})}><X size={16} /></button></div>}
      </div>
      <div className="explore-summary">
        <h1>{search || chips.length ? tf("「{0}」的搜寻结果", searchLabel || search) : filtered ? t("搜寻结果") : visibility === "mine" ? t("本人图片搜索") : t("探索")}</h1>
        {feed.loading && <span role="status">{t("搜寻中…")}</span>}
        {filtered && <button className="explore-reset" onClick={reset}>{t("清除条件")}<X size={13} /></button>}
      </div>
      {alphaEnabled && hasAlpha && <p className="explore-alpha-hint">{t("透明筛选只包含已检测的图片；尚未检测的图片可能含透明像素，不计入此结果。")}</p>}
      {feed.loadError && (
        <div className="error banner explore-error" role="alert">
          <span>{feed.loadError}</span>
          <button type="button" onClick={feed.items.length && feed.next ? feed.loadMore : feed.refresh}>
            <RefreshCw size={14} />{t("重试")}</button>
        </div>
      )}
      {feed.previousError && <div className="explore-sentinel photo-stream-retry"><p role="alert">{t("加载上一批失败：")}{feed.previousError}</p>
        <button onClick={() => void (viewport.bottom < firstTop - 2400 ? feed.seekPrevious(viewport.top) : feed.loadPrevious())}>{t("重试")}</button></div>}

      {feed.loading && !feed.items.length ? (
        <div className="explore-loading">
          <ImageIcon size={32} />
          <p>{visibility === "mine" ? t("正在加载本人图片…") : t("正在加载公开图片…")}</p>
        </div>
      ) : feed.items.length > 0 ? (
        <section className="explore-wall-section" aria-label={visibility === "mine" ? t("本人图片墙") : t("公开图片墙")}>
          <div className="photo-wall" ref={wall} style={{ height: wallHeight }}>
            {feed.previousAvailable && <div ref={previousSentinel} aria-hidden="true"
              style={{position: "absolute", top: Math.max(0, firstTop - 1), height: 1, width: 1}} />}
            {visible.map(({ photo: p, width: cardWidth, height, left, top }) => (
              <article
                className="photo-card"
                key={p.id}
                data-photo-id={p.id}
                onFocus={() => setFocused(p.id)}
                style={{ width: cardWidth, height, left, top }}
              >
                <button
                  type="button"
                  className="photo-open"
                  aria-label={tf("预览 {0}", photoTitle(p))}
                  onClick={() => onOpenPhoto(p)}
                  style={{ height: cards ? cardWidth : height }}
                >
                  <img
                    style={transparency}
                    src={p.thumbnail || undefined}
                    alt={photoTitle(p)}
                    loading="lazy" decoding="async"
                    width={p.width}
                    height={p.height}
                  />
                </button>
                <PhotoCaption photo={p} onAlbumSearch={() => {
                  update({searchAlbum: String(p.albumId), searchAlbumName: p.albumName || String(p.albumId)});
                  window.scrollTo(0, 0);
                }} />
              </article>
            ))}
          </div>

          <div ref={sentinel} className="explore-sentinel">
            {feed.loadingMore && (
              <div className="explore-loading-more">{t("加载更多图片中…")}</div>
            )}
            {!feed.loadingMore && feed.next && !feed.loadError && <button onClick={feed.loadMore}>{t("加载更多图片")}</button>}
            {!feed.next && !feed.loadingMore && <p>{t("已到图片列表末尾")}</p>}
          </div>
        </section>
      ) : !feed.loadError && (
        <div className="empty explore-empty">
          <ImageIcon size={36} />
          <h3>{filtered ? t("没有符合条件的图片") : visibility === "mine" ? t("本人图库中尚无图片") : t("当前尚无公开图片")}</h3>
          <p>{filtered ? t("试试其他名称、路径、标签，或放宽搜寻范围。") : visibility === "mine" ? t("你的图片会显示在这里。") : t("公开相册中的图片会显示在这里。")}</p>
          {filtered && <button onClick={reset}>{t("清除条件，查看全部图片")}</button>}
        </div>
      )}
    </div>
  );
}
