import { t, tf } from "../../locales/i18n";
import { useEffect, useState } from "react";
import { api } from "../../services/api";
import { formatSiteDate, formatSiteNumber, useBranding } from "../../app/branding";

type Invitation = {
  id: string; createdAt: string; expiresAt: string | null;
  maxUses: number; useCount: number; lastUsedAt: string | null;
};
type InvitationPage = { items: Invitation[]; next: string | null };
type CreatedInvitation = { code: string; expiresAt: string | null; maxUses: number };

export function AdminInvitations({ dirtyChanged }: { dirtyChanged: (dirty: boolean) => void }) {
  const branding = useBranding();
  const [created, setCreated] = useState<CreatedInvitation | null>(null);
  const [expiresInHours, setExpiresInHours] = useState("");
  const [maxUses, setMaxUses] = useState(1);
  const [cursors, setCursors] = useState<(string | null)[]>([null]);
  const [page, setPage] = useState<InvitationPage | null>(null);
  const [listError, setListError] = useState("");
  const [revision, setRevision] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [copied, setCopied] = useState(false);
  useEffect(() => { dirtyChanged(expiresInHours !== "" || maxUses !== 1); }, [expiresInHours, maxUses, dirtyChanged]);
  useEffect(() => {
    let active = true;
    setPage(null); setListError("");
    const after = cursors.at(-1);
    api<InvitationPage>(`/admin/invitations?limit=30${after ? `&after=${after}` : ""}`)
      .then(result => { if (active) setPage(result); })
      .catch(reason => { if (active) setListError(reason.message); });
    return () => { active = false; };
  }, [cursors, revision]);
  const date = (iso: string | null) => iso ? formatSiteDate(iso, branding, { dateStyle: "medium", timeStyle: "short" }) : t("不限期");
  return <div className="admin-tab-pane admin-form">
    <form className="admin-form" onSubmit={async event => {
      event.preventDefault();
      const hours = expiresInHours === "" ? null : Number(expiresInHours);
      if (!window.confirm(tf("建立{0}、最多使用 {1} 次的邀请码？", hours === null ? t("不限期") : tf("{0} 小时内有效", hours), maxUses))) return;
      setBusy(true); setError(""); setCopied(false); setCreated(null);
      try {
        const result = await api<CreatedInvitation>("/admin/invitations", "POST", { expiresInHours: hours, maxUses });
        setCreated(result); setCursors([null]); setRevision(value => value + 1);
        setExpiresInHours(""); setMaxUses(1);
      } catch (reason) { setError((reason as Error).message); }
      finally { setBusy(false); }
    }}>
      <h2 className="admin-form-subtitle">{t("建立注册邀请码")}</h2>
      <p className="hint">{t("建立后只显示原码一次。可设置期限与使用次数；不设置期限时没有到期时间。")}</p>
      <div className="homepage-action-fields">
        <label>{t("有效时间（小时，留空为不限期）")}<input type="number" min={1} max={8760} step={1}
          value={expiresInHours} onChange={event => setExpiresInHours(event.target.value)} /></label>
        <label>{t("最多使用次数（1–100）")}<input type="number" min={1} max={100} step={1} required
          value={maxUses} onChange={event => setMaxUses(Number(event.target.value))} /></label>
      </div>
      {error && <p role="alert" className="error">{error}</p>}
      <div className="actions"><button className="primary" type="submit" disabled={busy}>{busy ? t("建立中…") : t("建立邀请码")}</button></div>
    </form>
    {created && <div className="admin-invite-result"><label>{t("新邀请码（仅显示这一次）")}<input readOnly value={created.code} /></label>
      <button type="button" onClick={async () => {
        try { await navigator.clipboard.writeText(created.code); setCopied(true); }
        catch { setError(t("无法存取剪贴簿，请选取上方邀请码手动复制。")); }
      }}>{copied ? t("已复制") : t("复制邀请码")}</button>
      <p className="hint">{t("到期：")}{date(created.expiresAt)}{t("；最多")}{formatSiteNumber(created.maxUses, branding)}{t("次。离开此页后无法再次查看原码。")}</p>
    </div>}
    <div className="admin-subhead"><h3>{t("已建立的邀请")}</h3></div>
    {listError ? <p role="alert" className="error">{listError} <button type="button" onClick={() => setRevision(value => value + 1)}>{t("重试")}</button></p>
      : !page ? <p role="status">{t("正在加载邀请记录…")}</p>
      : page.items.length ? <div className="admin-table-container"><table className="admin-table"><thead><tr>
        <th>{t("邀请识别码")}</th><th>{t("建立时间")}</th><th>{t("到期时间")}</th><th>{t("已用／上限")}</th><th>{t("状态")}</th>
      </tr></thead><tbody>{page.items.map(item => {
        const expired = !!item.expiresAt && new Date(item.expiresAt).getTime() <= Date.now();
        return <tr key={item.id}><td><code title={item.id}>{item.id.slice(0, 12)}…</code></td>
          <td>{date(item.createdAt)}</td><td>{date(item.expiresAt)}</td>
          <td>{formatSiteNumber(item.useCount, branding)}／{formatSiteNumber(item.maxUses, branding)}</td>
          <td>{expired ? t("已过期") : item.useCount >= item.maxUses ? t("已用完") : t("可使用")}</td></tr>;
      })}</tbody></table></div> : <p className="hint">{t("当前没有邀请记录。")}</p>}
    {page && <div className="admin-pager-row">
      {cursors.length > 1 && <button type="button" onClick={() => setCursors(current => current.slice(0, -1))}>{t("上一页")}</button>}
      {page.next && <button type="button" onClick={() => setCursors(current => [...current, page.next])}>{t("下一页")}</button>}
    </div>}
  </div>;
}
