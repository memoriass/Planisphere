import { useEffect, useState } from "react";
import { KeyRound } from "lucide-react";
import { api } from "../../services/api";
import { formatInterfaceDate, t } from "../../locales/i18n";

type TokenScope = "read" | "upload" | "album:write" | "tag:write";
type TokenRecord = {id: string; name: string; scopes: TokenScope[]; createdAt: string; expiresAt: string; lastUsedAt: string | null; revokedAt: string | null};
const scopes: {value: TokenScope; label: string}[] = [
  {value: "read", label: "读取图片与相册"}, {value: "upload", label: "上传图片"},
  {value: "album:write", label: "管理相册"}, {value: "tag:write", label: "追加正式标签"},
];

export function PersonalTokens() {
  const [items, setItems] = useState<TokenRecord[]>([]);
  const [name, setName] = useState("");
  const [selected, setSelected] = useState<TokenScope[]>(["read"]);
  const [days, setDays] = useState(30);
  const [confirmed, setConfirmed] = useState(false);
  const [secret, setSecret] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  useEffect(() => {
    let active = true;
    api<{items: TokenRecord[]}>("/me/tokens")
      .then(result => { if (active) setItems(result.items); })
      .catch(reason => { if (active) setError((reason as Error).message); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, []);
  const create = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault(); setError(""); setBusy(true);
    try {
      const expiresAt = new Date(Date.now() + days * 86400000).toISOString();
      const result = await api<{token: string; record: TokenRecord}>("/me/tokens", "POST",
        {name: name.trim(), scopes: selected, expiresAt, confirm: confirmed});
      setItems(previous => [result.record, ...previous]);
      setSecret(result.token); setName(""); setSelected(["read"]); setConfirmed(false);
    } catch (reason) { setError((reason as Error).message); }
    finally { setBusy(false); }
  };
  const revoke = async (record: TokenRecord) => {
    if (!window.confirm(`${t("确定吊销令牌")}「${record.name}」？`)) return;
    setError(""); setBusy(true);
    try {
      const updated = await api<TokenRecord>(`/me/tokens/${record.id}`, "DELETE");
      setItems(previous => previous.map(item => item.id === updated.id ? updated : item));
    } catch (reason) { setError((reason as Error).message); }
    finally { setBusy(false); }
  };
  return <section className="account-section personal-tokens" aria-labelledby="personal-token-heading">
    <h2 className="account-section-title" id="personal-token-heading"><KeyRound size={16} />{t("个人 API 令牌")}</h2>
    <p className="hint">{t("为外部工具单独创建令牌。请按需选择权限；令牌只在创建后显示一次。")}</p>
    {error && <p className="error" role="alert">{error}</p>}
    {secret && <div className="token-secret" role="status">
      <strong>{t("请立即复制并安全保存，此令牌不会再次显示。")}</strong>
      <code>{secret}</code><button type="button" onClick={() => setSecret("")}>{t("已保存，关闭")}</button>
    </div>}
    <form className="token-create" onSubmit={create}>
      <label>{t("令牌名称")}<input required maxLength={80} value={name} onChange={event => setName(event.target.value)} /></label>
      <fieldset><legend>{t("访问权限")}</legend>{scopes.map(scope => <label key={scope.value}>
        <input type="checkbox" checked={selected.includes(scope.value)} onChange={event => setSelected(previous =>
          event.target.checked ? [...previous, scope.value] : previous.filter(value => value !== scope.value))} />{t(scope.label)}
      </label>)}</fieldset>
      <label>{t("有效期（天）")}<input type="number" min={1} max={365} required value={days}
        onChange={event => setDays(Number(event.target.value))} /></label>
      <label className="token-confirm"><input type="checkbox" checked={confirmed} onChange={event => setConfirmed(event.target.checked)} />
        {t("我已确认令牌权限与有效期，并会安全保管。")}</label>
      <button className="primary" type="submit" disabled={busy || !confirmed || !selected.length || !name.trim() || days < 1 || days > 365}>{t("创建令牌")}</button>
    </form>
    <h3>{t("已有令牌")}</h3>
    {loading ? <p>{t("加载中…")}</p> : items.length === 0 && !error ? <p>{t("尚无令牌")}</p> :
      <ul className="token-list">{items.map(item => <li key={item.id}>
        <div><strong>{item.name}</strong><span>{item.scopes.join(" · ")}</span>
          <small>{t("创建：")}{formatInterfaceDate(item.createdAt)} · {t("到期：")}{formatInterfaceDate(item.expiresAt)}</small>
          {item.lastUsedAt && <small>{t("最近使用：")}{formatInterfaceDate(item.lastUsedAt)}</small>}
          {item.revokedAt && <small>{t("已吊销：")}{formatInterfaceDate(item.revokedAt)}</small>}</div>
        {!item.revokedAt && <button type="button" disabled={busy} onClick={() => void revoke(item)}>{t("吊销")}</button>}
      </li>)}</ul>}
  </section>;
}
