import { t } from "../locales/i18n";
import planisphereLogo from "../assets/planisphere-plana.png";
import { Globe, Languages, Lock, Moon, ScanSearch, Settings, Sparkles, Sun, Tags, Upload, User as UserIcon } from "lucide-react";
import type { SiteInfo, User } from "../services/api";
import type { InterfaceValues } from "../hooks/interface-preferences";

export function AppHeader({ user, siteInfo, scope, navigate, metadata, localTags, account, profile, admin, interfaceValues, interfaceBusy, changeInterface }: {
  user: User | null; siteInfo: SiteInfo | null; scope: string;
  navigate: (query: string) => void; metadata: () => void; localTags: () => void;
  account: (mode: "login" | "register") => void; profile: () => void; admin: () => void;
  interfaceValues: InterfaceValues; interfaceBusy: boolean; changeInterface: (value: InterfaceValues) => void;
}) {
  const nextLocale = interfaceValues.locale === "zh-CN" ? "zh-TW" : interfaceValues.locale === "zh-TW" ? "en" : "zh-CN";
  const languageLabel = interfaceValues.locale === "zh-CN" ? "简体" : interfaceValues.locale === "zh-TW" ? "繁體" : "EN";
  const switchLanguageLabel = interfaceValues.locale === "zh-CN" ? "切换语言为繁體中文"
    : interfaceValues.locale === "zh-TW" ? "切換語言為 English" : "Switch language to 简体中文";
  return <header className="topbar">
    <button className="brand" title={siteInfo?.name || "Planisphere"} onClick={() => navigate("scope=home")}>
      <img className="brand-logo" src={siteInfo?.branding?.logo || planisphereLogo} alt="" width={36} height={36} /><span>{siteInfo?.name || "Planisphere"}</span>
    </button>
    <nav className="top-nav" aria-label={t("空间切换")}>
      <button aria-current={scope === "upload" ? "page" : undefined} className={scope === "upload" ? "active" : ""} onClick={() => navigate("scope=upload")}><Upload size={14} />{t("上传")}</button>
      <button aria-current={scope === "explore" ? "page" : undefined} className={scope === "explore" ? "active" : ""} onClick={() => navigate("scope=explore")}><Sparkles size={14} />{t("探索")}</button>
      <button aria-current={scope === "public" ? "page" : undefined} className={scope === "public" ? "active" : ""} onClick={() => navigate("scope=public")}><Globe size={14} />{t("公开相册")}</button>
      {user && <button aria-current={scope === "mine" ? "page" : undefined} className={scope === "mine" ? "active" : ""} onClick={() => navigate("scope=mine")}><Lock size={14} />{t("我的图库")}</button>}
      {user?.admin && <button aria-current={scope === "metadata" ? "page" : undefined} className={scope === "metadata" ? "active" : ""} onClick={metadata}><ScanSearch size={14} />{t("元数据补充")}</button>}
      {user?.admin && <button aria-current={scope === "local-tags" ? "page" : undefined} className={scope === "local-tags" ? "active" : ""} onClick={localTags}><Tags size={14} />{t("本地自动打标")}</button>}
    </nav>
    <div className="top-actions"><div className="interface-actions">
      <button className="interface-language" type="button" lang={interfaceValues.locale}
        aria-label={switchLanguageLabel} title={switchLanguageLabel} disabled={interfaceBusy}
        onClick={() => changeInterface({...interfaceValues, locale: nextLocale})}>
        <Languages size={16} aria-hidden="true" /><span>{languageLabel}</span></button>
      <button className="icon interface-theme" type="button" disabled={interfaceBusy}
        aria-label={interfaceValues.theme === "dark" ? t("切换为浅色主题") : t("切换为深色主题")}
        title={interfaceValues.theme === "dark" ? t("浅色主题") : t("深色主题")} aria-pressed={interfaceValues.theme === "dark"}
        onClick={() => changeInterface({...interfaceValues, theme: interfaceValues.theme === "dark" ? "light" : "dark"})}>
        {interfaceValues.theme === "dark" ? <Sun size={18} /> : <Moon size={18} />}</button>
    </div>{user ? <>
      <button className="user-btn" aria-label={t("个人账户与容量")} title={t("个人账户与容量")} onClick={profile}><UserIcon size={16} /><span className="username">{user.name}</span></button>
      {user.admin && <button className="icon admin-btn" aria-label={t("系统设置")} title={t("系统设置")} onClick={admin}><Settings size={18} /></button>}
    </> : <div className="guest-actions">
      <button onClick={() => account("login")}>{t("登录")}</button>
      {siteInfo && siteInfo.registrationMode !== "closed" && <button className="primary" onClick={() => account("register")}>{t("注册")}</button>}
    </div>}</div>
  </header>;
}
