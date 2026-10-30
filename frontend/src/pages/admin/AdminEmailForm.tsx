import { t, tf } from "../../locales/i18n";
import { useEffect, useState } from "react";
import { api, ApiError, type EmailSettings, type EmailSettingsSection } from "../../services/api";

export function AdminEmailForm({ changed, dirtyChanged }: {
  changed: () => void; dirtyChanged: (dirty: boolean) => void;
}) {
  const [saved, setSaved] = useState<EmailSettingsSection | null>(null);
  const [draft, setDraft] = useState<EmailSettings | null>(null);
  const [passwordAction, setPasswordAction] = useState<"keep" | "replace" | "clear">("keep");
  const [password, setPassword] = useState("");
  const [testTo, setTestTo] = useState("");
  const [error, setError] = useState("");
  const [testError, setTestError] = useState("");
  const [success, setSuccess] = useState("");
  const [testSuccess, setTestSuccess] = useState("");
  const [busy, setBusy] = useState(false);
  const [testBusy, setTestBusy] = useState(false);
  const [conflict, setConflict] = useState(false);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    let active = true;
    setError("");
    api<EmailSettingsSection>("/admin/settings/email")
      .then(result => { if (active) { setSaved(result); setDraft(result.values); setConflict(false); } })
      .catch(reason => { if (active) setError(reason.message); });
    return () => { active = false; };
  }, [revision]);
  const dirty = !!saved && !!draft && (JSON.stringify(saved.values) !== JSON.stringify(draft) || passwordAction !== "keep");
  useEffect(() => { dirtyChanged(dirty); }, [dirty, dirtyChanged]);
  const update = (patch: Partial<EmailSettings>) => setDraft(current => current ? { ...current, ...patch } : current);
  if (!saved || !draft) return error ? <p role="alert" className="error">{t("邮件设置尚未可读：")}{error}
    <button type="button" onClick={() => setRevision(value => value + 1)}>{t("重试")}</button></p> : <p role="status">{t("正在加载邮件设置…")}</p>;
  return <div className="admin-form">
    <p className="hint">{t("填写邮件服务器信息并保存后，可以在下方发送测试邮件。保存本身不会发送邮件，也不会开启注册验证、密码重设或通知邮件。")}</p>
    <form className="admin-form" onSubmit={async event => {
      event.preventDefault(); setBusy(true); setError(""); setSuccess("");
      try {
        const result = await api<EmailSettingsSection>("/admin/settings/email", "PATCH", {
          version: saved.version, values: draft, passwordAction,
          ...(passwordAction === "replace" ? { password } : {}),
        });
        setSaved(result); setDraft(result.values); setPassword(""); setPasswordAction("keep"); setConflict(false);
        setSuccess(t("邮件设置已保存。请使用下方测试信检查实际 SMTP 连接。")); changed();
      } catch (reason) {
        setError((reason as Error).message);
        if (reason instanceof ApiError && reason.status === 409) setConflict(true);
      } finally { setBusy(false); }
    }}>
      {error && <p className="error" role="alert">{error}</p>}
      {success && <p className="success-banner" role="status">{success}</p>}
      {conflict && <button type="button" onClick={() => { if (window.confirm(t("舍弃当前修改并重新读取最新邮件设置？"))) {
        setPassword(""); setPasswordAction("keep"); setRevision(value => value + 1);
      } }}>{t("重新加载最新设置")}</button>}
      <fieldset disabled={busy || conflict} className="admin-fields">
        <label className="admin-checkbox-label"><input type="checkbox" checked={draft.enabled}
          onChange={event => update({ enabled: event.target.checked })} />{t("启用邮件服务")}</label>
        <div className="homepage-action-fields">
          <label>{t("邮件服务器地址（SMTP）")}<input maxLength={255} placeholder="smtp.example.com" value={draft.host || ""}
            onChange={event => update({ host: event.target.value || null })} /></label>
          <label>{t("端口（1–65535）")}<input type="number" min={1} max={65535} step={1} required value={draft.port}
            onChange={event => update({ port: Number(event.target.value) })} /></label>
          <label>{t("连接加密")}<select value={draft.security}
            onChange={event => update({ security: event.target.value as EmailSettings["security"] })}>
            <option value="none">{t("无 TLS")}</option><option value="starttls">STARTTLS</option><option value="ssl">TLS／SSL</option>
          </select></label>
          <label>{t("登录账号（可留空）")}<input maxLength={255} value={draft.username || ""}
            onChange={event => update({ username: event.target.value || null })} /></label>
        </div>
        <label>{t("登录密码")}<select value={passwordAction} onChange={event => { setPasswordAction(event.target.value as typeof passwordAction); setPassword(""); }}>
          <option value="keep">{t("保留已有密码")}{saved.hasPassword ? t("（已设置）") : t("（未设置）")}</option>
          <option value="replace">{t("设置新密码")}</option>
          {saved.hasPassword && <option value="clear">{t("移除已有密码")}</option>}
        </select></label>
        {passwordAction === "replace" && <label>{t("新密码（保存后不回显）")}<input type="password" required maxLength={500}
          autoComplete="new-password" value={password} onChange={event => setPassword(event.target.value)} /></label>}
        <div className="homepage-action-fields">
          <label>{t("发件人名称")}<input required maxLength={120} value={draft.fromName}
            onChange={event => update({ fromName: event.target.value })} /></label>
          <label>{t("发件邮箱")}<input type="email" value={draft.fromEmail || ""}
            onChange={event => update({ fromEmail: event.target.value || null })} /></label>
          <label>{t("联系邮箱")}<input type="email" value={draft.contactEmail || ""}
            onChange={event => update({ contactEmail: event.target.value || null })} /></label>
          <label>{t("连接超时（2–30 秒）")}<input type="number" min={2} max={30} step={1} required value={draft.timeoutSeconds}
            onChange={event => update({ timeoutSeconds: Number(event.target.value) })} /></label>
        </div>
        <div className="actions"><button className="primary" type="submit" disabled={!dirty || busy || conflict || (passwordAction === "replace" && !password)}>
          {busy ? t("保存中…") : t("保存邮件设置")}</button></div>
      </fieldset>
    </form>
    <h2 className="admin-form-subtitle">{t("发送测试邮件")}</h2>
    <p className="hint">{t("测试邮件使用已保存的设置。")}{dirty ? t("请先保存上方修改。") : !saved.values.enabled ? t("请先启用邮件服务并保存。") : t("填写收件地址后可发送一次测试邮件。")}{t("发送失败时会在这里显示原因，便于检查服务器地址、端口、加密方式和账号。")}</p>
    <form className="admin-form" onSubmit={async event => {
      event.preventDefault();
      if (!window.confirm(tf("发送一封测试信到 {0}？", testTo))) return;
      setTestBusy(true); setTestError(""); setTestSuccess("");
      try {
        const result = await api<{ sent: boolean; recipient: string }>("/admin/settings/email/test", "POST", { to: testTo });
        if (result.sent) setTestSuccess(tf("测试信已送往 {0}。", result.recipient));
      } catch (reason) { setTestError((reason as Error).message); }
      finally { setTestBusy(false); }
    }}>
      <label>{t("测试收件邮箱（仅本次使用）")}<input type="email" required value={testTo} onChange={event => setTestTo(event.target.value)} /></label>
      {testError && <p role="alert" className="error">{testError}</p>}
      {testSuccess && <p role="status" className="success-banner">{testSuccess}</p>}
      <div className="actions"><button type="submit" disabled={!saved.values.enabled || dirty || testBusy}>
        {testBusy ? t("发送中…") : t("发送测试邮件")}</button></div>
    </form>
  </div>;
}
