import { t, tf, formatInterfaceDate } from "../../locales/i18n";
import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "../../services/api";
import { Modal } from "../../components/Modal";
import type { MetadataProviderStatus, RemoteProviderName } from "../../services/metadata-api";
import { MetadataScopeSelector } from "../metadata/MetadataScopeSelector";

const names: Record<RemoteProviderName, string> = {
  vision: "AI 视觉接口", danbooru: "Danbooru MD5", saucenao: "SauceNAO 搜图",
};
const diagnosticLabel = (state: string | undefined) => state === "passed" ? t("通过") : state === "no_match" ? t("请求有效，合成样本无匹配")
  : state === "failed" ? t("失败") : state === "not_configured" ? t("未配置") : t("未测试");
const limits = [
  ["minimumIntervalSeconds", "请求最小间隔（秒）", 1, 3600],
  ["randomExtraSeconds", "每次请求附加随机等待上限（秒）", 0, 300],
  ["shortWindowBudget", "30 秒内最多请求", 1, 1000],
  ["dailyBudget", "每日最多请求", 1, 100000],
  ["timeoutSeconds", "单次超时（秒）", 2, 120],
  ["maxRetries", "网络错误最多重试", 0, 5],
  ["cooldownSeconds", "失败后冷却（秒）", 1, 86400],
] as const;
type LimitKey = typeof limits[number][0];
type ProviderDraft = {
  enabled: boolean; baseUrl: string; model: string;
  apiKeyAction: "keep" | "replace" | "clear"; apiKey: string;
  allowedAlbumIds: number[]; allowedUserIds: number[];
} & Record<LimitKey, string>;

function draftFrom(value: MetadataProviderStatus): ProviderDraft {
  return {
    enabled: value.enabled, baseUrl: value.baseUrl || "", model: value.model || "",
    apiKeyAction: "keep", apiKey: "",
    allowedAlbumIds: [...value.allowedAlbumIds],
    allowedUserIds: [...value.allowedUserIds],
    minimumIntervalSeconds: String(value.minimumIntervalSeconds),
    randomExtraSeconds: String(value.randomExtraSeconds ?? 0),
    shortWindowBudget: String(value.shortWindowBudget), dailyBudget: String(value.dailyBudget),
    timeoutSeconds: String(value.timeoutSeconds), maxRetries: String(value.maxRetries),
    cooldownSeconds: String(value.cooldownSeconds),
  };
}

function ProviderForm({ initial, dirtyChanged, reload }: {
  initial: MetadataProviderStatus; dirtyChanged: (dirty: boolean) => void; reload: () => void;
}) {
  const provider = initial.provider as RemoteProviderName;
  const [saved, setSaved] = useState(initial);
  const [draft, setDraft] = useState(() => draftFrom(initial));
  const [busy, setBusy] = useState(false);
  const [testing, setTesting] = useState(false);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [testResult, setTestResult] = useState("");
  const [conflict, setConflict] = useState(false);
  const [confirmReload, setConfirmReload] = useState(false);
  const dirty = JSON.stringify(draft) !== JSON.stringify(draftFrom(saved));
  useEffect(() => { dirtyChanged(dirty); }, [dirty, dirtyChanged]);
  const update = (patch: Partial<ProviderDraft>) => { setDraft(current => ({...current, ...patch})); setSuccess(""); setTestResult(""); };
  const target = provider === "vision" ? draft.baseUrl.trim() || t("未填写接入点")
    : provider === "danbooru" ? t("Danbooru 官方 API") : t("SauceNAO 官方 API");
  const scopeEmpty = !saved.allowedAlbumIds.length || !saved.allowedUserIds.length;
  const diagnostic = saved.diagnostic;

  return <section className="admin-form metadata-provider" aria-label={t(names[provider])}>
    <h2 className="admin-form-subtitle">{t(names[provider])}</h2>
    <p className="hint">{t("目标：")}{target}{t("。保存设置不会发送素材；自动处理的相册范围在元数据工作台单独设置。")}</p>
    <p className="hint">{t("状态：")}{saved.state === "ready" ? t("可运行") : saved.state === "cooldown" ? t("冷却中")
      : saved.state === "paused" ? t("认证失败后暂停")
      : saved.state === "disabled" ? t("未启用") : t("待配置")}{provider !== "danbooru" &&
        tf(" · 密钥{0}", saved.apiKeyConfigured ? t("已配置（不可回读）") : t("未配置"))}
      {saved.nextAllowedAt && tf(" · 下次允许时间 {0}", formatInterfaceDate(saved.nextAllowedAt))}</p>
    {saved.state === "paused" && <p className="error" role="alert">
      {saved.reason ? t(saved.reason) : t("服务认证失败，已暂停请求。请核对并更新密钥或接入地址，保存后再测试。")}
    </p>}
    {scopeEmpty && <p className="hint">{t("手动处理授权范围为空；自动处理使用工作台里确认的范围。")}</p>}
    <p className="hint">{t("本系统请求计数：30 秒内")}{saved.localWindowUsed}/{saved.shortWindowBudget}{t("，今日")}{saved.localDailyUsed}/{saved.dailyBudget}{t("；服务商剩余额度")}{saved.remoteRemaining === null ? t("未知") : saved.remoteRemaining}{t("。这些数值不是第三方官方配额。")}</p>
    <p className="hint">{t("服务检查：连接")}{diagnosticLabel(diagnostic?.connection)}{t("；候选能力")}{diagnosticLabel(diagnostic?.capability)}
      {diagnostic?.checkedAt && tf(" · 检查于 {0}", formatInterfaceDate(diagnostic.checkedAt))}{t("。")}</p>
    {diagnostic?.detail && <p className="hint">{t("检查详情：")}{t(diagnostic.detail)}</p>}
    <form className="admin-form" onSubmit={async event => {
      event.preventDefault(); setBusy(true); setError(""); setSuccess("");
      try {
        const numbers = Object.fromEntries(limits.map(([key]) => [key, Number(draft[key])]));
        const result = await api<MetadataProviderStatus>(`/admin/metadata/providers/${provider}`, "PATCH", {
          version: saved.version, enabled: draft.enabled,
          baseUrl: provider === "vision" ? draft.baseUrl.trim() || null : null,
          model: provider === "vision" ? draft.model.trim() || null : null,
          apiKeyAction: provider === "danbooru" ? "keep" : draft.apiKeyAction,
          ...(provider !== "danbooru" && draft.apiKeyAction === "replace" ? {apiKey: draft.apiKey} : {}),
          ...numbers,
          allowedAlbumIds: draft.allowedAlbumIds,
          allowedUserIds: draft.allowedUserIds,
        });
        setSaved(result); setDraft(draftFrom(result)); setConflict(false);
        setSuccess(t("设置已保存；之后的任务才会使用新配置。"));
      } catch (reason) {
        if (reason instanceof ApiError && reason.status === 409) setConflict(true);
        setError(reason instanceof ApiError && reason.status === 409
          ? t("设置已在别处更新，当前草稿仍保留。请确认后重新加载。") : (reason as Error).message);
      } finally { setBusy(false); }
    }}>
      {error && <p className="error" role="alert">{error}</p>}
      {success && <p className="success-banner" role="status">{success}</p>}
      {conflict && <button type="button" onClick={() => setConfirmReload(true)}>{t("重新加载最新设置")}</button>}
      <fieldset className="admin-fields" disabled={busy || conflict}>
        <label className="admin-checkbox-label"><input type="checkbox" checked={draft.enabled}
          onChange={event => update({enabled: event.target.checked})} />{t("启用此服务")}</label>
        {provider === "vision" && <>
          <label>{t("Base URL（兼容 /chat/completions）")}<input type="url" maxLength={500}
            placeholder="https://example.com/v1" value={draft.baseUrl}
            onChange={event => update({baseUrl: event.target.value})} /></label>
          <label>{t("模型名称")}<input maxLength={120} placeholder={t("例如：vision-model")} value={draft.model}
            onChange={event => update({model: event.target.value})} /></label>
          <p className="hint">{t("允许 HTTPS，或指向本机的 HTTP。任务会发送缩小图片；接入点必须由管理员信任。")}</p>
        </>}
        {provider === "danbooru" ? <p className="hint">{t("当前 Danbooru 适配器仅使用公开 MD5 查询，不使用 API Key。")}</p> : <><label>{t("API Key 操作")}<select value={draft.apiKeyAction}
          onChange={event => update({apiKeyAction: event.target.value as ProviderDraft["apiKeyAction"], apiKey: ""})}>
          <option value="keep">{t("保持当前密钥")}</option><option value="replace">{t("设置新密钥")}</option><option value="clear">{t("清除密钥")}</option>
        </select></label>
        {draft.apiKeyAction === "replace" && <label>{t("新 API Key")}<input type="password" autoComplete="new-password"
          maxLength={500} required value={draft.apiKey} onChange={event => update({apiKey: event.target.value})} /></label>}</>}
        <details className="metadata-manual-access"><summary>{t("手动处理授权范围")}</summary>
          <p className="hint">{t("仅用于手动任务。自动处理只需在工作台选择一次本人相册范围。")}</p>
          <MetadataScopeSelector userIds={draft.allowedUserIds} albumIds={draft.allowedAlbumIds}
            changeUsers={ids => update({allowedUserIds: ids})} changeAlbums={ids => update({allowedAlbumIds: ids})} />
        </details>
        <div className="metadata-limit-grid">{limits.map(([key, label, min, max]) => <label key={key}>{t(label)}
          <input type="number" min={min} max={max} step={1} required value={draft[key]}
            onChange={event => update({[key]: event.target.value})} /></label>)}</div>
        <p className="hint">{t("间隔、随机附加等待与次数均由本系统实际请求共用，测试也计入；第三方实际额度需以账号为准。这不能保证服务商不会限流。")}</p>
        <div className="actions"><button type="submit" className="primary" disabled={!dirty || busy || testing}>
          {busy ? t("保存中…") : tf("保存{0}设置", t(names[provider]))}</button></div>
      </fieldset>
    </form>
    <div className="metadata-test">
      <p className="hint">{t("检查只用独立合成图片或 MD5，不读取图库素材；可在启用服务前运行，并消耗该服务的共享请求配额。连接通过不代表已得到真实候选。")}</p>
      <div className="actions">{(["connection", "candidate"] as const).map(mode => <button key={mode} type="button"
        disabled={dirty || testing || busy || saved.authPaused || saved.diagnostic?.connection === "not_configured" ||
          ["unconfigured", "paused", "cooldown"].includes(saved.state)}
        onClick={async () => {
          setTesting(true); setError(""); setTestResult("");
          try {
            const result = await api<{detail: string; nextAllowedAt: string | null}>(
              `/admin/metadata/providers/${provider}/diagnostics`, "POST", {confirmTransmission: true, mode});
            setTestResult(`${mode === "connection" ? t("连接检查") : t("候选能力检查")}：${t(result.detail)}` +
              (result.nextAllowedAt ? tf(" 下次可用：{0}。", formatInterfaceDate(result.nextAllowedAt)) : ""));
          } catch (reason) { setError((reason as Error).message); }
          finally {
            try {
              const latest = await api<{items: MetadataProviderStatus[]}>("/admin/metadata/providers");
              const current = latest.items.find(item => item.provider === provider);
              if (current) { setSaved(current); setDraft(draftFrom(current)); }
            } catch { /* Keep the test result visible; the page can be reloaded to refresh usage. */ }
            setTesting(false);
          }
        }}>{testing ? t("检查中…") : mode === "connection" ? t("检查连接") : t("检查真实候选能力")}</button>)}</div>
      {dirty && <p className="hint">{t("请先保存当前修改，再测试已保存的配置。")}</p>}
      {testResult && <p role="status">{testResult}</p>}
    </div>
    {confirmReload && <Modal title={t("重新加载提供者设置")} description={t("重新加载会舍弃此服务当前未保存的修改。")}
      close={() => setConfirmReload(false)}><div className="actions">
        <button type="button" onClick={() => setConfirmReload(false)}>{t("继续编辑")}</button>
        <button type="button" className="primary" onClick={() => { setConfirmReload(false); reload(); }}>{t("舍弃修改并重新加载")}</button>
      </div></Modal>}
  </section>;
}

function FilenameDiagnostic({ initial }: {initial: MetadataProviderStatus}) {
  const [saved, setSaved] = useState(initial);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  return <section className="admin-form metadata-provider" aria-label={t("本地文件名解析检查")}>
    <h2 className="admin-form-subtitle">{t("本地文件名解析")}</h2>
    <p className="hint">{t("留在本站处理，不发送到外部服务。")}</p>
    <p className="hint">{t("候选能力：")}{diagnosticLabel(saved.diagnostic?.capability)}
      {saved.diagnostic?.checkedAt && tf(" · 检查于 {0}", formatInterfaceDate(saved.diagnostic.checkedAt))}{t("。")}</p>
    {saved.diagnostic?.detail && <p className="hint">{t("检查详情：")}{t(saved.diagnostic.detail)}</p>}
    {error && <p className="error" role="alert">{error}</p>}
    <button type="button" disabled={busy} onClick={async () => {
      setBusy(true); setError("");
      try {
        await api(`/admin/metadata/providers/filename/diagnostics`, "POST", {confirmTransmission: true, mode: "candidate"});
        const latest = await api<{items: MetadataProviderStatus[]}>("/admin/metadata/providers");
        const item = latest.items.find(value => value.provider === "filename");
        if (item) setSaved(item);
      } catch (reason) { setError((reason as Error).message); }
      finally { setBusy(false); }
    }}>{busy ? t("检查中…") : t("检查本地候选能力")}</button>
  </section>;
}

export function AdminMetadataSettings({ kind, dirtyChanged }: {
  kind: "ai" | "search"; dirtyChanged: (dirty: boolean) => void;
}) {
  const [items, setItems] = useState<MetadataProviderStatus[] | null>(null);
  const [error, setError] = useState("");
  const [revision, setRevision] = useState(0);
  const dirtyForms = useRef<Record<string, boolean>>({});
  useEffect(() => {
    let active = true;
    setError("");
    api<{items: MetadataProviderStatus[]}>("/admin/metadata/providers")
      .then(result => { if (active) setItems(result.items); })
      .catch(reason => { if (active) setError((reason as Error).message); });
    return () => { active = false; };
  }, [revision]);
  const wanted = kind === "ai" ? ["vision"] : ["danbooru", "saucenao"];
  const mark = (provider: string) => (dirty: boolean) => {
    dirtyForms.current[provider] = dirty;
    dirtyChanged(Object.values(dirtyForms.current).some(Boolean));
  };
  return <section aria-label={kind === "ai" ? t("AI 接入设置") : t("搜图服务设置")}>
    {error && <p className="error" role="alert">{t("提供者设置读取失败：")}{error} <button type="button" onClick={() => setRevision(value => value + 1)}>{t("重试")}</button></p>}
    {!items && !error && <p role="status">{t("正在读取提供者设置…")}</p>}
    {kind === "ai" && items?.find(item => item.provider === "filename") &&
      <FilenameDiagnostic initial={items.find(item => item.provider === "filename")!} />}
    {items?.filter(item => wanted.includes(item.provider)).map(item => <ProviderForm
      key={`${item.provider}:${item.version}`} initial={item} dirtyChanged={mark(item.provider)}
      reload={() => setRevision(value => value + 1)} />)}
  </section>;
}
