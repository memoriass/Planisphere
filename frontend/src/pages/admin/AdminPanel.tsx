import { t } from "../../locales/i18n";
import { useEffect, useRef } from "react";
import { Settings, Users } from "lucide-react";
import { AdminSettingsForm } from "./AdminSettingsForm";
import { AdminSiteContentForm } from "./AdminSiteContentForm";
import { AdminUserManager } from "./AdminUserManager";
import { AdminInvitations } from "./AdminInvitations";
import { AdminAppearanceForm } from "./AdminAppearanceForm";
import { AdminHomepageForm } from "./AdminHomepageForm";
import { AdminProxyForm } from "./AdminProxyForm";
import { AdminUploadForm } from "./AdminUploadForm";
import { AdminWatermarkForm } from "./AdminWatermarkForm";
import { AdminMaintenance } from "./AdminMaintenance";
import { AdminDirectoryImport } from "./AdminDirectoryImport";
import { AdminBrandingForm } from "./AdminBrandingForm";
import { AdminEmailForm } from "./AdminEmailForm";
import { AdminStorage } from "./AdminStorage";
import { AdminResources } from "./AdminResources";
import { AdminGroups } from "./AdminGroups";
import { AdminMetadataSettings } from "./AdminMetadataSettings";
import { LocalTagSettings } from "../local-tags/LocalTagSettings";
import { AdminStyles } from "./AdminStyles";
import { AdminTagGovernance } from "./AdminTagGovernance";
import { AdminTransparencyForm } from "./AdminTransparencyForm";
import type { BrandingSettings, HomepageSettings, SiteAppearance, UploadFormat } from "../../services/api";

const sections = ["settings", "homepage", "upload", "storage", "maintenance", "users", "email", "proxy", "metadata"] as const;
const labels = ["基本设置", "首页", "上传", "存储策略", "维护作业", "用户管理", "邮件", "反向代理", "AI 与元数据"];

export function adminFormScope(section: string, group: string | null = null): string {
  if (section === "metadata" || section === "metadata-ai") return "metadata-ai";
  if (section === "local-tags") return section;
  if (section === "metadata-styles") return section;
  if (section === "metadata-tags") return section;
  if (section === "metadata-search") return section;
  const area = section === "branding" ? "settings" : section === "appearance" ? "homepage"
    : section === "groups" || section === "invites" ? "users"
      : sections.includes(section as typeof sections[number]) ? section : "settings";
  return area === "users" ? `users:${section === "groups" ? `groups:${group || "list"}` : section === "invites" ? "invites" : "users"}` : area;
}

export function AdminPanel({ section, group, siteName, homepage, appearance, branding, uploadFormats, transparencyEnabled, changeSection, changeGroup, onSettingsChanged, dirtyChanged }: {
  section: string; siteName: string; homepage: HomepageSettings; appearance?: SiteAppearance; branding: BrandingSettings;
  uploadFormats: UploadFormat[];
  transparencyEnabled: boolean;
  group: string | null; changeSection: (section: string) => void; changeGroup: (group: string | null, saved?: boolean) => void;
  onSettingsChanged?: () => void; dirtyChanged: (dirty: boolean) => void;
}) {
  const scope = adminFormScope(section, group);
  const area = scope.startsWith("users:") ? "users"
    : scope === "metadata-ai" || scope === "metadata-search" || scope === "metadata-styles" || scope === "metadata-tags" || scope === "local-tags" ? "metadata" : scope;
  const dirtyForms = useRef<Record<string, boolean>>({});
  const mark = (key: string) => (dirty: boolean) => {
    dirtyForms.current[key] = dirty;
    dirtyChanged(Object.values(dirtyForms.current).some(Boolean));
  };
  useEffect(() => {
    const target = { branding: "admin-branding", appearance: "admin-appearance" }[section];
    if (target) document.getElementById(target)?.scrollIntoView({ block: "start" });
  }, [section]);
  const changed = () => onSettingsChanged?.();
  return <section className="admin-page" aria-labelledby="admin-heading">
    <header><h1 id="admin-heading">{t("管理中心")}</h1><p>{t("集中管理站点、首页、上传、存储、账户与元数据服务")}</p></header>
    <nav className="admin-tabs" aria-label={t("管理功能")}>
      {sections.map((item, index) => <button key={item}
        className={`admin-tab ${area === item ? "active" : ""}`}
        aria-current={area === item ? "page" : undefined}
        onClick={() => changeSection(item)}>
        {item === "settings" && <Settings size={16} />}
        {item === "users" && <Users size={16} />}
        {t(labels[index])}
      </button>)}
    </nav>
    <div className="admin-body">
      {area === "settings" && <>
        <AdminSettingsForm mode="basic" dirtyChanged={mark("settings-basic")} changed={changed} />
        <AdminSiteContentForm dirtyChanged={mark("settings-content")} changed={changed} />
        {transparencyEnabled && <AdminTransparencyForm dirtyChanged={mark("settings-transparency")} changed={changed} />}
        <div id="admin-branding"><AdminBrandingForm mode="identity" appearance={appearance} siteName={siteName}
          dirtyChanged={mark("branding-identity")} changed={changed} /></div>
      </>}
      {area === "metadata" && <>
        <nav className="admin-subtabs" aria-label={t("AI 与元数据子页面")}>
          {(["metadata-ai", "metadata-search", "local-tags", "metadata-styles", "metadata-tags"] as const).map((item, index) => <button key={item}
            className={`admin-tab ${(section === item || section === "metadata" && item === "metadata-ai") ? "active" : ""}`}
            aria-current={section === item || section === "metadata" && item === "metadata-ai" ? "page" : undefined}
            onClick={() => changeSection(item)}>{[t("AI 接入"), t("搜图服务"), t("本地自动打标"), t("风格映射"), t("正式标签治理")][index]}</button>)}
        </nav>
        {section === "metadata-tags" ? <AdminTagGovernance dirtyChanged={mark("metadata-tags")} /> :
          section === "metadata-styles" ? <AdminStyles dirtyChanged={mark("metadata-styles")} /> :
          section === "local-tags" ? <LocalTagSettings dirtyChanged={mark("local-tags")} /> :
          <AdminMetadataSettings kind={section === "metadata-search" ? "search" : "ai"}
            dirtyChanged={mark(section === "metadata-search" ? "metadata-search" : "metadata-ai")} />}
      </>}
      {area === "homepage" && <>
        <AdminHomepageForm dirtyChanged={mark("homepage-content")} changed={changed} />
        <div id="admin-appearance"><AdminAppearanceForm siteName={siteName} headline={homepage.headline} overlayOpacity={branding.overlayOpacity}
          dirtyChanged={mark("homepage-appearance")} changed={changed} /></div>
        <AdminBrandingForm mode="overlay" appearance={appearance} siteName={siteName}
          dirtyChanged={mark("homepage-overlay")} changed={changed} />
      </>}
      {area === "upload" && <>
        <AdminSettingsForm mode="upload" dirtyChanged={mark("upload-hard-cap")} changed={changed} />
        <AdminUploadForm formats={uploadFormats} dirtyChanged={mark("upload-rules")} changed={changed} />
        <AdminWatermarkForm dirtyChanged={mark("upload-watermark")} />
      </>}
      {area === "storage" && <><AdminResources /><AdminStorage dirtyChanged={mark("storage")} changed={changed} /></>}
      {area === "maintenance" && <><AdminDirectoryImport /><AdminMaintenance /></>}
      {area === "users" && <>
        <nav className="admin-subtabs" aria-label={t("用户管理子页面")}>
          {(["users", "groups", "invites"] as const).map((item, index) => <button key={item}
            className={`admin-tab ${(section === item || section !== "groups" && section !== "invites" && item === "users") ? "active" : ""}`}
            aria-current={section === item ? "page" : undefined}
            onClick={() => changeSection(item)}>{[t("用户"), t("角色组"), t("邀请码")][index]}</button>)}
        </nav>
        {section === "groups" ? <AdminGroups formats={uploadFormats} group={group} changeGroup={changeGroup} dirtyChanged={mark("groups")} changed={changed} />
          : section === "invites" ? <AdminInvitations dirtyChanged={mark("invites")} />
            : <>
              <AdminSettingsForm mode="users" dirtyChanged={mark("users-registration")} changed={changed} />
              <AdminUserManager changed={changed} dirtyChanged={mark("users-manager")} />
            </>}
      </>}
      {area === "email" && <AdminEmailForm dirtyChanged={mark("email")} changed={changed} />}
      {area === "proxy" && <AdminProxyForm dirtyChanged={mark("proxy")} changed={changed} />}
    </div>
  </section>;
}
