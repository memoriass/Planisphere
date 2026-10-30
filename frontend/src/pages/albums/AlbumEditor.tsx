import { t, tf } from "../../locales/i18n";
import { useEffect, useState } from "react";
import { ChevronRight, Folder, CornerLeftUp } from "lucide-react";
import { api, albumsUrl, type Album, type AlbumPage } from "../../services/api";
import { Modal } from "../../components/Modal";

export function AlbumEditor({
  album,
  parent,
  defaultVisibility = "private",
  parentVisibility = "private",
  ancestorPrivate = false,
  close,
  saved,
}: {
  album?: Album;
  parent: number | null;
  defaultVisibility?: "private" | "public";
  parentVisibility?: "private" | "public";
  ancestorPrivate?: boolean;
  close: () => void;
  saved: (album?: Album) => void;
}) {
  const [name, setName] = useState(album?.name ?? "");
  const [visibility, setVisibility] = useState(album?.visibility ?? (parent === null ? defaultVisibility : parentVisibility));
  const [visibilityTouched, setVisibilityTouched] = useState(false);
  const [applyToDescendants, setApplyToDescendants] = useState(false);
  const [target, setTarget] = useState<number | null>(
    album ? album.parentId : parent,
  );
  const [picker, setPicker] = useState(false);
  const [page, setPage] = useState<AlbumPage | null>(null);
  const [after, setAfter] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (album) return;
    if (target === null) {
      if (!visibilityTouched) setVisibility(defaultVisibility);
    } else if (target === parent && !page) setVisibility(parentVisibility);
    else if (page?.path.at(-1)?.id === target) {
      setVisibility(page.path.at(-1)?.visibility === "public" ? "public" : "private");
    }
  }, [album, defaultVisibility, parent, parentVisibility, page, target, visibilityTouched]);

  useEffect(() => {
    let active = true;
    if (picker) {
      api<AlbumPage>(albumsUrl(target, "mine", after))
        .then((p) => {
          if (active) setPage(p);
        })
        .catch((e) => {
          if (active) setError(e.message);
        });
    }
    return () => {
      active = false;
    };
  }, [picker, target, after]);

  function choose(id: number | null) {
    setTarget(id);
    setAfter(null);
    setPage(null);
    if (!album) setVisibilityTouched(false);
  }

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");
    try {
      const includeVisibility = album
        ? visibility !== album.visibility || applyToDescendants
        : target === null && visibilityTouched;
      const res = await api<Album>(
        album ? `/albums/${album.id}` : "/albums",
        album ? "PATCH" : "POST",
        { name, parentId: target, version: album?.version,
          ...(includeVisibility ? { visibility } : {}),
          ...(album && applyToDescendants && visibility === album.visibility
            ? { applyVisibilityToDescendants: true } : {}),
        },
      );
      saved(res);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  const title = album
    ? t("编辑相册")
    : target !== null
      ? t("新增子相册")
      : t("建立相册");
  const newChild = !album && target !== null;
  const cascadesVisibility = !!album && (visibility !== album.visibility || applyToDescendants);
  const initialTarget = album ? album.parentId : parent;
  const privateAncestor = target === initialTarget && !page
    ? ancestorPrivate
    : page?.path.some((item) => item.visibility === "private") ?? false;

  return (
    <Modal
      title={title}
      description={t("每一层都可以同时包含图片与子相册。")}
      close={close}
    >
      <form onSubmit={submit}>
        <label>{t("相册名称")}<input
            autoFocus
            value={name}
            maxLength={120}
            required
            onChange={(e) => setName(e.target.value)}
            placeholder={t("例如：角色立绘")}
          />
        </label>
        <label>{t("可见范围")}<select
            value={visibility}
            disabled={newChild}
            onChange={(e) => {
              setVisibility(e.target.value);
              setVisibilityTouched(true);
              if (album) setApplyToDescendants(true);
            }}
          >
            <option value="private">{t("私密 · 仅自己可见")}</option>
            <option value="public">{t("公开 · 上层也公开时访客可浏览")}</option>
          </select>
        </label>
        {album && visibility === album.visibility && <label className="admin-checkbox-label">
          <input type="checkbox" checked={applyToDescendants}
            onChange={(e) => setApplyToDescendants(e.target.checked)} />{t("将此可见范围应用到子相册")}</label>}
        <p className="hint">
          {newChild
            ? t("新子相册沿用父相册的可见范围。建立后可编辑这个子相册及其分支。")
            : album
              ? cascadesVisibility
                ? tf("保存后，此相册及所有子相册会一起改为{0}；同级相册不变。", visibility === "public" ? t("公开") : t("私密"))
                : t("仅改名称或移动位置不会重写子相册的可见范围；选择新的可见范围，或勾选应用到子相册，才会同步此分支。")
              : t("新相册建立在根目录；可见范围仅作用于这个相册。")}
        </p>
        {privateAncestor && visibility === "public" && <p className="hint">{t("上层相册仍为私密，访客暂时无法浏览此相册；如需公开，还要单独调整上层相册。")}</p>}

        <button
          type="button"
          className="secondary"
          onClick={() => setPicker(!picker)}
        >
          <Folder size={16} />
          {picker ? t("收起位置选择") : t("选择父相册／移动位置")}
        </button>

        {picker && (
          <div className="picker">
            <div className="picker-path">
              <span>{t("目标位置：根目录")}{page?.path.map((p) => " / " + p.name).join("")}
              </span>
              <div className="picker-path-actions">
                {target !== null && (
                  <>
                    <button
                      type="button"
                      className="picker-btn-small"
                      onClick={() => choose(null)}
                      title={t("设为根目录")}
                    >{t("设为根目录")}</button>
                    <button
                      type="button"
                      className="picker-btn-small"
                      aria-label={t("返回父层")}
                      onClick={() => choose(page?.path.at(-1)?.parent_id ?? null)}
                      title={t("返回父层")}
                    >
                      <CornerLeftUp size={14} />{t("上一层")}</button>
                  </>
                )}
              </div>
            </div>
            {page?.items
              .filter((a) => a.id !== album?.id)
              .map((a) => (
                <button
                  className="picker-row"
                  type="button"
                  key={a.id}
                  onClick={() => choose(a.id)}
                >
                  <Folder size={15} />
                  <span>{a.name}</span>
                  <ChevronRight size={15} />
                </button>
              ))}
            {page && !page.items.length && (
              <p className="hint">{t("此层没有其他子相册。")}</p>
            )}
            {page?.next && (
              <button
                type="button"
                className="picker-btn-small"
                onClick={() => setAfter(page.next)}
              >{t("下一页相册")}</button>
            )}
            {after && (
              <button
                type="button"
                className="picker-btn-small"
                onClick={() => setAfter(null)}
              >{t("回第一页")}</button>
            )}
            <p className="hint">{t("单击子相册可深入选取；保存后相册将放入当前目标位置。")}</p>
          </div>
        )}

        {error && (
          <p role="alert" className="error">
            {error}
          </p>
        )}

        <div className="actions">
          <button type="button" onClick={close}>{t("取消")}</button>
          <button className="primary" disabled={busy || !name.trim()}>
            {busy ? t("保存中…") : album
              ? target !== album.parentId ? t("保存并移动") : t("保存相册")
              : newChild ? t("建立子相册") : t("建立相册")}
          </button>
        </div>
      </form>
    </Modal>
  );
}
