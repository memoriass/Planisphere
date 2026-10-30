import { t, tf } from "../../locales/i18n";
import { useEffect, useState } from "react";
import { api, ApiError, formatBytes, type StorageLocation, type StorageLocationImpact } from "../../services/api";

type Values = { name: string; description: string; capacityBytes: number | null; enabled: boolean;
  endpointUrl?: string; region?: string; bucket?: string; prefix?: string; accessKey?: string };
const gib = 1024 ** 3;
function valuesOf(location: StorageLocation): Values {
  const basic = { name: location.name, description: location.description,
    capacityBytes: location.capacityBytes, enabled: location.enabled };
  return location.kind === "local" ? basic : { ...basic, endpointUrl: location.endpointUrl || "",
    region: location.region || "", bucket: location.bucket || "", prefix: location.prefix || "",
    accessKey: location.accessKey || "" };
}

export function AdminStorageLocationEditor({ location, close, saved, deleted, dirtyChanged }: {
  location: StorageLocation; close: () => void; saved: (value: StorageLocation) => void;
  deleted: (id: number) => void; dirtyChanged: (dirty: boolean) => void;
}) {
  const [draft, setDraft] = useState<Values>(() => valuesOf(location));
  const [impact, setImpact] = useState<StorageLocationImpact | null>(null);
  const [impactError, setImpactError] = useState("");
  const [secretAction, setSecretAction] = useState<"keep" | "replace">("keep");
  const [secretKey, setSecretKey] = useState("");
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [busy, setBusy] = useState(false);
  const [conflict, setConflict] = useState(false);
  useEffect(() => { setDraft(valuesOf(location)); setSecretAction("keep"); setSecretKey(""); }, [location]);
  useEffect(() => {
    let active = true;
    setImpact(null); setImpactError("");
    api<StorageLocationImpact>(`/admin/storage/locations/${location.id}/impact`)
      .then(value => { if (active) setImpact(value); })
      .catch(reason => { if (active) setImpactError((reason as Error).message); });
    return () => { active = false; };
  }, [location.id, location.version]);
  const dirty = JSON.stringify(draft) !== JSON.stringify(valuesOf(location)) || secretAction !== "keep";
  useEffect(() => { dirtyChanged(dirty); }, [dirty, dirtyChanged]);
  const referenced = !!impact && (impact.mediaCount > 0 || impact.isSiteDefault || impact.groupIds.length > 0 ||
    impact.userOverrideCount > 0 || impact.userPreferenceCount > 0);
  const canChangeConnection = location.kind === "s3" && !!impact && !referenced && !draft.enabled;
  const update = (patch: Partial<Values>) => setDraft(current => ({ ...current, ...patch }));
  return <div className="admin-form storage-location-editor">
    <div className="admin-subhead"><h2 className="admin-form-subtitle">{t("编辑")}{location.name}</h2>
      <button type="button" onClick={() => { if (!dirty || window.confirm(t("舍弃尚未保存的位置修改？"))) close(); }}>{t("关闭编辑")}</button></div>
    {impactError && <p role="alert" className="error">{t("影响预览失败：")}{impactError}</p>}
    {!impact && !impactError && <p role="status">{t("正在读取位置影响…")}</p>}
    {impact && <div className="storage-impact">
      <strong>{t("使用与分配影响")}</strong>
      <p>{impact.mediaCount}{t("张媒体 · 原图逻辑用量")}{formatBytes(impact.usedBytes)}{t("；组引用")}{impact.groupIds.length}{t("个（默认")}{impact.groupDefaultIds.length}{t("个）；个人覆盖")}{impact.userOverrideCount}{t("位、个人偏好")}{impact.userPreferenceCount}{t("位；")}{impact.isSiteDefault ? t("当前是站点默认。") : t("非站点默认。")}</p>
      {!!impact.groupIds.length && <p className="hint">{t("引用组 ID：")}{impact.groupIds.join("、")}{t("。变更组分配请到「角色组」。")}</p>}
      <p className="hint">{impact.canDelete ? t("没有媒体与引用，可确认移除此非本机位置。") : t("仍有媒体或分配引用，不能移除；已有图片不会自动搬移。")}</p>
    </div>}
    <form className="admin-form" onSubmit={async event => {
      event.preventDefault();
      if (!impact || !window.confirm(tf("保存「{0}」的位置设置{1}？已有图片不搬移。", draft.name, draft.enabled ? "" : t("并停用新上传选用")))) return;
      setBusy(true); setError(""); setSuccess("");
      try {
        const result = await api<StorageLocation>(`/admin/storage/locations/${location.id}`, "PATCH", {
          version: location.version, values: draft,
          ...(location.kind === "s3" ? { secretAction, ...(secretAction === "replace" ? { secretKey } : {}) } : {}),
        });
        saved(result); setConflict(false); setSuccess(t("存储位置已更新。"));
      } catch (reason) {
        setError((reason as Error).message);
        if (reason instanceof ApiError && reason.status === 409) setConflict(true);
      } finally { setBusy(false); }
    }}>
      {error && <p role="alert" className="error">{error}</p>}
      {success && <p role="status" className="success-banner">{success}</p>}
      {conflict && <p className="hint">{t("此位置已被其他操作修改。当前草稿仍在；请记录修改后关闭编辑并重新加载，再核对最新设置。")}</p>}
      <fieldset className="admin-fields" disabled={busy || conflict || !impact}>
        <label>{t("位置名称")}<input required maxLength={120} value={draft.name} onChange={event => update({ name: event.target.value })} /></label>
        <label>{t("说明")}<textarea rows={2} maxLength={500} value={draft.description} onChange={event => update({ description: event.target.value })} /></label>
        <label>{t("容量上限（GiB，留空不限）")}<input type="number" min={0} max={8388607} step="any"
          value={draft.capacityBytes === null ? "" : draft.capacityBytes / gib}
          onChange={event => update({ capacityBytes: event.target.value === "" ? null : Math.round(Number(event.target.value) * gib) })} /></label>
        <p className="hint">{t("当前已存")}{formatBytes(location.usedBytes)}{t("；容量按原图大小计算，不等于存储服务商的账单用量。")}</p>
        <label className="admin-checkbox-label"><input type="checkbox" checked={draft.enabled} disabled={location.kind === "local"}
          onChange={event => {
            update(event.target.checked ? { enabled: true, endpointUrl: location.endpointUrl || "",
              region: location.region || "", bucket: location.bucket || "", prefix: location.prefix || "",
              accessKey: location.accessKey || "" } : { enabled: false });
            if (event.target.checked) { setSecretAction("keep"); setSecretKey(""); }
          }} />{t("允许新上传选用")}</label>
        {location.kind === "s3" && <>
          <p className="hint">{t("有媒体或分配引用时只能改名称、说明、容量与启用状态。修改连接需先移除引用并停用，保存后重新测通才可启用。")}</p>
          <div className="homepage-action-fields">
            <label>{t("服务地址（Endpoint URL）")}<input type="url" required maxLength={2048} disabled={!canChangeConnection} value={draft.endpointUrl || ""}
              onChange={event => update({ endpointUrl: event.target.value })} /></label>
            <label>{t("区域（Region）")}<input required maxLength={64} disabled={!canChangeConnection} value={draft.region || ""}
              onChange={event => update({ region: event.target.value })} /></label>
            <label>{t("存储桶（Bucket）")}<input required maxLength={63} disabled={!canChangeConnection} value={draft.bucket || ""}
              onChange={event => update({ bucket: event.target.value })} /></label>
            <label>{t("文件路径前缀")}<input maxLength={255} disabled={!canChangeConnection} value={draft.prefix || ""}
              onChange={event => update({ prefix: event.target.value })} /></label>
            <label>{t("访问密钥 ID（Access key）")}<input required maxLength={255} disabled={!canChangeConnection} value={draft.accessKey || ""}
              onChange={event => update({ accessKey: event.target.value })} /></label>
          </div>
          <label>{t("访问密钥密码")}<select value={secretAction} disabled={!canChangeConnection}
            onChange={event => { setSecretAction(event.target.value as "keep" | "replace"); setSecretKey(""); }}>
            <option value="keep">{t("保留已有凭证")}</option><option value="replace">{t("替换凭证")}</option></select></label>
          {secretAction === "replace" && <label>{t("新访问密钥密码")}<input type="password" required maxLength={500} autoComplete="new-password"
            value={secretKey} onChange={event => setSecretKey(event.target.value)} /></label>}
        </>}
        <div className="actions"><button className="primary" type="submit" disabled={!dirty || (secretAction === "replace" && !secretKey)}>{t("保存位置设置")}</button></div>
      </fieldset>
    </form>
    {location.kind !== "local" && <div className="actions"><button type="button" disabled={!impact?.canDelete || busy} onClick={async () => {
      if (!impact?.canDelete || !window.confirm(tf("永久移除没有媒体与引用的存储位置「{0}」？", location.name))) return;
      setBusy(true); setError("");
      try { await api(`/admin/storage/locations/${location.id}`, "DELETE", { version: location.version, confirm: true }); deleted(location.id); }
      catch (reason) { setError((reason as Error).message); }
      finally { setBusy(false); }
    }}>{t("移除未使用位置")}</button></div>}
  </div>;
}
