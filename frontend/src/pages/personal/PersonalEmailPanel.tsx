import { useEffect, useState } from "react";
import { api, ApiError } from "../../services/api";
import { formatInterfaceDate, t, tf } from "../../locales/i18n";

type EmailState = {
  email: string | null;
  verified: boolean;
  verifiedAt: string | null;
  pending: { email: string; status: string; error: string | null; expiresAt: string } | null;
};
const deliveryStatus: Record<string, string> = {
  queued: "排队中", sent: "已发送", failed: "发送失败",
};

export function PersonalEmailPanel() {
  const [state, setState] = useState<EmailState | null>(null);
  const [available, setAvailable] = useState(true);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [revision, setRevision] = useState(0);

  useEffect(() => {
    let active = true;
    api<EmailState>("/me/email").then(result => {
      if (active) { setState(result); setError(""); }
    }).catch(reason => {
      if (!active) return;
      if (reason instanceof ApiError && reason.status === 404) setAvailable(false);
      else setError((reason as Error).message);
    });
    return () => { active = false; };
  }, [revision]);

  if (!available) return null;
  return <section className="account-section" aria-labelledby="personal-email-heading">
    <h2 className="account-section-title" id="personal-email-heading">{t("邮箱验证与找回")}</h2>
    <p className="hint">{t("只有验证过的邮箱可接收密码重设链接。验证信由站点邮件服务发送；发送状态可在这里重新读取。")}</p>
    {state ? <p>{state.verified
      ? tf("已验证邮箱：{0}", state.email || "")
      : t("尚无已验证邮箱。")}</p> : !error && <p role="status">{t("正在读取邮箱状态…")}</p>}
    {state?.verifiedAt && <p className="hint">{tf("验证时间：{0}", formatInterfaceDate(state.verifiedAt))}</p>}
    {state?.pending && <p role="status">{tf("待验证邮箱：{0} · 发送状态：{1} · 有效至 {2}",
      state.pending.email, deliveryStatus[state.pending.status] ? t(deliveryStatus[state.pending.status])
        : tf("未知状态：{0}", state.pending.status), formatInterfaceDate(state.pending.expiresAt))}
      {state.pending.error && <> · {state.pending.error}</>}</p>}
    {error && <p className="error" role="alert">{error}</p>}
    {notice && <p role="status" className="success-banner">{notice}</p>}
    <button type="button" disabled={busy} onClick={() => setRevision(value => value + 1)}>{t("刷新邮箱状态")}</button>
    <form className="account-pwd-form" onSubmit={async event => {
      event.preventDefault();
      if (!confirm) { setConfirm(true); return; }
      setBusy(true); setError(""); setNotice("");
      try {
        await api("/me/email/verification", "POST", { email: email.trim(), currentPassword: password, confirm: true });
        setPassword(""); setConfirm(false); setNotice(t("验证邮件已排队；请刷新状态查看发送结果。"));
        setRevision(value => value + 1);
      } catch (reason) { setError((reason as Error).message); setConfirm(false); }
      finally { setBusy(false); }
    }}>
      <label>{t("要验证的邮箱")}<input type="email" required value={email} autoComplete="email"
        onChange={event => { setEmail(event.target.value); setConfirm(false); }} /></label>
      <label>{t("当前密码")}<input type="password" required value={password} autoComplete="current-password"
        onChange={event => { setPassword(event.target.value); setConfirm(false); }} /></label>
      {confirm && <p>{tf("确认向 {0} 发送一次性验证链接？", email.trim())}</p>}
      <div className="actions"><button type="submit" className="primary" disabled={busy || !email.trim() || !password}>
        {busy ? t("发送中…") : confirm ? t("确认发送验证邮件") : t("预览验证请求")}</button>
        {confirm && <button type="button" onClick={() => setConfirm(false)}>{t("取消")}</button>}
      </div>
    </form>
  </section>;
}
