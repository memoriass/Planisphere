import { t, tf } from "../../locales/i18n";
import { useEffect, useState } from "react";
import { api, type AdminSettings } from "../../services/api";

type Mode = "basic" | "users" | "upload";

export function AdminSettingsForm({ mode, changed, dirtyChanged }: {
  mode: Mode; changed?: () => void; dirtyChanged: (dirty: boolean) => void;
}) {
  const [saved, setSaved] = useState<AdminSettings | null>(null);
  const [draft, setDraft] = useState<AdminSettings | null>(null);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [busy, setBusy] = useState(false);
  const [conflict, setConflict] = useState(false);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    let active = true;
    setError("");
    api<AdminSettings>("/admin/settings").then(value => {
      if (active) { setSaved(value); setDraft(value); setConflict(false); }
    }).catch(reason => { if (active) setError(reason.message); });
    return () => { active = false; };
  }, [revision]);
  const dirty = !!saved && !!draft && (mode === "basic"
    ? saved.name !== draft.name || saved.description !== draft.description
    : mode === "users"
      ? saved.registrationMode !== draft.registrationMode || saved.defaultQuotaBytes !== draft.defaultQuotaBytes
      : saved.maxUploadBytes !== draft.maxUploadBytes);
  useEffect(() => { dirtyChanged(dirty); }, [dirty, dirtyChanged]);
  if (!draft) return error ? <p role="alert" className="error">{error} <button type="button" onClick={() => setRevision(value => value + 1)}>{t("重试")}</button></p>
    : <p role="status">{t("正在加载设置…")}</p>;
  const title = mode === "basic" ? t("站点信息") : mode === "users" ? t("注册与容量") : t("全站单文件上限");
  return <section className="admin-form" aria-label={title}>
    <h2 className="admin-form-subtitle">{title}</h2>
    <form className="admin-form" onSubmit={async event => {
      event.preventDefault(); setBusy(true); setError(""); setSuccess("");
      try {
        // Each form saves only its visible fields, keeping another panel's save.
        const latest = await api<AdminSettings>("/admin/settings");
        const ownFieldsChanged = mode === "basic"
          ? latest.name !== saved?.name || latest.description !== saved?.description
          : mode === "users"
            ? latest.registrationMode !== saved?.registrationMode || latest.defaultQuotaBytes !== saved?.defaultQuotaBytes
            : latest.maxUploadBytes !== saved?.maxUploadBytes;
        if (ownFieldsChanged) {
          setConflict(true);
          throw new Error(t("这些设置已被其他人修改。当前草稿仍保留；重新加载会舍弃草稿。"));
        }
        const payload = mode === "basic" ? { ...latest, name: draft.name, description: draft.description }
          : mode === "users" ? { ...latest, registrationMode: draft.registrationMode, defaultQuotaBytes: draft.defaultQuotaBytes }
            : { ...latest, maxUploadBytes: draft.maxUploadBytes };
        const result = await api<AdminSettings>("/admin/settings", "PATCH", payload);
        setSaved(result); setDraft(result); setSuccess(tf("{0}已保存。", title)); changed?.();
      } catch (reason) { setError((reason as Error).message); } finally { setBusy(false); }
    }}>
      {error && <p className="error" role="alert">{error}</p>}
      {conflict && <button type="button" onClick={() => {
        if (window.confirm(t("舍弃当前草稿并重新加载最新设置？"))) setRevision(value => value + 1);
      }}>{t("重新加载最新设置")}</button>}
      {success && <p className="success-banner" role="status">{success}</p>}
      <fieldset disabled={busy} className="admin-fields">
        {mode === "basic" && <>
          <label>{t("站点名称")}<input required maxLength={120} value={draft.name}
            onChange={event => setDraft({ ...draft, name: event.target.value })} /></label>
          <p className="hint">{t("保存后用于顶栏品牌名称和浏览器页面标题。")}</p>
          <label>{t("站点说明")}<textarea rows={3} maxLength={2000} value={draft.description}
            onChange={event => setDraft({ ...draft, description: event.target.value })} /></label>
          <p className="hint">{t("保存后用于页面描述；留空时显示站点名称。")}</p>
        </>}
        {mode === "users" && <>
          <label>{t("用户注册模式")}<select value={draft.registrationMode}
            onChange={event => setDraft({ ...draft, registrationMode: event.target.value as AdminSettings["registrationMode"] })}>
            <option value="invite">{t("邀请注册")}</option><option value="open">{t("开放注册")}</option><option value="closed">{t("关闭注册")}</option>
          </select></label>
          <p className="hint">{t("此设置决定新用户如何注册，不会更改现有账户。")}</p>
          <label className="admin-checkbox-label"><input type="checkbox" checked={draft.defaultQuotaBytes === null}
            onChange={event => setDraft({ ...draft, defaultQuotaBytes: event.target.checked ? null : 10 * 1024 ** 3 })} />{t("全站容量不限")}</label>
          {draft.defaultQuotaBytes !== null && <label>{t("全站默认容量（GiB）")}<input type="number" min={0} max={8388607} step="any" required value={draft.defaultQuotaBytes / 1024 ** 3}
              onChange={event => setDraft({ ...draft, defaultQuotaBytes: Math.round(Number(event.target.value) * 1024 ** 3) })} /></label>}
          <p className="hint">{t("影响新账号，以及仍沿用全站容量的现有用户；已设置个人或角色组独立上限的用户不受影响。不限与 0 不同：0 表示这些用户不能再上传。")}</p>
        </>}
        {mode === "upload" && <>
          <label>{t("全站单文件硬上限（MiB，最多 100）")}<input type="number" required min={1 / 1024 ** 2} max={100} step="any"
            value={draft.maxUploadBytes / 1024 ** 2}
            onChange={event => setDraft({ ...draft, maxUploadBytes: Math.round(Number(event.target.value) * 1024 ** 2) })} /></label>
          <p className="hint">{t("所有上传均受此上限约束；角色组可以设置更小的单文件上限，不能放宽全站硬上限。")}</p>
        </>}
        <div className="actions"><button className="primary" type="submit" disabled={!dirty || busy || conflict}>{busy ? t("保存中…") : tf("保存{0}", title)}</button></div>
      </fieldset>
    </form>
  </section>;
}
