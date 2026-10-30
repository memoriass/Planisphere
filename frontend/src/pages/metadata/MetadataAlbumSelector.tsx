import { t, tf } from "../../locales/i18n";
import { useEffect, useState } from "react";
import { api, albumsUrl, type AlbumPage } from "../../services/api";
import { UploadAlbumPicker } from "../upload/UploadAlbumPicker";
import type { MetadataAlbumScope } from "../../services/metadata-api";

type AlbumPath = {label: string; ancestors: number[]; valid: boolean};

export function MetadataAlbumSelector({ albums, change, readOnly = false, onReady, purpose = "metadata" }: {
  albums: MetadataAlbumScope[];
  change?: (albums: MetadataAlbumScope[]) => void;
  readOnly?: boolean;
  onReady?: (ready: boolean) => void;
  purpose?: "metadata" | "local-tags";
}) {
  const [paths, setPaths] = useState<Record<number, AlbumPath>>({});
  const [picker, setPicker] = useState(false);
  useEffect(() => {
    let active = true;
    onReady?.(false);
    Promise.all(albums.map(async ({albumId: id}) => {
      try {
        const page = await api<AlbumPage>(albumsUrl(id, "mine"));
        return [id, {label: page.path.map(part => part.name).join(" / "),
          ancestors: page.path.map(part => part.id), valid: page.canEdit}] as const;
      } catch {
        return [id, {label: t("无法确认的相册"), ancestors: [], valid: false}] as const;
      }
    })).then(items => { if (active) { setPaths(Object.fromEntries(items)); onReady?.(items.length > 0 && items.every(([, path]) => path.valid)); } });
    return () => { active = false; };
  }, [albums.map(item => item.albumId).join(",")]);

  const overlapping = albums.some(({albumId}) => paths[albumId]?.ancestors.some(parent =>
    parent !== albumId && albums.some(item => item.albumId === parent && item.includeDescendants)));
  return <div className="metadata-album-selector">
    {!albums.length && <p className="hint">{t("尚未选择相册。")}</p>}
    {!!albums.length && <ul>{albums.map(({albumId, includeDescendants}, index) => <li key={albumId}>
      <span>{paths[albumId]?.label || t("正在读取相册路径…")}{paths[albumId] && !paths[albumId].valid && tf("（第 {0} 项不可用）", index + 1)}</span>
      {readOnly ? <small>{includeDescendants ? t("含子相册") : t("仅此相册")}</small>
        : <><label><input type="checkbox" checked={includeDescendants} onChange={event => change?.(albums.map(item =>
          item.albumId === albumId ? {...item, includeDescendants: event.target.checked} : item))} />{t("包含此相册的子相册")}</label>
          <button type="button" onClick={() => change?.(albums.filter(item => item.albumId !== albumId))} aria-label={tf("移除第 {0} 个相册", index + 1)}>{t("移除")}</button></>}
    </li>)}</ul>}
    {!!albums.length && <p className="hint">{tf("已选 {0} 本相册；{1}同一图片只处理一次，未选的同级分支不处理。",
      albums.length, overlapping ? t("父子范围有重叠，") : "")}</p>}
    {!readOnly && <button type="button" disabled={albums.length >= 50} onClick={() => setPicker(true)}>{t("添加本人相册")}{albums.length >= 50 ? t("（已达 50 本上限）") : ""}</button>}
    {!readOnly && picker && <UploadAlbumPicker allowCreate={false} title={purpose === "local-tags" ? t("添加打标相册") : t("添加自动处理相册")}
      description={t("逐层打开本人相册，可重复添加不同分支；已选相册在策略页移除。")} close={() => setPicker(false)}
      choose={id => { if (!albums.some(item => item.albumId === id)) change?.([...albums, {albumId: id, includeDescendants: false}]); setPicker(false); }} />}
  </div>;
}
