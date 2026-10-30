import { t, tf } from "../../locales/i18n";
import { useEffect, useState } from "react";
import { api, ApiError, type ProxySettings, type ProxySettingsSection, type ProxySnippets } from "../../services/api";

function downloadSnippet(name: string, content: string) {
  const url = URL.createObjectURL(new Blob([content], { type: "text/plain;charset=utf-8" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 0);
}

export function AdminProxyForm({ changed, dirtyChanged }: {
  changed: () => void; dirtyChanged: (dirty: boolean) => void;
}) {
  const [saved, setSaved] = useState<ProxySettingsSection | null>(null);
  const [draft, setDraft] = useState<ProxySettings | null>(null);
  const [hostsText, setHostsText] = useState("");
  const [cidrsText, setCidrsText] = useState("");
  const [snippets, setSnippets] = useState<ProxySnippets | null>(null);
  const [snippetsError, setSnippetsError] = useState("");
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [busy, setBusy] = useState(false);
  const [conflict, setConflict] = useState(false);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    let active = true;
    setError(""); setSnippetsError("");
    api<ProxySettingsSection>("/admin/settings/proxy")
      .then(result => { if (active) {
        setSaved(result); setDraft(result.values);
        setHostsText(result.values.allowedHosts.join("\n"));
        setCidrsText(result.values.trustedProxyCidrs.join("\n"));
        setConflict(false);
      } })
      .catch(reason => { if (active) setError(reason.message); });
    api<ProxySnippets>("/admin/settings/proxy/snippets")
      .then(result => { if (active) setSnippets(result); })
      .catch(reason => { if (active) setSnippetsError(reason.message); });
    return () => { active = false; };
  }, [revision]);
  const hosts = hostsText.split(/[\n,]/).map(value => value.trim()).filter(Boolean);
  const cidrs = cidrsText.split(/[\n,]/).map(value => value.trim()).filter(Boolean);
  const values = draft && { ...draft, allowedHosts: hosts, trustedProxyCidrs: cidrs };
  const dirty = !!saved && !!values && JSON.stringify(saved.values) !== JSON.stringify(values);
  useEffect(() => { dirtyChanged(dirty); }, [dirty, dirtyChanged]);
  const update = (patch: Partial<ProxySettings>) => setDraft(current => current ? { ...current, ...patch } : current);
  if (!saved || !draft || !values) return error ? <p className="error" role="alert">{t("反向代理设置尚未可读：")}{error}
    <button type="button" onClick={() => setRevision(value => value + 1)}>{t("重试")}</button></p> : <p role="status">{t("正在加载反向代理设置…")}</p>;
  const diagnostics = saved.diagnostics;
  const proxyLocked = saved.fieldState.trustedProxyCidrs.source === "environment";
  const cookieLocked = saved.fieldState.secureCookie.source === "environment";
  return <div className="admin-form">
    <p className="hint">{t("这里设置网站如何识别访问地址和代理来源。保存后请检查实际访问；代理服务器的配置仍需在服务器上单独应用。")}</p>
    <form className="admin-form" onSubmit={async event => {
      event.preventDefault(); setBusy(true); setError(""); setSuccess("");
      try {
        const result = await api<ProxySettingsSection>("/admin/settings/proxy", "PATCH", { version: saved.version, values });
        setSaved(result); setDraft(result.values);
        setHostsText(result.values.allowedHosts.join("\n"));
        setCidrsText(result.values.trustedProxyCidrs.join("\n"));
        setConflict(false);
        setSuccess(t("网站访问设置已保存。请检查网站地址是否可访问；若需要更改代理服务器，请在服务器上应用配置并检查连接。"));
        changed();
        try { setSnippets(await api<ProxySnippets>("/admin/settings/proxy/snippets")); setSnippetsError(""); }
        catch (reason) { setSnippetsError((reason as Error).message); }
      } catch (reason) {
        setError((reason as Error).message);
        if (reason instanceof ApiError && reason.status === 409) setConflict(true);
      } finally { setBusy(false); }
    }}>
      {error && <p className="error" role="alert">{error}</p>}
      {success && <p className="success-banner" role="status">{success}</p>}
      {conflict && <button type="button" onClick={() => { if (window.confirm(t("舍弃当前修改并重新读取最新反代设置？"))) setRevision(value => value + 1); }}>{t("重新加载最新设置")}</button>}
      <fieldset className="admin-fields" disabled={busy || conflict}>
        <label>{t("网站访问地址（可留空）")}<input type="url" maxLength={2048} placeholder="https://gallery.example.com"
          value={draft.externalBaseUrl || ""} onChange={event => update({ externalBaseUrl: event.target.value || null })} /></label>
        <p className="hint">{t("填写访客在浏览器中使用的网址，不包含页面路径。启用 HTTPS 前请先填 https 地址。")}</p>
        <label>{t("允许访问的域名或 IP（每行一个，1–20 个）")}<textarea required rows={3} value={hostsText}
          onChange={event => setHostsText(event.target.value)} /></label>
        <p className="hint">{t("网站访问地址中的域名也要列在这里；端口不用填写。")}</p>
        <label>{t("可信代理来源 IP 或网段（每行一个，最多 20 个）")}<textarea rows={3} value={cidrsText}
          disabled={proxyLocked}
          onChange={event => setCidrsText(event.target.value)} /></label>
        {proxyLocked ? <p className="hint">{t("服务器配置正在控制可信代理来源，上框显示的是上次保存值，修改它不会改变当前规则。")}{saved.effectiveValues
          ? tf("当前生效来源：{0}。", saved.effectiveValues.trustedProxyCidrs.length ? saved.effectiveValues.trustedProxyCidrs.join("、") : t("未设置"))
          : t("当前生效网段尚未由服务提供。")}{t("请在服务器上核对和修改。")}</p>
          : <p className="hint">{t("只信任实际代理服务器的来源地址；不要把所有访客地址加入。代理转发的访问者信息仅从这些来源接收。")}</p>}
        <label className="admin-checkbox-label"><input type="checkbox" checked={draft.requireHttps}
          onChange={event => update({ requireHttps: event.target.checked })} />{t("要求外部 HTTPS")}</label>
        <label className="admin-checkbox-label"><input type="checkbox" checked={draft.secureCookie}
          disabled={cookieLocked} onChange={event => update({ secureCookie: event.target.checked })} />{t("仅通过 HTTPS 发送登录 Cookie")}</label>
        {cookieLocked && <p className="hint">{t("服务器配置正在控制此项，页面不能修改。当前有效设置为")}{saved.effectiveValues?.secureCookie === undefined ? t("未提供") : saved.effectiveValues.secureCookie ? t("仅通过 HTTPS 发送") : t("不强制通过 HTTPS 发送")}{t("；如需更改，请调整服务器配置并重启服务。")}</p>}
        <p className="hint">{t("两个 HTTPS 选项都需要先填入 https 网站访问地址。本机 localhost／127.0.0.1 仍可用于恢复访问。")}</p>
        <details className="admin-advanced"><summary>{t("高级设置：代理转发信息")}</summary>
          <p className="hint">{t("仅当网站位于可信代理后方，并且代理确实发送对应信息时才启用。")}</p>
          <div className="homepage-action-fields">
            {(["forwardedFor", "forwardedProto", "forwardedHost"] as const).map(key =>
              <label key={key}>{key === "forwardedFor" ? t("从代理获取访客 IP") : key === "forwardedProto" ? t("从代理获取访问协议") : t("从代理获取访问域名")}
                <select value={draft[key]} onChange={event => update({ [key]: event.target.value as "ignore" | "one" })}>
                  <option value="ignore">{t("忽略")}</option><option value="one">{t("接受一层可信代理")}</option>
                </select></label>) }
          </div>
        </details>
        <div className="actions"><button className="primary" type="submit" disabled={busy || conflict || !dirty || hosts.length === 0}>
          {busy ? t("保存中…") : t("保存网站访问设置")}</button></div>
      </fieldset>
    </form>
    <details className="admin-advanced"><summary>{t("连接排查与服务器配置示例")}</summary>
    <h2 className="admin-form-subtitle">{t("当前连接情况")}</h2>
    <div className="admin-table-container"><table className="admin-table"><tbody>
      <tr><th scope="row">{t("本次访问地址／协议")}</th><td>{diagnostics.currentHost}／{diagnostics.scheme}</td></tr>
      <tr><th scope="row">{t("连接来源／识别出的访客 IP")}</th><td>{diagnostics.tcpPeer ?? t("服务器未提供")}／{diagnostics.remoteAddress}</td></tr>
      <tr><th scope="row">{t("本次连接是否来自可信代理")}</th><td>{diagnostics.trustedProxy === undefined ? t("服务器未提供") : diagnostics.trustedProxy ? t("是") : t("否")}</td></tr>
      <tr><th scope="row">{t("本次请求的安全 Cookie 设置是否生效")}</th><td>{diagnostics.secureCookieEffective ? t("是") : t("否")}</td></tr>
      {diagnostics.applicationUploadRequestLimitBytes !== undefined && <tr><th scope="row">{t("本站接收请求的大小上限")}</th><td>{Math.round(diagnostics.applicationUploadRequestLimitBytes / 1024 ** 2)}{t("MiB；外部代理上限未检测")}</td></tr>}
    </tbody></table></div>
    <h2 className="admin-form-subtitle">{t("服务器配置示例")}</h2>
    <p className="hint">{t("示例按已保存的值生成；请先保存本页，再由服务器管理员按实际环境修改和应用。下载示例不会更改 Nginx 或 OpenResty。Nginx 示例使用 HTTP；OpenResty 示例需放入已有 HTTPS 服务配置并替换服务器地址。")}</p>
    <p className="hint">{t("示例采用")}{Math.round(diagnostics.maxUploadBytesTransport / 1024 ** 2)}{t("MiB 上传大小上限、")}{diagnostics.clientBodyTimeoutSeconds ?? t("未提供")}{t("秒请求体超时和")}{diagnostics.proxyReadTimeoutSeconds ?? t("未提供")}{t("秒代理读取超时；这些是模板参数，不是当前外部代理的检测结果。")}</p>
    {snippetsError && <p className="error" role="alert">{t("无法读取配置示例：")}{snippetsError}{t("。请检查服务器连接后重试。")}</p>}
    {snippets && ([
      { key: "nginx", title: t("Nginx HTTP 示例"), file: "planisphere-nginx.conf" },
      { key: "openresty", title: t("OpenResty HTTPS 示例"), file: "planisphere-openresty.conf" },
      { key: "environment", title: t("服务器环境配置示例"), file: "planisphere-proxy.env" },
    ] as const).map(item => <section className="proxy-snippet" key={item.key}>
      <div><h3>{item.title}</h3><button type="button" onClick={() => downloadSnippet(item.file, snippets[item.key])}>{t("下载片段")}</button></div>
      <pre>{snippets[item.key]}</pre>
    </section>)}
    </details>
  </div>;
}
