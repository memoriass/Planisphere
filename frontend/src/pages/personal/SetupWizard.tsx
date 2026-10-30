import { useEffect, useRef, useState } from "react";
import { Modal } from "../../components/Modal";
import { api, type BootstrapCheck, type BootstrapStatus, type User } from "../../services/api";
import { t, tf } from "../../locales/i18n";
import type { InterfaceLocale } from "../../hooks/interface-preferences";

const steps = ["环境检查", "资源与数据库", "站点与管理员", "确认初始化", "完成"];

function checkLabel(check: BootstrapCheck) {
  return check.status === "ready" ? t("就绪")
    : check.status === "files_present" ? t("文件已就位")
    : check.status === "missing" ? t("缺失")
    : check.status === "not_writable" ? t("不可写")
    : check.status === "upgrade_required" ? t("需要升级") : t("需要处理");
}

function CheckRow({ label, check }: { label: string; check: BootstrapCheck }) {
  return <li className="setup-check">
    <strong>{t(label)}</strong><span>{checkLabel(check)}</span>
    {check.message && <p>{t(check.message)}</p>}
  </li>;
}

export function SetupWizard({ siteName: initialSiteName, locale, localeError, changeLocale, done, openLogin }: {
  siteName: string;
  locale: InterfaceLocale;
  localeError: string;
  changeLocale: (locale: InterfaceLocale) => void;
  done: (user: User) => void;
  openLogin: () => void;
}) {
  const [step, setStep] = useState(0);
  const [revision, setRevision] = useState(0);
  const [status, setStatus] = useState<BootstrapStatus | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [siteName, setSiteName] = useState(initialSiteName);
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [token, setToken] = useState("");
  const [confirmed, setConfirmed] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [created, setCreated] = useState<User | null>(null);
  const heading = useRef<HTMLHeadingElement>(null);

  useEffect(() => {
    let active = true;
    setLoading(true);
    setLoadError("");
    api<BootstrapStatus>("/bootstrap/status")
      .then(value => { if (active) { setStatus(value); setLoading(false); } })
      .catch(reason => { if (active) { setStatus(null); setLoadError((reason as Error).message); setLoading(false); } });
    return () => { active = false; };
  }, [revision]);

  useEffect(() => { if (!loading) heading.current?.focus(); }, [step, loading]);

  const ready = status?.database.status === "ready" && status.storage.status === "ready";

  useEffect(() => {
    if (status && !ready && step > 1 && !created) { setStep(1); setConfirmed(false); }
  }, [status, ready, step, created]);

  async function initialize() {
    setBusy(true); setError("");
    try {
      const result = await api<{ user: User }>("/setup", "POST",
        { siteName: siteName.trim(), name: name.trim(), password, confirm: true }, undefined,
        { "X-Gallery-Setup-Token": token.trim() });
      setPassword(""); setToken(""); setCreated(result.user); setStep(4);
    } catch (reason) {
      setError((reason as Error).message);
      setRevision(value => value + 1);
    } finally { setBusy(false); }
  }

  return <Modal title={t("首次设置")} description={tf("步骤 {0} / 5：{1}", step + 1, t(steps[step]))}
    close={() => {}} dismissible={false}>
    <div className="setup-wizard">
      <label className="setup-language">{t("界面语言")}<select value={locale}
        onChange={event => changeLocale(event.target.value as InterfaceLocale)}>
        <option value="zh-CN">简体中文</option><option value="zh-TW">繁體中文</option><option value="en">English</option>
      </select></label>
      {localeError && <p role="alert" className="error">{t(localeError)}</p>}
      <progress value={step + 1} max={5} aria-label={t("首次设置进度")} />
      {loading ? <p role="status">{t("正在检查安装状态…")}</p> : loadError ? <>
        <p role="alert" className="error">{t("无法读取安装状态：")}{loadError}</p>
        <p className="hint">{t("请在本机运行 python -m app doctor，修复后重新检查。")}</p>
        <button type="button" onClick={() => setRevision(value => value + 1)}>{t("重新检查")}</button>
      </> : status && !status.needsSetup && !created ? <>
        <p role="status">{t("此站点已完成初始化，请直接登录。")}</p>
        <button type="button" onClick={openLogin}>{t("前往登录")}</button>
      </> : step === 0 ? <>
        <h3 ref={heading} tabIndex={-1}>{t("环境检查")}</h3>
        <p role="status">{t("Web 服务已响应。本机安装脚本负责 Python、Node、端口和磁盘预检；下步显示实际资源检查结果。")}</p>
        <p className="hint">{t("需要诊断时，请在本机运行 python -m app doctor。")}</p>
        <div className="actions"><button type="button" className="primary" onClick={() => setStep(1)}>{t("下一步")}</button></div>
      </> : step === 1 && status ? <>
        <h3 ref={heading} tabIndex={-1}>{t("资源与数据库")}</h3>
        <ul className="setup-checks">
          <CheckRow label="数据库" check={status.database} />
          <CheckRow label="图片存储" check={status.storage} />
          <CheckRow label="本地模型" check={status.model} />
        </ul>
        {status.model.status === "missing" && <p className="hint">{t("缺少本地模型只会停用相关功能，不影响基本图库。")}</p>}
        {status.storage.status === "missing" && <p role="alert" className="error">{t("图片目录不存在；请在服务器本机检查资源配置。")}</p>}
        {status.storage.status === "not_writable" && <p role="alert" className="error">{t("图片目录不可写；请在服务器本机检查路径权限。")}</p>}
        {status.database.status !== "ready" && <p role="alert" className="error">{status.database.status === "upgrade_required"
          ? t("现有数据库需要先备份并在本机运行 python -m app upgrade；不能按新安装初始化。")
          : t("数据库尚未就绪。请在本机运行 python -m app doctor 后重新检查。")}</p>}
        {status.storage.status !== "ready" && status.storage.status !== "missing" && status.storage.status !== "not_writable" &&
          <p role="alert" className="error">{t("图片存储尚未就绪。请在本机修复后重新检查。")}</p>}
        <div className="actions"><button type="button" onClick={() => setRevision(value => value + 1)}>{t("重新检查")}</button>
          <button type="button" className="primary" disabled={!ready} onClick={() => setStep(2)}>{t("下一步")}</button></div>
      </> : step === 2 ? <>
        <h3 ref={heading} tabIndex={-1}>{t("站点与管理员")}</h3>
        <p className="hint">{t("数据库连接和资源路径由本机安装配置管理，此处不能修改。")}</p>
        <form onSubmit={event => { event.preventDefault(); setError(""); setStep(3); }}>
          <label>{t("站点名称")}<input required maxLength={120} value={siteName}
            onChange={event => setSiteName(event.target.value)} autoComplete="organization" /></label>
          <label>{t("管理员用户名")}<input required maxLength={50} value={name}
            onChange={event => setName(event.target.value)} autoComplete="username" /></label>
          <label>{t("管理员密码")}<input required type="password" minLength={10} maxLength={200}
            value={password} onChange={event => setPassword(event.target.value)} autoComplete="new-password" /></label>
          <p className="hint">{t("密码至少 10 个字符。")}</p>
          <label>{t("本机一次性授权码")}<input required type="password" value={token}
            onChange={event => setToken(event.target.value)} autoComplete="off" /></label>
          <p className="hint">{t("在服务器本机运行 python -m app bootstrap-token 取得授权码；授权码只使用一次。")}</p>
          <div className="actions"><button type="button" onClick={() => setStep(1)}>{t("上一步")}</button>
            <button type="submit" className="primary">{t("下一步")}</button></div>
        </form>
      </> : step === 3 ? <>
        <h3 ref={heading} tabIndex={-1}>{t("确认初始化")}</h3>
        <p>{tf("将创建站点「{0}」及首位管理员「{1}」。", siteName.trim(), name.trim())}</p>
        <p className="hint">{t("此操作只用于新实例；已有站点应使用登录或升级流程。")}</p>
        <label className="setup-confirm"><input type="checkbox" checked={confirmed}
          onChange={event => setConfirmed(event.target.checked)} />{t("我确认在此新实例创建站点及首位管理员。")}</label>
        {error && <p role="alert" className="error">{error}</p>}
        <div className="actions"><button type="button" disabled={busy} onClick={() => { setConfirmed(false); setStep(2); }}>{t("上一步")}</button>
          <button type="button" className="primary" disabled={!confirmed || busy || !ready}
            onClick={() => void initialize()}>{busy ? t("初始化中…") : t("确认初始化")}</button></div>
      </> : created ? <>
        <h3 ref={heading} tabIndex={-1}>{t("完成")}</h3>
        <p role="status">{tf("站点已初始化，管理员「{0}」已登录。", created.name)}</p>
        <div className="actions"><button type="button" className="primary" onClick={() => done(created)}>{t("进入图库")}</button></div>
      </> : null}
    </div>
  </Modal>;
}
