import { t, tf } from "../../locales/i18n";
import { useEffect, useState } from "react";
import { HardDrive, Shield } from "lucide-react";
import { api, formatBytes, type MeInfo } from "../../services/api";
import { Modal } from "../../components/Modal";
import { formatSiteNumber, useBranding } from "../../app/branding";

export function AccountPanel({ close, settings, logout }: {
  close: () => void;
  settings: () => void;
  logout: () => void;
}) {
  const branding = useBranding();
  const [info, setInfo] = useState<MeInfo | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    api<MeInfo>("/me").then(value => { if (active) setInfo(value); })
      .catch(reason => { if (active) setError((reason as Error).message); });
    return () => { active = false; };
  }, []);
  const usagePercent = info?.quotaBytes && info.quotaBytes > 0
    ? Math.min(100, Math.round(info.usedBytes / info.quotaBytes * 100)) : null;
  return <Modal title={t("个人账户")} description={t("查看身份与容量，或前往个人设置。")} close={close}>
    {error && <p className="error" role="alert">{t("账户信息读取失败：")}{error}</p>}
    {!info && !error && <p role="status">{t("正在加载账户信息…")}</p>}
    {info && <div className="account-summary">
      <div className="account-user-card"><div className="account-user-name"><strong>{info.user.name}</strong>
        {info.user.admin && <span className="badge-admin"><Shield size={12} />{t("管理员")}</span>}</div></div>
      <p>{tf("图片 {0} 张 · 相册 {1} 本", formatSiteNumber(info.photoCount, branding), formatSiteNumber(info.albumCount, branding))}</p>
      <div className="account-quota-box"><div className="account-quota-header"><span className="account-quota-title"><HardDrive size={15} />{t("容量")}</span>
        <span className="account-quota-value">{formatBytes(info.usedBytes)} / {formatBytes(info.quotaBytes)}
          {usagePercent !== null && ` (${formatSiteNumber(usagePercent, branding)}%)`}</span></div>
        {usagePercent !== null ? <div className="account-progress-track"><div className="account-progress-bar"
          style={{width: `${usagePercent}%`}} /></div> : <p className="hint">{info.quotaBytes === null ? t("不限容量") : t("当前配额为 0")}</p>}</div>
    </div>}
    <div className="actions account-summary-actions"><button type="button" className="primary" onClick={() => { close(); settings(); }}>{t("个人设置")}</button>
      <button type="button" onClick={() => { close(); logout(); }}>{t("退出登录")}</button></div>
  </Modal>;
}
