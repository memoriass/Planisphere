import { t, tf } from "../../locales/i18n";
import { useState } from "react";
import { api, type SiteInfo, type User } from "../../services/api";
import { Modal } from "../../components/Modal";

export function AccountDialog({
  mode: initialMode,
  siteInfo,
  close,
  forgot,
  done,
}: {
  mode: "login" | "register";
  siteInfo: SiteInfo | null;
  close: () => void;
  forgot: () => void;
  done: (user: User) => void;
}) {
  const [mode, setMode] = useState<"login" | "register">(initialMode);
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [inviteCode, setInviteCode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const regMode = siteInfo?.registrationMode ?? "open";
  const canRegister = regMode !== "closed";
  const requiresInvite = regMode === "invite";

  const title = mode === "register" ? t("注册账号") : tf("登录 {0}", siteInfo?.name || "Planisphere");

  const description = mode === "register"
    ? requiresInvite ? t("此站点为邀请制，请输入邀请码以完成注册。")
      : t("注册后可建立专属的个人相册空间与上传图片。")
    : t("登录后可管理自己的多层相册。");

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError("");

    try {
      if (mode === "register") {
        if (requiresInvite && !inviteCode.trim()) {
          setError(t("请输入邀请码"));
          setBusy(false);
          return;
        }
        const r = await api<{ user: User }>("/register", "POST", {
          name,
          password,
          inviteCode: inviteCode.trim() || undefined,
        });
        done(r.user);
      } else {
        const r = await api<{ user: User }>("/login", "POST", {
          name,
          password,
        });
        done(r.user);
      }
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal title={title} description={description} close={close}>
      <form onSubmit={handleSubmit}>
        <label>{t("用户名称")}<input
            autoFocus
            required
            maxLength={50}
            autoComplete="username"
            value={name}
            onChange={(e) => setName(e.target.value)}
          />
        </label>

        <label>{t("密码")}<input
            required
            type="password"
            minLength={mode === "login" ? 1 : 10}
            maxLength={200}
            autoComplete={
              mode === "login" ? "current-password" : "new-password"
            }
            value={password}
            onChange={(e) => setPassword(e.target.value)}
          />
        </label>
        {mode !== "login" && <p className="hint">{t("密码至少 10 个字符。")}</p>}

        {mode === "register" && (
          <label>{t("邀请码")}{requiresInvite ? "*" : t("（选填）")}
            <input
              required={requiresInvite}
              placeholder={requiresInvite ? t("请输入有效的邀请码") : t("若有邀请码请填写")}
              value={inviteCode}
              onChange={(e) => setInviteCode(e.target.value)}
            />
          </label>
        )}

        {error && (
          <p className="error" role="alert">
            {error}
          </p>
        )}

        <div className="account-switch-row">
          {mode === "login" && canRegister && (
            <button
              type="button"
              className="text-btn"
              onClick={() => {
                setError("");
                setMode("register");
              }}
            >{t("没有账号？立即注册")}</button>
          )}
          {mode === "login" && <button type="button" className="text-btn" onClick={forgot}>{t("忘记密码？")}</button>}

          {mode === "register" && (
            <button
              type="button"
              className="text-btn"
              onClick={() => {
                setError("");
                setMode("login");
              }}
            >{t("已有账号？前往登录")}</button>
          )}
        </div>

        <div className="actions">
          <button type="submit" className="primary" disabled={busy}>
            {busy ? t("处理中…") : title}
          </button>
        </div>
      </form>
    </Modal>
  );
}
