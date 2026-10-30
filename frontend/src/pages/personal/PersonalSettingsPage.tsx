import { t, tf } from "../../locales/i18n";
import { useState } from "react";
import { KeyRound } from "lucide-react";
import { api, type AlphaBackfillCapabilities, type UploadPreferences, type User } from "../../services/api";
import { AccountUploadPreferences } from "./AccountUploadPreferences";
import { PersonalTokens } from "./PersonalTokens";
import { TransparencyPreferences } from "../../components/TransparencyPreferences";
import { AlphaBackfillPanel } from "./AlphaBackfillPanel";
import { PersonalTrashPanel } from "./PersonalTrashPanel";
import { PersonalEmailPanel } from "./PersonalEmailPanel";

export function PersonalSettingsPage({ user, preferences, preferencesError, preferencesSaved, dirtyChanged, alphaEnabled, alphaCapabilities, mediaRestored }: {
  user: User;
  preferences: UploadPreferences | null;
  preferencesError: string;
  preferencesSaved: (value: UploadPreferences) => void;
  dirtyChanged: (dirty: boolean) => void;
  alphaEnabled: boolean;
  alphaCapabilities?: AlphaBackfillCapabilities;
  mediaRestored: () => void;
}) {
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  return <section className="personal-page" aria-labelledby="personal-heading">
    <header><h1 id="personal-heading">{t("个人设置")}</h1><p>{tf("{0} 的上传偏好与账户安全", user.name)}</p></header>
    <div className="personal-grid">
      <AccountUploadPreferences preferences={preferences} loadError={preferencesError}
        saved={preferencesSaved} dirtyChanged={dirtyChanged} />
      <section className="account-section" aria-label={t("透明素材背景")}><TransparencyPreferences /></section>
      {alphaEnabled && <AlphaBackfillPanel capabilities={alphaCapabilities} />}
      {alphaEnabled && <PersonalTrashPanel restored={mediaRestored} />}
      <PersonalEmailPanel />
      <section className="account-section" aria-labelledby="personal-password-heading">
        <h2 className="account-section-title" id="personal-password-heading"><KeyRound size={16} />{t("修改登录密码")}</h2>
        <form className="account-pwd-form" onSubmit={async event => {
          event.preventDefault(); setError(""); setSuccess("");
          if (newPassword.length < 10) { setError(t("新密码长度至少需要 10 个字符。")); return; }
          if (newPassword !== confirmPassword) { setError(t("两次输入的新密码不一致。")); return; }
          setBusy(true);
          try {
            await api("/me/password", "PATCH", {currentPassword, newPassword});
            setCurrentPassword(""); setNewPassword(""); setConfirmPassword("");
            setSuccess(t("密码已更新。"));
          } catch (reason) { setError((reason as Error).message); }
          finally { setBusy(false); }
        }}>
          {error && <p className="error" role="alert">{error}</p>}
          {success && <p className="success-banner" role="status">{success}</p>}
          <label>{t("当前密码")}<input type="password" required autoComplete="current-password" value={currentPassword}
            onChange={event => setCurrentPassword(event.target.value)} /></label>
          <label>{t("新密码")}<input type="password" required minLength={10} autoComplete="new-password" value={newPassword}
            onChange={event => setNewPassword(event.target.value)} /><span className="hint">{t("至少 10 个字符")}</span></label>
          <label>{t("确认新密码")}<input type="password" required minLength={10} autoComplete="new-password" value={confirmPassword}
            onChange={event => setConfirmPassword(event.target.value)} /></label>
          <div className="actions"><button type="submit" className="primary" disabled={busy || !currentPassword || !newPassword}>
            {busy ? t("保存中…") : t("更新密码")}</button></div>
        </form>
      </section>
      <PersonalTokens />
    </div>
  </section>;
}
