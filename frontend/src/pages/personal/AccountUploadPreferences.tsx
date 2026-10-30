import { t, tf } from "../../locales/i18n";
import { useEffect, useState } from "react";
import { Folder } from "lucide-react";
import { api, ApiError, albumsUrl, type AlbumPage, type UploadPreferences, type UploadPreferencesValues } from "../../services/api";
import { UploadAlbumPicker } from "../upload/UploadAlbumPicker";

export function AccountUploadPreferences({ preferences, loadError, saved, dirtyChanged }: {
  preferences: UploadPreferences | null; loadError: string;
  saved: (value: UploadPreferences) => void; dirtyChanged: (dirty: boolean) => void;
}) {
  const [draft, setDraft] = useState<UploadPreferencesValues | null>(null);
  const [albumPath, setAlbumPath] = useState("");
  const [picker, setPicker] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [busy, setBusy] = useState(false);
  const [conflict, setConflict] = useState(false);
  useEffect(() => { if (preferences) { setDraft(preferences.values); setConflict(false); } }, [preferences]);
  useEffect(() => {
    let active = true;
    const id = draft?.defaultAlbumId;
    if (!id) { setAlbumPath(""); return; }
    api<AlbumPage>(albumsUrl(id, "mine", null)).then(page => {
      if (active) setAlbumPath(page.path.map(album => album.name).join(" / "));
    }).catch(() => { if (active) setAlbumPath(""); });
    return () => { active = false; };
  }, [draft?.defaultAlbumId]);
  const dirty = !!preferences && !!draft && JSON.stringify(preferences.values) !== JSON.stringify(draft);
  useEffect(() => { dirtyChanged(dirty); }, [dirty, dirtyChanged]);
  if (!preferences || !draft) return <section className="account-section account-upload-preferences" aria-label={t("个人上传偏好")}>
    <h3 className="account-section-title">{t("个人上传偏好")}</h3>
    {loadError ? <p role="alert" className="error">{t("偏好读取失败：")}{loadError}</p> : <p role="status">{t("正在加载上传偏好…")}</p>}
  </section>;
  const update = (patch: Partial<UploadPreferencesValues>) => setDraft(current => current ? { ...current, ...patch } : current);
  const invalidAlbum = preferences.invalidFields.includes("defaultAlbumId");
  const invalidLocation = preferences.invalidFields.includes("defaultStorageLocationId");
  const effectiveLocation = preferences.availableStorageLocations.find(item => item.id === preferences.effective.defaultStorageLocationId)?.name
    || tf("位置 {0}", preferences.effective.defaultStorageLocationId);
  return <section className="account-section account-upload-preferences" aria-label={t("个人上传偏好")}>
    <h3 className="account-section-title">{t("个人上传偏好")}</h3>
    <p className="hint">{t("偏好只影响新相册与新上传。明确选择的相册优先；旧图片不搬移，私密父相册仍保持私密。")}</p>
    {invalidAlbum && <p role="alert" className="error">{t("原先默认相册已失效；上传页会要求重新选择相册。")}</p>}
    {invalidLocation && <p role="alert" className="error">{t("原先保存位置已不在可用范围；新上传将使用当前有效位置「")}{effectiveLocation}{t("」。请改选或清除偏好。")}</p>}
    <form className="admin-form" onSubmit={async event => {
      event.preventDefault(); setBusy(true); setError(""); setSuccess("");
      try {
        const result = await api<UploadPreferences>("/me/upload-preferences", "PATCH", {
          version: preferences.version, values: draft,
        });
        saved(result); setDraft(result.values); setConflict(false); setSuccess(t("个人上传偏好已保存。"));
      } catch (reason) {
        setError((reason as Error).message);
        if (reason instanceof ApiError && reason.status === 409) setConflict(true);
      } finally { setBusy(false); }
    }}>
      {error && <p role="alert" className="error">{error}</p>}
      {success && <p role="status" className="success-banner">{success}</p>}
      {conflict && <button type="button" onClick={async () => {
        if (!window.confirm(t("舍弃当前修改并重读个人偏好？"))) return;
        try { saved(await api<UploadPreferences>("/me/upload-preferences")); setError(""); }
        catch (reason) { setError((reason as Error).message); }
      }}>{t("重新加载最新偏好")}</button>}
      <fieldset className="admin-fields" disabled={busy || conflict}>
        <div className="upload-preference-album"><label>{t("默认嵌套相册")}<span className="hint">{draft.defaultAlbumId ? albumPath || tf("相册 {0}", draft.defaultAlbumId) : t("未设置；上传时选择相册")}</span>
        </label><div className="actions"><button type="button" onClick={() => setPicker(true)}><Folder size={15} />{t("选择相册")}</button>
          {draft.defaultAlbumId !== null && <button type="button" onClick={() => update({ defaultAlbumId: null })}>{t("清除")}</button>}</div></div>
        <div className="homepage-action-fields">
          <label>{t("新相册默认可见性")}<select value={draft.defaultVisibility ?? ""} onChange={event => update({
            defaultVisibility: event.target.value ? event.target.value as "private" | "public" : null,
          })}><option value="">{t("继承站点")}</option><option value="private">{t("私密")}</option><option value="public">{t("公开")}</option></select></label>
          <label>{t("贴上图片后")}<select value={draft.pasteMode} onChange={event => update({ pasteMode: event.target.value as "wait" | "direct" })}>
            <option value="wait">{t("加入预览，等待确认")}</option><option value="direct">{t("直接上传至默认相册")}</option></select></label>
        </div>
        <label className="admin-checkbox-label"><input type="checkbox" checked={draft.clearPreviewAfterUpload}
          onChange={event => update({ clearPreviewAfterUpload: event.target.checked })} />{t("成功上传后自动清除已完成预览")}</label>
        <label>{t("默认存储位置")}<select value={draft.defaultStorageLocationId ?? ""}
          onChange={event => update({ defaultStorageLocationId: event.target.value ? Number(event.target.value) : null })}>
          <option value="">{t("沿用角色组／站点默认")}</option>
          {preferences.availableStorageLocations.map(item => <option key={item.id} value={item.id}>{item.name} ({item.kind === "local" ? t("本机") : "S3"})</option>)}
          {draft.defaultStorageLocationId !== null && !preferences.availableStorageLocations.some(item => item.id === draft.defaultStorageLocationId) &&
            <option value={draft.defaultStorageLocationId}>{t("原设置位置")}{draft.defaultStorageLocationId}{invalidLocation ? t("（已失效）") : ""}</option>}
        </select></label>
        <p className="hint">{tf("当前有效：{0} · 存储位置 {1} · {2}。",
          preferences.effective.defaultAlbumId ? tf("相册 {0}", preferences.effective.defaultAlbumId) : t("未指定相册"),
          effectiveLocation, preferences.effective.defaultVisibility === "public" ? t("公开") : t("私密"))}</p>
        <div className="actions"><button className="primary" type="submit" disabled={!dirty || busy || conflict}>{t("保存个人偏好")}</button></div>
      </fieldset>
    </form>
    {picker && <UploadAlbumPicker close={() => setPicker(false)} choose={id => { update({ defaultAlbumId: id }); setPicker(false); }}
      create={() => setPicker(false)} allowCreate={false} />}
  </section>;
}
