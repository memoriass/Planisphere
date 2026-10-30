import { t } from "../../locales/i18n";
import type { SiteInfo } from "../../services/api";

export function SiteAnnouncement({ html, preview = false }: { html: string; preview?: boolean }) {
  return <section className="site-announcement" aria-label={preview ? t("公告预览") : t("站点公告")}>
    <strong className="site-announcement-label">{t("公告")}</strong>
    <div className="site-announcement-body" dangerouslySetInnerHTML={{ __html: html }} />
  </section>;
}

export function SiteFooter({ content }: { content: NonNullable<SiteInfo["siteContent"]> }) {
  if (!content.filingNumber && !content.footerLink) return null;
  return <footer className="site-footer">
    {content.filingNumber && <span>{content.filingNumber}</span>}
    {content.footerLink && <a href={content.footerLink.url} target="_blank" rel="noopener noreferrer">{content.footerLink.label}</a>}
  </footer>;
}
