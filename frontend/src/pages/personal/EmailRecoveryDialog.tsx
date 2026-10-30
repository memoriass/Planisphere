import { useState } from "react";
import { api } from "../../services/api";
import { Modal } from "../../components/Modal";
import { t } from "../../locales/i18n";

export function EmailRecoveryDialog({ close }: { close: () => void }) {
  const [email, setEmail] = useState("");
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [accepted, setAccepted] = useState(false);
  return <Modal title={t("找回密码")} description={t("已验证的邮箱可接收一次性重设链接。请求结果不会透露邮箱是否属于本站账户。")}
    close={close}>
    {accepted ? <><p role="status">{t("如该邮箱已验证，重设链接会由站点邮件服务发送。")}</p>
      <button type="button" onClick={close}>{t("关闭")}</button></> :
      <form onSubmit={async event => {
        event.preventDefault();
        if (!confirm) { setConfirm(true); return; }
        setBusy(true); setError("");
        try { await api("/password-reset/request", "POST", { email: email.trim() }); setAccepted(true); }
        catch (reason) { setError((reason as Error).message); setConfirm(false); }
        finally { setBusy(false); }
      }}>
        <label>{t("已验证邮箱")}<input type="email" required autoComplete="email" value={email}
          onChange={event => { setEmail(event.target.value); setConfirm(false); }} /></label>
        {confirm && <p>{t("确认请求一次性密码重设链接？")}</p>}
        {error && <p className="error" role="alert">{error}</p>}
        <div className="actions"><button className="primary" disabled={busy || !email.trim()} type="submit">
          {busy ? t("发送中…") : confirm ? t("确认请求重设链接") : t("预览重设请求")}</button>
          {confirm && <button type="button" onClick={() => setConfirm(false)}>{t("取消")}</button>}</div>
      </form>}
  </Modal>;
}

export function EmailActionDialog({ action, token, close }: {
  action: "verify" | "reset"; token: string; close: () => void;
}) {
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [done, setDone] = useState(false);
  const reset = action === "reset";
  return <Modal title={reset ? t("确认密码重设") : t("确认邮箱验证")}
    description={t("一次性链接只在有效期内可用；完成后会失效。")} close={close}>
    {done ? <><p role="status">{reset ? t("密码已重设，请重新登录。") : t("邮箱已验证。")}</p>
      <button type="button" onClick={close}>{t("关闭")}</button></> :
      <form onSubmit={async event => {
        event.preventDefault();
        if (!confirm) { setConfirm(true); return; }
        setBusy(true); setError("");
        try {
          await api(reset ? "/password-reset/confirm" : "/email/verify", "POST",
            reset ? { token, newPassword: password, confirm: true } : { token, confirm: true });
          setPassword(""); setDone(true);
        } catch (reason) { setError((reason as Error).message); setConfirm(false); }
        finally { setBusy(false); }
      }}>
        {reset && <label>{t("新密码（至少 10 个字符）")}<input type="password" required minLength={10} maxLength={200}
          autoComplete="new-password" value={password}
          onChange={event => { setPassword(event.target.value); setConfirm(false); }} /></label>}
        {confirm && <p>{reset ? t("确认使用此链接重设密码并结束旧登录会话？") : t("确认使用此链接验证邮箱？")}</p>}
        {error && <p className="error" role="alert">{error}</p>}
        <div className="actions"><button type="submit" className="primary" disabled={busy || !token || reset && password.length < 10}>
          {busy ? t("处理中…") : confirm ? t("确认提交") : t("预览操作")}</button>
          {confirm && <button type="button" onClick={() => setConfirm(false)}>{t("取消")}</button>}</div>
      </form>}
  </Modal>;
}
