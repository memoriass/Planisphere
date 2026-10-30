import { t } from "../../locales/i18n";
import { useEffect, useState } from "react";
import { api, ApiError } from "../../services/api";
import { Modal } from "../../components/Modal";
import { MetadataAlbumSelector } from "./MetadataAlbumSelector";
import { MetadataScheduleSettings } from "./MetadataScheduleSettings";
import type { MetadataActivationPreview, MetadataAutomation, MetadataAutomationDraft, MetadataProviderName, MetadataProviderStatus } from "../../services/metadata-api";
import { effectiveMetadataWrites, metadataDataLabel, metadataProviderNames, metadataWriteLabel } from "./metadata-labels";

const providerOrder: MetadataProviderName[] = ["filename", "danbooru", "saucenao", "vision"];
const providerSending: Record<MetadataProviderName, string> = {
  filename: "留在本站，不向外发送", danbooru: "向 Danbooru 发送原件 MD5",
  saucenao: "向 SauceNAO 发送缩小图片", vision: "向配置的 AI 接入点发送缩小图片",
};

export function MetadataAutomationSettings({ policy, onPolicy, onDirty }: {
  policy: MetadataAutomation;
  onPolicy: (value: MetadataAutomation) => void;
  onDirty: (value: boolean) => void;
}) {
  const [draft, setDraft] = useState<MetadataAutomationDraft>(() => structuredClone(policy.draft));
  const [providers, setProviders] = useState<MetadataProviderStatus[] | null>(null);
  const [providerError, setProviderError] = useState("");
  const [providerRevision, setProviderRevision] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [preview, setPreview] = useState<MetadataActivationPreview | null>(null);
  const [previewScopeReady, setPreviewScopeReady] = useState(false);
  const [savePrompt, setSavePrompt] = useState(false);
  const [reloadPrompt, setReloadPrompt] = useState(false);
  const dirty = JSON.stringify(draft) !== JSON.stringify(policy.draft);

  useEffect(() => { onDirty(dirty); return () => onDirty(false); }, [dirty, onDirty]);
  useEffect(() => {
    let active = true;
    setProviderError("");
    api<{items: MetadataProviderStatus[]}>("/admin/metadata/providers")
      .then(value => { if (active) setProviders(value.items); })
      .catch(() => { if (active) setProviderError(t("服务状态读取失败，请重试。")); });
    return () => { active = false; };
  }, [providerRevision]);

  const update = (value: Partial<MetadataAutomationDraft>) => {
    setDraft(current => ({...current, ...value})); setMessage(""); setPreview(null);
  };
  const selected = (name: MetadataProviderName) => draft.providers.includes(name);
  const providersReady = draft.providers.every(name => name === "filename" || providers?.some(item =>
    item.provider === name && (item.state === "ready" || item.state === "cooldown")));
  const scheduleValid = draft.schedule.mode === "anytime" || !!draft.schedule.timezone.trim() &&
    !!draft.schedule.start && !!draft.schedule.end && draft.schedule.start !== draft.schedule.end &&
    (draft.schedule.mode !== "weekly" || draft.schedule.weekdays.length > 0);
  const delayValid = Number.isInteger(draft.readyDelaySeconds) && draft.readyDelaySeconds >= 0 && draft.readyDelaySeconds <= 86400 &&
    Number.isInteger(draft.readyJitterSeconds) && draft.readyJitterSeconds >= 0 && draft.readyJitterSeconds <= 3600;
  const toggleProvider = (name: MetadataProviderName, checked: boolean) => {
    const providers = providerOrder.filter(item => item === name ? checked : selected(item));
    update({providers, autoApply: {
      ...draft.autoApply,
      ...(!checked && name === "filename" ? {filenameFields: false} : {}),
      ...(!checked && name === "danbooru" ? {exactMd5Source: false} : {}),
      ...(!checked && name === "vision" ? {visionTags: false} : {}),
    }});
  };
  const save = async () => {
    setBusy(true); setError(""); setMessage("");
    try {
      const result = await api<MetadataAutomation>("/admin/metadata/automation", "PATCH", {version: policy.version, draft});
      onPolicy(result); setDraft(structuredClone(result.draft));
      setMessage(result.needsConfirmation ? t("草稿已保存；请重新预览并确认启用。") : result.enabled
        ? t("草稿已保存，自动处理继续按当前确认执行。") : t("草稿已保存。自动处理尚未因此启用。"));
    } catch (reason) {
      setError(reason instanceof ApiError && reason.status === 409
        ? t("设置已在别处更新，当前草稿仍在。请重新加载后核对。") : (reason as Error).message);
    } finally { setBusy(false); }
  };
  const previewActivation = async () => {
    setBusy(true); setError(""); setPreview(null); setPreviewScopeReady(false);
    try {
      setPreview(await api<MetadataActivationPreview>("/admin/metadata/automation/activation-preview", "POST", {version: policy.version}));
    } catch (reason) { setError(reason instanceof ApiError && reason.status === 409
      ? t("设置或服务已更新，草稿仍保留。请重新加载后核对。") : (reason as Error).message); }
    finally { setBusy(false); }
  };

  return <section className="metadata-automation-settings" aria-labelledby="metadata-policy-heading">
    <div className="metadata-section-head"><div><h2 id="metadata-policy-heading">{t("自动处理设置")}</h2>
      <p className="hint">{t("这份策略只处理你自己的相册。保存草稿后，还需单独确认启用。")}</p></div></div>
    {error && <p className="error" role="alert">{error} {error.includes(t("重新加载")) &&
      <button type="button" onClick={() => setReloadPrompt(true)}>{t("重新加载")}</button>}</p>}
    {message && <p className="success-banner" role="status">{message}</p>}
    <div className="metadata-policy-grid">
      <section className="metadata-section" aria-labelledby="metadata-policy-scope">
        <h3 id="metadata-policy-scope">{t("处理哪些相册")}</h3>
        <p className="hint">{t("新上传和历史补齐都使用这一范围，但启用自动处理不会扫描现有图片。")}</p>
        <MetadataAlbumSelector albums={draft.scope.albums} change={albums => update({scope: {albums}})} />
        <label className="metadata-policy-check"><input type="checkbox" checked={draft.processNewUploads}
          onChange={event => update({processNewUploads: event.target.checked})} />{t("新上传的图片处理完成后自动补充")}</label>
      </section>
      <section className="metadata-section" aria-labelledby="metadata-policy-providers">
        <h3 id="metadata-policy-providers">{t("使用哪些服务")}</h3>
        {providerError && <p className="error" role="alert">{providerError} <button type="button" onClick={() => setProviderRevision(value => value + 1)}>{t("重试")}</button></p>}
        {!providers && !providerError && <p role="status">{t("正在读取服务状态…")}</p>}
        {providers && <div className="metadata-policy-providers">{providerOrder.map(name => {
          const provider = providers.find(item => item.provider === name);
          if (!provider) return null;
          const available = name === "filename" || provider.state === "ready" || provider.state === "cooldown";
          return <label key={name} className="metadata-policy-provider"><input type="checkbox" checked={selected(name)}
            disabled={!available && !selected(name)} onChange={event => toggleProvider(name, event.target.checked)} />
            <span><strong>{t(metadataProviderNames[name])}</strong><small>{t(providerSending[name])}</small>
              {!available && <small>{provider.diagnostic?.connection === "not_configured" || provider.state === "unconfigured"
                ? t("尚未配置，请到系统设置填写接入信息")
                : provider.state === "paused" ? t("认证失败，服务已暂停")
                  : t("服务未启用，请到系统设置启用")}</small>}</span></label>;
        })}</div>}
        <p className="hint">{t("服务地址、模型、密钥和测试在系统设置中管理；这里仅选择已就绪的服务。")}</p>
      </section>
      <MetadataScheduleSettings schedule={draft.schedule} readyDelaySeconds={draft.readyDelaySeconds}
        readyJitterSeconds={draft.readyJitterSeconds} changeSchedule={schedule => update({schedule})}
        changeDelay={(readyDelaySeconds, readyJitterSeconds) => update({readyDelaySeconds, readyJitterSeconds})} />
      <section className="metadata-section" aria-labelledby="metadata-policy-writes">
        <h3 id="metadata-policy-writes">{t("审核与自动补充")}</h3>
        <p className="hint">{t("只补空白资料，保留已有人工内容；不确定的来源和相似搜图会留待审核。")}</p>
        <div className="metadata-review-mode" role="group" aria-label={t("审核方式")}>
          <label><input type="radio" name="metadata-review-mode" checked={draft.reviewMode === "all_manual"}
            onChange={() => update({reviewMode: "all_manual"})} />{t("全部人工审核")}</label>
          <label><input type="radio" name="metadata-review-mode" checked={draft.reviewMode === "rules_auto"}
            onChange={() => update({reviewMode: "rules_auto"})} />{t("符合规则自动补充，其余待审核")}</label>
        </div>
        {draft.reviewMode === "rules_auto" && <>
        <button type="button" onClick={() => update({autoApply: {
          filenameFields: selected("filename"), exactMd5Source: selected("danbooru"), visionTags: selected("vision"),
        }})}>{t("使用推荐规则")}</button>
        <label className="metadata-policy-check"><input type="checkbox" checked={selected("filename") && draft.autoApply.filenameFields}
          disabled={!selected("filename")} onChange={event => update({autoApply: {...draft.autoApply, filenameFields: event.target.checked}})} />{t("文件名中明确识别的空白资料")}</label>
        <label className="metadata-policy-check"><input type="checkbox" checked={selected("danbooru") && draft.autoApply.exactMd5Source}
          disabled={!selected("danbooru")} onChange={event => update({autoApply: {...draft.autoApply, exactMd5Source: event.target.checked}})} />{t("精确 MD5 匹配的空白来源资料")}</label>
        <label className="metadata-policy-check"><input type="checkbox" checked={selected("vision") && draft.autoApply.visionTags}
          disabled={!selected("vision")} onChange={event => update({autoApply: {...draft.autoApply, visionTags: event.target.checked}})} />{t("追加 AI 视觉标签")}</label>
        <p className="hint">{t("AI 不会自动填写作者或来源。")}</p>
        <p className="hint">{t("未选用的服务不会执行对应规则；选用后可按需调整。")}</p></>}
      </section>
    </div>
    <div className="metadata-policy-footer"><span>{dirty ? t("有未保存的修改") : policy.needsConfirmation ? t("请重新确认自动处理")
      : policy.enabled ? policy.paused ? t("自动处理已暂停") : t("自动处理已启用") : t("自动处理未启用")}</span>
      <div className="actions"><button type="button" disabled={!dirty || busy || !scheduleValid || !delayValid} onClick={() => policy.active ? setSavePrompt(true) : void save()}>{busy ? t("处理中…") : t("保存草稿")}</button>
        {(!policy.enabled || policy.needsConfirmation) && <button type="button" className="primary"
          disabled={dirty || busy || !draft.scope.albums.length || !providers || !draft.providers.length || !providersReady}
          onClick={previewActivation}>{t("启用自动处理")}</button>}</div></div>
    {preview && <Modal title={t("确认启用自动处理")} description={preview.newUploads
      ? t("确认后，今后符合范围的新上传图片会持续处理；现有图库不会自动扫描。")
      : t("新上传自动处理已关闭；历史补齐仍需单独预览确认。")}
      close={() => setPreview(null)}><div className="metadata-confirm-content">
        <strong>{t("相册范围")}</strong><MetadataAlbumSelector albums={preview.scope.albums} readOnly onReady={setPreviewScopeReady} />
        <p><strong>{t("运行时间：")}</strong>{draft.schedule.mode === "anytime" ? t("随时") : `${draft.schedule.timezone} ${draft.schedule.start}–${draft.schedule.end}`}</p>
        <p><strong>{t("审核方式：")}</strong>{draft.reviewMode === "all_manual" ? t("全部人工审核") : t("符合规则自动补充，其余待审核")}</p>
        <p><strong>{t("新上传：")}</strong>{preview.newUploads ? t("处理完成后自动补充") : t("不自动处理")}</p>
        <strong>{t("服务与发送内容")}</strong>
        <ul>{preview.transmissions.map((item, index) => <li key={`${item.provider}:${index}`}>
          {t(metadataProviderNames[item.provider])} → {item.provider === "filename" ? t("本站") : item.destination}；
          {item.dataCategories.length ? item.dataCategories.map(metadataDataLabel).join("、") : t("仅本地解析，不外发")}
        </li>)}</ul>
        <p><strong>{t("自动写入：")}</strong>{effectiveMetadataWrites(preview.automaticWrites, preview.transmissions.map(item => item.provider)).length
          ? effectiveMetadataWrites(preview.automaticWrites, preview.transmissions.map(item => item.provider)).map(metadataWriteLabel).join("、")
          : t("不自动写入，结果留待审核")}</p>
        <p className="hint">{t("已有人工资料不会被覆盖；冲突和相似匹配会进入待审核。")}</p>
        <div className="actions"><button type="button" onClick={() => setPreview(null)}>{t("返回修改")}</button>
          <button type="button" className="primary" disabled={busy || !previewScopeReady} onClick={async () => {
            setBusy(true); setError("");
            try {
              const result = await api<MetadataAutomation>("/admin/metadata/automation/activate", "POST", {previewId: preview.previewId, confirm: true});
              onPolicy(result); setDraft(structuredClone(result.draft)); setPreview(null);
              setMessage(preview.newUploads ? t("自动处理已启用，今后符合范围的新上传会按此策略处理。")
                : t("策略已确认；新上传自动处理关闭，历史补齐可单独启动。"));
            } catch (reason) { setError(reason instanceof ApiError && reason.status === 409
              ? t("设置或服务已更新，草稿仍保留。请重新加载后核对。") : (reason as Error).message); setPreview(null); }
            finally { setBusy(false); }
          }}>{t("确认启用自动处理")}</button></div>
      </div></Modal>}
    {savePrompt && <Modal title={t("保存自动处理草稿")} description={t("更改处理范围、服务或自动写入规则可能撤销当前确认，并取消尚未执行的旧任务。保存后请核对状态。")}
      close={() => setSavePrompt(false)}><div className="actions"><button type="button" onClick={() => setSavePrompt(false)}>{t("继续编辑")}</button>
        <button type="button" className="primary" disabled={busy} onClick={() => { setSavePrompt(false); void save(); }}>{t("确认保存草稿")}</button></div></Modal>}
    {reloadPrompt && <Modal title={t("重新加载自动处理设置")} description={t("重新加载会舍弃当前未保存的修改。")}
      close={() => setReloadPrompt(false)}><div className="actions"><button type="button" onClick={() => setReloadPrompt(false)}>{t("继续编辑")}</button>
        <button type="button" className="primary" disabled={busy} onClick={async () => {
          setBusy(true);
          try {
            const latest = await api<MetadataAutomation>("/admin/metadata/automation");
            onPolicy(latest); setDraft(structuredClone(latest.draft)); setReloadPrompt(false); setError("");
          } catch { setError(t("重新加载失败，请重试。")); setReloadPrompt(false); }
          finally { setBusy(false); }
        }}>{t("舍弃修改并重读")}</button></div></Modal>}
  </section>;
}
