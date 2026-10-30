import { useEffect, useState } from "react";
import { api, ApiError, photoTitle, type MediaDetails, type Photo, type User } from "../../services/api";
import { t, tf } from "../../locales/i18n";

type Category = { id: number; name: string; color: string; default: boolean };
type Collection = { id: number; name: string; description: string; categoryId: number; visibility: "private" | "public";
  version: number; visibleCount: number; cover: string | null; canEdit: boolean };
type Member = {position: number; media: Photo};
type FormValues = {name: string; description: string; categoryId: number | null; visibility: "private" | "public"};
const emptyForm: FormValues = {name: "", description: "", categoryId: null, visibility: "private"};

type CollectionPageProps = {
  user: User | null; queryString: string; navigate: (query: string) => void; featureError: string;
};

export function CollectionPage(props: CollectionPageProps) {
  const params = new URLSearchParams(props.queryString);
  const scope = params.get("visibility") === "mine" && props.user ? "mine" : "public";
  const id = Number(params.get("collection")) || null;
  // Remount before paint when identity changes, so private responses and pending confirmations cannot cross scopes.
  return <CollectionContent key={`${props.user?.id ?? "guest"}:${scope}:${id ?? "list"}`} {...props} />;
}

function CollectionContent({ user, queryString, navigate, featureError }: CollectionPageProps) {
  const params = new URLSearchParams(queryString);
  const scope = params.get("visibility") === "mine" && user ? "mine" : "public";
  const id = Number(params.get("collection")) || null;
  const [categories, setCategories] = useState<Category[]>([]);
  const [list, setList] = useState<Collection[]>([]);
  const [listLoading, setListLoading] = useState(true);
  const [listNext, setListNext] = useState<number | null>(null);
  const [selected, setSelected] = useState<Collection | null>(null);
  const [detailLoading, setDetailLoading] = useState(!!id);
  const [members, setMembers] = useState<Member[]>([]);
  const [memberNext, setMemberNext] = useState<number | null>(null);
  const [form, setForm] = useState<FormValues | null>(null);
  const [formPreview, setFormPreview] = useState(false);
  const [formConflict, setFormConflict] = useState(false);
  const [deletePreview, setDeletePreview] = useState(false);
  const [addId, setAddId] = useState("");
  const [addAfter, setAddAfter] = useState<number | null>(null);
  const [addPreview, setAddPreview] = useState<MediaDetails | null>(null);
  const [removeId, setRemoveId] = useState<number | null>(null);
  const [orderDraft, setOrderDraft] = useState<number[]>([]);
  const [orderPreview, setOrderPreview] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [status, setStatus] = useState("");
  const [revision, setRevision] = useState(0);

  function updateUrl(patch: Record<string, string>) {
    const target = new URLSearchParams(queryString);
    for (const [key, value] of Object.entries(patch)) { if (value) target.set(key, value); else target.delete(key); }
    navigate(target.toString());
  }
  useEffect(() => {
    let active = true;
    api<{items: Category[]}>("/collection-categories")
      .then(result => { if (active) setCategories(result.items); })
      .catch(reason => { if (active) setError((reason as Error).message); });
    return () => { active = false; };
  }, []);
  useEffect(() => {
    if (id) { setListLoading(false); return; }
    let active = true;
    setList([]); setListNext(null); setListLoading(true); setError("");
    api<{items: Collection[]; next: number | null}>(`/collections?scope=${scope}&limit=30`)
      .then(result => { if (active) {setList(result.items); setListNext(result.next);} })
      .catch(reason => { if (active) setError((reason as Error).message); })
      .finally(() => { if (active) setListLoading(false); });
    return () => { active = false; };
  }, [id, scope, revision, user?.id]);
  useEffect(() => {
    if (!id) {setSelected(null); setMembers([]); setMemberNext(null); setForm(null); return;}
    let active = true;
    setSelected(null); setMembers([]); setMemberNext(null); setDetailLoading(true); setError("");
    Promise.all([
      api<Collection>(`/collections/${id}?scope=${scope}`),
      api<{items: Member[]; next: number | null}>(`/collections/${id}/media?scope=${scope}&limit=48`),
    ])
      .then(([collection, page]) => { if (active) {
        setSelected(collection); setMembers(page.items); setMemberNext(page.next);
        setOrderDraft(page.items.map(item => item.media.id)); setForm(null); setOrderPreview(false);
      } })
      .catch(reason => { if (active) setError((reason as Error).message); })
      .finally(() => { if (active) setDetailLoading(false); });
    return () => { active = false; };
  }, [id, scope, revision, user?.id]);
  const readSelected = async () => {
    if (!id) return;
    setBusy(true); setError("");
    try {
      const [result, page] = await Promise.all([
        api<Collection>(`/collections/${id}?scope=mine`),
        api<{items: Member[]; next: number | null}>(`/collections/${id}/media?scope=mine&limit=48`),
      ]);
      const ids = page.items.map(item => item.media.id);
      setSelected(result); setMembers(page.items); setMemberNext(page.next);
      setOrderDraft(current => current.length === ids.length && current.every(memberId => ids.includes(memberId)) ? current : ids);
      setFormConflict(false); setFormPreview(false); setOrderPreview(false); setDeletePreview(false);
      setRemoveId(null); setAddPreview(null); setAddAfter(null);
    } catch (reason) { setError((reason as Error).message); }
    finally { setBusy(false); }
  };
  const apply = async (action: () => Promise<unknown>, message: string) => {
    setBusy(true); setError(""); setStatus("");
    try { await action(); setRevision(value => value + 1); setStatus(message); }
    catch (reason) { setError((reason as Error).message); if (reason instanceof ApiError && reason.status === 409) setFormConflict(true); }
    finally { setBusy(false); }
  };
  const move = (index: number, delta: number) => {
    const next = [...orderDraft]; const other = index + delta;
    [next[index], next[other]] = [next[other], next[index]];
    setOrderDraft(next); setOrderPreview(false);
  };

  return <section className="collection-page" aria-labelledby="collections-heading">
    <header><h1 id="collections-heading">{id ? selected?.name || t("集合") : t("有序集合")}</h1>
      <p>{t("集合可收纳不同相册的图片，不复制原图。公开浏览只显示仍可见的成员。")}</p></header>
    {featureError && <p className="error" role="alert">{featureError}</p>}
    {error && <p className="error" role="alert">{error}{!formConflict && <button type="button" onClick={() => setRevision(value => value + 1)}>{t("重试")}</button>}</p>}
    {formConflict && id && <button type="button" disabled={busy} onClick={() => void readSelected()}>{t("重读集合并保留草稿")}</button>}
    {status && <p role="status">{status}</p>}
    <div className="collection-toolbar">
      {id && <button type="button" onClick={() => updateUrl({collection: ""})}>{t("返回集合列表")}</button>}
      <div role="group" aria-label={t("集合可见范围")}>
        <button type="button" aria-pressed={scope === "public"} onClick={() => updateUrl({visibility: "", collection: ""})}>{t("公开")}</button>
        {user && <button type="button" aria-pressed={scope === "mine"} onClick={() => updateUrl({visibility: "mine", collection: ""})}>{t("本人")}</button>}
      </div>
      {!id && scope === "mine" && <button type="button" onClick={() => {setForm({...emptyForm}); setFormPreview(false);}}>{t("新建集合")}</button>}
    </div>
    {!id && <>
      {listLoading && <p role="status">{t("正在读取集合…")}</p>}
      {list.length ? <div className="collection-list">{list.map(item => <button type="button" key={item.id} onClick={() => updateUrl({collection: String(item.id)})}>
        {item.cover && <img src={item.cover} alt="" loading="lazy" />}
        <strong>{item.name}</strong><span>{tf("{0} 张可见图片", item.visibleCount)}</span>
        <small>{item.visibility === "public" ? t("公开") : t("私密")}</small>
      </button>)}</div> : !error && !listLoading && <p role="status">{t("此范围暂无集合。")}</p>}
      {listNext && <button type="button" disabled={busy} onClick={async () => {
        setBusy(true); setError("");
        try { const page = await api<{items: Collection[]; next: number | null}>(`/collections?scope=${scope}&limit=30&after=${listNext}`);
          setList(current => [...current, ...page.items]); setListNext(page.next); }
        catch (reason) { setError((reason as Error).message); } finally { setBusy(false); }
      }}>{t("加载更多集合")}</button>}
    </>}
    {id && detailLoading && <p role="status">{t("正在读取集合…")}</p>}
    {id && selected && <>
      <p>{selected.description}</p>
      <p>{tf("{0} 张可见图片 · {1}", selected.visibleCount, selected.visibility === "public" ? t("公开") : t("私密"))}</p>
      {selected.canEdit && <div className="actions">
        <button type="button" onClick={() => {setForm({name: selected.name, description: selected.description, categoryId: selected.categoryId, visibility: selected.visibility}); setFormPreview(false);}}>{t("编辑集合")}</button>
        <button type="button" onClick={() => setDeletePreview(true)}>{t("预览删除集合")}</button>
      </div>}
      {deletePreview && <div className="collection-confirm"><p>{tf("确认删除「{0}」及其 {1} 个集合引用？图片与原图不会删除。", selected.name, selected.visibleCount)}</p>
        <button type="button" className="primary" disabled={busy || formConflict} onClick={() => void apply(async () => {
          await api(`/collections/${id}`, "DELETE", {version: selected.version, confirm: true}); setDeletePreview(false); updateUrl({collection: ""});
        }, t("集合已删除，图片仍在原相册。"))}>{t("确认删除集合")}</button>
        <button type="button" onClick={() => setDeletePreview(false)}>{t("取消")}</button></div>}
      <div className="collection-members">{members.map(item => <article key={item.media.id}>
        <button type="button" onClick={() => {
          const target = new URLSearchParams(queryString); target.set("photo", String(item.media.id));
          if (selected.canEdit) target.set("visibility", "mine"); navigate(target.toString());
        }}>{item.media.thumbnail && <img src={item.media.thumbnail} alt="" loading="lazy" />}<span>{photoTitle(item.media)}</span></button>
        {selected.canEdit && <button type="button" onClick={() => setRemoveId(item.media.id)}>{t("移出集合")}</button>}
      </article>)}</div>
      {memberNext && <button type="button" disabled={busy} onClick={async () => {
        setBusy(true); setError("");
        try { const page = await api<{items: Member[]; next: number | null}>(`/collections/${id}/media?scope=${scope}&limit=48&after=${memberNext}`);
          setMembers(current => [...current, ...page.items]); setOrderDraft(current => [...current, ...page.items.map(item => item.media.id)]); setMemberNext(page.next); }
        catch (reason) { setError((reason as Error).message); } finally { setBusy(false); }
      }}>{t("加载更多成员")}</button>}
      {removeId !== null && <div className="collection-confirm"><p>{tf("确认把图片 {0} 移出集合？原相册中的图片不受影响。", removeId)}</p>
        <button type="button" className="primary" disabled={busy || formConflict} onClick={() => void apply(async () => {
          await api(`/collections/${id}/media/${removeId}`, "DELETE", {version: selected.version, confirm: true}); setRemoveId(null);
        }, t("图片已移出集合。"))}>{t("确认移出")}</button><button type="button" onClick={() => setRemoveId(null)}>{t("取消")}</button></div>}
      {selected.canEdit && <div className="collection-manage">
        <h2>{t("加入本人图片")}</h2>
        <p className="hint">{t("填写作品 ID 后先读取本人有权管理的图片，再确认加入。")}</p>
        <label>{t("图片 ID")}<input inputMode="numeric" value={addId} onChange={event => {setAddId(event.target.value); setAddPreview(null);}} /></label>
        <label>{t("插入位置")}<select value={addAfter ?? "first"} onChange={event => setAddAfter(event.target.value === "first" ? null : Number(event.target.value))}>
          <option value="first">{t("放在最前")}</option>{members.map(item => <option key={item.media.id} value={item.media.id}>{tf("放在 {0} 后", photoTitle(item.media))}</option>)}
        </select></label>
        <button type="button" disabled={busy || !/^\d+$/.test(addId) || !!memberNext} onClick={async () => {
          setBusy(true); setError(""); setAddPreview(null);
          try { setAddPreview(await api<MediaDetails>(`/media/${Number(addId)}/details?scope=mine`)); }
          catch (reason) { setError((reason as Error).message); } finally { setBusy(false); }
        }}>{t("预览加入")}</button>
        {memberNext && <p className="hint">{t("请先载入所有成员，再选择准确插入位置。")}</p>}
        {addPreview && <div className="collection-confirm"><p>{tf("确认把「{0}」加入「{1}」？", addPreview.displayTitle || addPreview.name, selected.name)}</p>
          <button type="button" className="primary" disabled={busy || formConflict} onClick={() => void apply(async () => {
            await api(`/collections/${id}/media`, "POST", {mediaId: addPreview.id, afterMediaId: addAfter, version: selected.version, confirm: true});
            setAddPreview(null); setAddId("");
          }, t("图片已加入集合。"))}>{t("确认加入")}</button><button type="button" onClick={() => setAddPreview(null)}>{t("取消")}</button></div>}
        <h2>{t("调整完整顺序")}</h2>
        {memberNext ? <p className="hint">{t("载入全部成员后才可重排。")}</p> : <>
          <ol className="collection-order">{orderDraft.map((memberId, index) => <li key={memberId}>
            <span>{photoTitle(members.find(item => item.media.id === memberId)!.media)}</span>
            <button type="button" disabled={index === 0} onClick={() => move(index, -1)}>{t("上移")}</button>
            <button type="button" disabled={index === orderDraft.length - 1} onClick={() => move(index, 1)}>{t("下移")}</button>
          </li>)}</ol>
          <button type="button" disabled={busy || orderDraft.every((memberId, index) => memberId === members[index]?.media.id)} onClick={() => setOrderPreview(true)}>{t("预览新顺序")}</button>
          {orderPreview && <div className="collection-confirm"><p>{t("确认以此完整顺序保存集合成员：")}{orderDraft.join(" → ")}</p>
            <button type="button" className="primary" disabled={busy || formConflict} onClick={() => void apply(async () => {
              await api(`/collections/${id}/order`, "PUT", {version: selected.version, mediaIds: orderDraft, confirm: true}); setOrderPreview(false);
            }, t("集合顺序已保存。"))}>{t("确认重排")}</button><button type="button" onClick={() => setOrderPreview(false)}>{t("取消")}</button></div>}
        </>}
      </div>}
    </>}
    {form && <div className="collection-form"><h2>{id ? t("编辑集合") : t("新建集合")}</h2>
      <label>{t("集合名称")}<input maxLength={120} value={form.name} onChange={event => {setForm({...form, name: event.target.value}); setFormPreview(false);}} /></label>
      <label>{t("说明")}<textarea maxLength={2000} value={form.description} onChange={event => {setForm({...form, description: event.target.value}); setFormPreview(false);}} /></label>
      <label>{t("分类")}<select value={form.categoryId ?? ""} onChange={event => {setForm({...form, categoryId: Number(event.target.value) || null}); setFormPreview(false);}}>
        <option value="">{t("系统默认")}</option>{categories.map(category => <option key={category.id} value={category.id}>{category.name}</option>)}
      </select></label>
      <label>{t("可见范围")}<select value={form.visibility} onChange={event => {setForm({...form, visibility: event.target.value as FormValues["visibility"]}); setFormPreview(false);}}>
        <option value="private">{t("私密")}</option><option value="public">{t("公开")}</option>
      </select></label>
      <div className="actions"><button type="button" disabled={busy || formConflict || !form.name.trim()} onClick={() => setFormPreview(true)}>{t("预览集合变更")}</button>
        <button type="button" onClick={() => {setForm(null); setFormPreview(false);}}>{t("取消")}</button></div>
      {formPreview && <div className="collection-confirm"><p>{id && selected ? tf("当前：{0} · {1}；", selected.name, selected.visibility === "public" ? t("公开") : t("私密")) : t("新集合；")}
        {tf("提交：{0} · {1} · 分类 ID {2}。", form.name, form.visibility === "public" ? t("公开") : t("私密"), form.categoryId || t("系统默认"))}</p>
        {id && selected && <p>{tf("当前分类 ID：{0}；说明：{1}", selected.categoryId, selected.description || t("（空）"))}</p>}
        <p>{tf("待提交说明：{0}", form.description || t("（空）"))}</p>
        {form.visibility === "public" && <p className="hint">{t("公开浏览会按原相册权限重新筛选成员；私密原图不会随集合公开。")}</p>}
        <button type="button" className="primary" disabled={busy || formConflict} onClick={() => void apply(async () => {
          const result = await api<Collection>(id ? `/collections/${id}` : "/collections", id ? "PATCH" : "POST",
            {...form, ...(id && selected ? {version: selected.version} : {}), confirm: true});
          setForm(null); setFormPreview(false);
          if (!id) updateUrl({collection: String(result.id)});
        }, t("集合已保存。"))}>{t("确认保存")}</button><button type="button" onClick={() => setFormPreview(false)}>{t("取消")}</button></div>}
    </div>}
  </section>;
}
