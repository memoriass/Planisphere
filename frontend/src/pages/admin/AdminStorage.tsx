import { t, tf } from "../../locales/i18n";
import { useEffect, useState } from "react";
import { api, ApiError, formatBytes, type StorageLocation, type StorageSettings } from "../../services/api";
import { formatSiteDate, useBranding } from "../../app/branding";
import { AdminStorageLocationEditor } from "./AdminStorageLocationEditor";
import { AdminStorageMigration } from "./AdminStorageMigration";

type NewLocation = {
  name: string; endpointUrl: string; region: string; bucket: string; prefix: string;
  accessKey: string; secretKey: string; description: string; capacityBytes: number | null;
};
const emptyLocation: NewLocation = {
  name: "", endpointUrl: "", region: "", bucket: "", prefix: "", accessKey: "", secretKey: "",
  description: "", capacityBytes: null,
};

export function AdminStorage({ dirtyChanged, changed }: { dirtyChanged: (dirty: boolean) => void; changed?: () => void }) {
  const branding = useBranding();
  const [saved, setSaved] = useState<StorageSettings | null>(null);
  const [defaultId, setDefaultId] = useState<number | null>(null);
  const [location, setLocation] = useState<NewLocation>(emptyLocation);
  const [editing, setEditing] = useState<StorageLocation | null>(null);
  const [editorDirty, setEditorDirty] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [createError, setCreateError] = useState("");
  const [createSuccess, setCreateSuccess] = useState("");
  const [testErrors, setTestErrors] = useState<Record<number, string>>({});
  const [testingId, setTestingId] = useState<number | null>(null);
  const [busy, setBusy] = useState(false);
  const [createBusy, setCreateBusy] = useState(false);
  const [conflict, setConflict] = useState(false);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    let active = true;
    api<StorageSettings>("/admin/storage")
      .then(result => { if (active) { setSaved(result); setDefaultId(result.defaultLocationId); setConflict(false); setError(""); } })
      .catch(reason => { if (active) setError((reason as Error).message); });
    return () => { active = false; };
  }, [revision]);
  const policyDirty = saved !== null && defaultId !== saved.defaultLocationId;
  const createDirty = Object.values(location).some(value => value !== "" && value !== null);
  useEffect(() => { dirtyChanged(policyDirty || createDirty || editorDirty); }, [policyDirty, createDirty, editorDirty, dirtyChanged]);
  const updateLocation = (patch: Partial<NewLocation>) => setLocation(current => ({ ...current, ...patch }));
  if (!saved) return error ? <p role="alert" className="error">{t("存储位置尚未可读：")}{error}
    <button type="button" onClick={() => setRevision(value => value + 1)}>{t("重试")}</button></p>
    : <p role="status">{t("正在加载存储位置…")}</p>;
  const available = saved.locations.filter(item => item.enabled && (item.kind === "local" || item.lastTestedAt));
  return <div className="admin-tab-pane admin-form">
    <p className="hint">{t("新上传会使用站点默认位置；变更后不会搬移已有图片。远程存储需先通过读写测试，才能设为默认。")}</p>
    <form className="admin-form" onSubmit={async event => {
      event.preventDefault();
      if (defaultId === null || !window.confirm(t("变更新上传的默认存储位置？已有图片不会搬移。"))) return;
      setBusy(true); setError(""); setSuccess("");
      try {
        const result = await api<StorageSettings>("/admin/storage", "PATCH", {
          version: saved.version, defaultLocationId: defaultId,
        });
        setSaved(result); setDefaultId(result.defaultLocationId); setConflict(false);
        setSuccess(t("新上传的默认存储位置已更新。")); changed?.();
      } catch (reason) {
        setError((reason as Error).message);
        if (reason instanceof ApiError && reason.status === 409) setConflict(true);
      } finally { setBusy(false); }
    }}>
      <h2 className="admin-form-subtitle">{t("新上传默认位置")}</h2>
      {error && <p role="alert" className="error">{error}</p>}
      {success && <p role="status" className="success-banner">{success}</p>}
      {conflict && <button type="button" onClick={() => { if (window.confirm(t("舍弃当前修改并重新读取存储分配？"))) setRevision(value => value + 1); }}>{t("重新加载最新设置")}</button>}
      <label>{t("默认存储位置")}<select value={defaultId ?? ""} disabled={busy || conflict}
        onChange={event => setDefaultId(Number(event.target.value))}>
        {available.map(item => <option key={item.id} value={item.id}>{item.name}（{item.kind === "local" ? t("本机") : "S3"}）</option>)}
      </select></label>
      <p className="hint">{t("更改默认位置只影响之后上传的图片，已有图片仍留在原位置。")}</p>
      <div className="actions"><button type="submit" className="primary" disabled={!policyDirty || busy || conflict}>{busy ? t("保存中…") : t("保存默认位置")}</button></div>
    </form>
    <h2 className="admin-form-subtitle">{t("已建立的存储位置")}</h2>
    <div className="admin-table-container"><table className="admin-table"><thead><tr>
      <th>{t("位置")}</th><th>{t("类型与目标")}</th><th>{t("用量／容量")}</th><th>{t("连接状态")}</th><th>{t("操作")}</th>
    </tr></thead><tbody>{saved.locations.map(item => <tr key={item.id}>
      <td><strong>{item.name}</strong>{item.id === saved.defaultLocationId ? t(" · 站点默认") : ""}</td>
      <td>{item.kind === "local" ? t("本机") : <>{item.endpointUrl}<br />{item.bucket}{item.prefix ? ` / ${item.prefix}` : ""} · {item.region}</>}</td>
      <td>{item.mediaCount}{t("张 ·")}{formatBytes(item.usedBytes)} / {item.capacityBytes === null ? t("不限") : formatBytes(item.capacityBytes)}</td>
      <td>{!item.enabled ? t("已停用") : item.kind === "local" ? t("本机可用") : item.lastTestedAt
        ? tf("已测通：{0}", formatSiteDate(item.lastTestedAt, branding, { dateStyle: "medium", timeStyle: "short" })) : t("尚未测试")}</td>
      <td><button type="button" onClick={() => {
        if (editorDirty && !window.confirm(t("舍弃当前未保存的位置修改？"))) return;
        setEditing(item);
      }}>{t("编辑")}</button>{item.kind === "s3" && <button type="button" disabled={testingId !== null} onClick={async () => {
        if (!window.confirm(tf("检查「{0}」的存储桶，并写入、读取和删除测试文件？", item.name))) return;
        setTestingId(item.id); setTestErrors(current => ({ ...current, [item.id]: "" }));
        try {
          const tested = await api<StorageLocation>(`/admin/storage/locations/${item.id}/test`, "POST", {});
          setSaved(current => current ? { ...current,
            locations: current.locations.map(existing => existing.id === tested.id ? tested : existing) } : current);
          if (editing?.id === tested.id) setEditing(tested);
          changed?.();
        } catch (reason) { setTestErrors(current => ({ ...current, [item.id]: (reason as Error).message })); }
        finally { setTestingId(null); }
      }}>{testingId === item.id ? t("测试中…") : t("测试连接")}</button>}
        {testErrors[item.id] && <p role="alert" className="error">{testErrors[item.id]}</p>}</td>
    </tr>)}</tbody></table></div>
    {editing && <AdminStorageLocationEditor location={editing} close={() => { setEditing(null); setEditorDirty(false); }}
      dirtyChanged={setEditorDirty} saved={updated => {
        setEditing(updated);
        setSaved(current => current ? { ...current,
          locations: current.locations.map(item => item.id === updated.id ? updated : item) } : current);
        changed?.();
      }} deleted={id => {
        setEditing(null); setEditorDirty(false);
        setSaved(current => current ? { ...current, locations: current.locations.filter(item => item.id !== id) } : current);
        changed?.();
      }} />}
    <form className="admin-form" onSubmit={async event => {
      event.preventDefault();
      if (!window.confirm(tf("建立 S3 存储位置「{0}」？建立后仍须测通才能用于新上传。", location.name))) return;
      setCreateBusy(true); setCreateError(""); setCreateSuccess("");
      try {
        const created = await api<StorageLocation>("/admin/storage/locations", "POST", location);
        setLocation(emptyLocation);
        setSaved(current => current ? { ...current, locations: [...current.locations, created] } : current);
        setCreateSuccess(t("S3 位置已建立。请执行连接测试。")); changed?.();
      } catch (reason) { setCreateError((reason as Error).message); }
      finally { setCreateBusy(false); }
    }}>
      <h2 className="admin-form-subtitle">{t("新增 S3 兼容位置")}</h2>
      <p className="hint">{t("请从存储服务商取得服务地址、区域、存储桶和访问密钥。密钥保存后不回显；建立位置后还须测试连接，已有图片不会自动搬移。")}</p>
      {createError && <p role="alert" className="error">{createError}</p>}
      {createSuccess && <p role="status" className="success-banner">{createSuccess}</p>}
      <fieldset className="admin-fields" disabled={createBusy}>
        <div className="homepage-action-fields">
          <label>{t("位置名称")}<input required maxLength={120} value={location.name} onChange={event => updateLocation({ name: event.target.value })} /></label>
          <label>{t("说明")}<input maxLength={500} value={location.description} onChange={event => updateLocation({ description: event.target.value })} /></label>
          <label>{t("容量上限（GiB，留空不限）")}<input type="number" min={0} max={8388607} step="any"
            value={location.capacityBytes === null ? "" : location.capacityBytes / 1024 ** 3}
            onChange={event => updateLocation({ capacityBytes: event.target.value === "" ? null : Math.round(Number(event.target.value) * 1024 ** 3) })} /></label>
          <label>{t("服务地址（Endpoint URL）")}<input type="url" required maxLength={2048} placeholder="https://s3.example.com" value={location.endpointUrl}
            onChange={event => updateLocation({ endpointUrl: event.target.value })} /></label>
          <label>{t("区域（Region）")}<input required maxLength={64} value={location.region} onChange={event => updateLocation({ region: event.target.value })} /></label>
          <label>{t("存储桶（Bucket）")}<input required maxLength={63} value={location.bucket} onChange={event => updateLocation({ bucket: event.target.value })} /></label>
          <label>{t("文件路径前缀（可留空）")}<input maxLength={255} value={location.prefix} onChange={event => updateLocation({ prefix: event.target.value })} /></label>
          <label>{t("访问密钥 ID（Access key）")}<input required maxLength={255} autoComplete="off" value={location.accessKey}
            onChange={event => updateLocation({ accessKey: event.target.value })} /></label>
          <label>{t("访问密钥密码（Secret key）")}<input type="password" required maxLength={500} autoComplete="new-password" value={location.secretKey}
            onChange={event => updateLocation({ secretKey: event.target.value })} /></label>
        </div>
        <div className="actions"><button className="primary" type="submit">{createBusy ? t("建立中…") : t("建立存储位置")}</button></div>
      </fieldset>
    </form>
    <AdminStorageMigration locations={saved.locations} />
  </div>;
}
