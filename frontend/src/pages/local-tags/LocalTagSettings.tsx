import { useEffect, useState } from "react";
import { api, ApiError } from "../../services/api";
import { t, tf, formatInterfaceDate } from "../../locales/i18n";
import { MetadataAlbumSelector } from "../metadata/MetadataAlbumSelector";
import { MetadataScheduleSettings } from "../metadata/MetadataScheduleSettings";
import { Modal } from "../../components/Modal";
import type { LocalTagDraft, LocalTagPolicy, LocalTagPreview } from "../../services/local-tags-api";

export function LocalTagSettings({ dirtyChanged }: {dirtyChanged: (dirty: boolean) => void}) {
  const [policy, setPolicy] = useState<LocalTagPolicy | null>(null);
  const [draft, setDraft] = useState<LocalTagDraft | null>(null);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [busy, setBusy] = useState(false);
  const [revision, setRevision] = useState(0);
  const [activation, setActivation] = useState<LocalTagPreview | null>(null);
  const [control, setControl] = useState<"pause" | "resume" | null>(null);
  const dirty = !!policy && !!draft && JSON.stringify(policy.draft) !== JSON.stringify(draft);
  useEffect(() => { dirtyChanged(dirty); return () => dirtyChanged(false); }, [dirty, dirtyChanged]);
  useEffect(() => {
    let active = true;
    setError("");
    api<LocalTagPolicy>("/admin/local-tags").then(value => {
      if (active) { setPolicy(value); setDraft(structuredClone(value.draft)); }
    }).catch(reason => { if (active) setError((reason as Error).message); });
    return () => { active = false; };
  }, [revision]);
  const update = (patch: Partial<LocalTagDraft>) => {
    setDraft(current => current ? {...current, ...patch} : current);
    setActivation(null); setMessage("");
  };
  const save = async () => {
    if (!policy || !draft) return;
    setBusy(true); setError(""); setMessage("");
    try {
      const result = await api<LocalTagPolicy>("/admin/local-tags", "PATCH", {version: policy.version, draft});
      setPolicy(result); setDraft(structuredClone(result.draft)); setActivation(null);
      setMessage(t("打标草稿已保存；如需运行，请预览并确认启用。"));
    } catch (reason) {
      setError(reason instanceof ApiError && reason.status === 409
        ? t("打标设置已在别处更新，当前草稿仍保留；请核对后重新加载。") : (reason as Error).message);
    } finally { setBusy(false); }
  };
  const preview = async () => {
    if (!policy || dirty) return;
    setBusy(true); setError(""); setActivation(null);
    try { setActivation(await api<LocalTagPreview>("/admin/local-tags/activation-preview", "POST", {version: policy.version})); }
    catch (reason) { setError((reason as Error).message); }
    finally { setBusy(false); }
  };
  const activate = async () => {
    if (!activation) return;
    setBusy(true); setError("");
    try {
      const result = await api<LocalTagPolicy>("/admin/local-tags/activate", "POST", {previewId: activation.previewId, confirm: true});
      setPolicy(result); setDraft(structuredClone(result.draft)); setActivation(null);
      setMessage(t("本地自动打标已启用；历史图片仍需单独预览后排队。"));
    } catch (reason) { setError((reason as Error).message); }
    finally { setBusy(false); }
  };
  const runControl = async () => {
    if (!control) return;
    setBusy(true); setError("");
    try {
      const result = await api<LocalTagPolicy>(`/admin/local-tags/${control}`, "POST", {confirm: true});
      setPolicy(result); setDraft(structuredClone(result.draft));
      setMessage(control === "pause" ? t("本地自动打标已暂停。") : t("本地自动打标已继续。"));
      setControl(null);
    } catch (reason) { setError((reason as Error).message); }
    finally { setBusy(false); }
  };
  return <section className="local-tag-settings" aria-labelledby="local-tag-settings-heading">
    <div className="metadata-section-head"><div><h2 id="local-tag-settings-heading">{t("本地自动打标设置")}</h2>
      <p className="hint">{t("WD 模型只在本站处理本人范围内的图片；标签候选与资料补全任务分别管理。")}</p></div></div>
    {error && <p className="error" role="alert">{error} <button type="button" onClick={() => { if (!dirty || window.confirm(t("舍弃打标草稿并重读设置？"))) setRevision(value => value + 1); }}>{t("重新读取")}</button></p>}
    {message && <p className="success-banner" role="status">{message}</p>}
    {!policy || !draft ? !error && <p role="status">{t("正在读取本地打标设置…")}</p> : <>
      <section className="metadata-section"><h3>{t("本地模型")}</h3>
        <p>{policy.model.id} · {policy.model.release} · {policy.model.device} · {policy.model.license}</p>
        <p className="hint">{t("固定模型版本：")}{policy.model.revision}</p>
        <p role="status" className={policy.model.status === "ready" ? "success-banner" : "error"}>
          {policy.model.status === "ready" ? t("模型文件校验通过，可在本机运行。") : tf("模型尚未就绪：{0}", policy.model.error || t("文件不可用"))}</p>
        <a href={policy.model.sourceUrl} target="_blank" rel="noreferrer">{t("查看模型来源")}</a>
      </section>
      <fieldset className="admin-fields" disabled={busy}>
        <section className="metadata-section"><h3>{t("打标范围")}</h3>
          <p className="hint">{t("仅处理你拥有的已选相册；包含子相册由每项单独决定。")}</p>
          <MetadataAlbumSelector albums={draft.scope.albums} change={albums => update({scope: {albums}})} purpose="local-tags" />
          <label className="admin-checkbox-label"><input type="checkbox" checked={draft.processNewUploads}
            onChange={event => update({processNewUploads: event.target.checked})} />{t("对范围内的新上传图片自动建立打标任务")}</label>
        </section>
        <section className="metadata-section"><h3>{t("候选与审核")}</h3>
          <div className="metadata-time-range"><label>{t("一般标签最低模型分数")}
            <input type="number" min="0.01" max="0.99" step="0.01" value={draft.generalThreshold}
              onChange={event => update({generalThreshold: Number(event.target.value)})} /></label>
            <label>{t("角色标签最低模型分数")}
              <input type="number" min="0.01" max="0.99" step="0.01" value={draft.characterThreshold}
                onChange={event => update({characterThreshold: Number(event.target.value)})} /></label>
            <label>{t("每张最多保留标签")}
              <input type="number" min="1" max="100" step="1" value={draft.maxTags}
                onChange={event => update({maxTags: Number(event.target.value)})} /></label></div>
          <p className="hint">{t("分数是模型输出值，不代表标签正确率；角色标签始终等待人工审核。")}</p>
          <label>{t("审核方式")}<select value={draft.reviewMode} onChange={event => update({reviewMode: event.target.value as LocalTagDraft["reviewMode"]})}>
            <option value="all_manual">{t("全部人工审核")}</option>
            <option value="auto_general">{t("达到阈值的一般标签自动追加；角色标签人工审核")}</option>
          </select></label>
        </section>
        <MetadataScheduleSettings schedule={draft.schedule} readyDelaySeconds={draft.readyDelaySeconds}
          readyJitterSeconds={draft.readyJitterSeconds} changeSchedule={schedule => update({schedule})}
          changeDelay={(readyDelaySeconds, readyJitterSeconds) => update({readyDelaySeconds, readyJitterSeconds})} />
        <div className="actions"><button type="button" className="primary" disabled={!dirty} onClick={() => void save()}>{t("保存打标草稿")}</button>
          <button type="button" disabled={dirty || !draft.scope.albums.length || policy.model.status !== "ready"} onClick={() => void preview()}>{t("预览启用")}</button>
          {policy.enabled && <button type="button" onClick={() => setControl(policy.paused ? "resume" : "pause")}>
            {policy.paused ? t("继续打标") : t("暂停打标")}</button>}</div>
        {dirty && <p className="hint">{t("当前修改尚未保存；离开页面前会提醒。")}</p>}
        {policy.needsConfirmation && <p className="hint">{t("策略已更改；请重新预览并确认启用。")}</p>}
      </fieldset>
    </>}
    {activation && <Modal title={t("确认启用本地自动打标")} description={t("确认后只会对今后符合范围的新图片建立任务；已有图片需单独启动历史处理。")}
      close={() => setActivation(null)}><p>{tf("范围：{0} 本相册；模型 {1}；新上传 {2}。", activation.scope.albums.length,
        activation.modelRevision, activation.newUploads ? t("启用") : t("关闭"))}</p>
      <p>{activation.automaticWrites.length ? t("达到阈值的一般标签会自动追加到正式标签。") : t("所有标签候选都需人工审核。")}</p>
      <p className="hint">{t("预览有效至")}{formatInterfaceDate(activation.expiresAt)}</p>
      <div className="actions"><button type="button" onClick={() => setActivation(null)}>{t("继续编辑")}</button>
        <button type="button" className="primary" disabled={busy} onClick={() => void activate()}>{t("确认启用")}</button></div></Modal>}
    {control && <Modal title={control === "pause" ? t("暂停本地打标") : t("继续本地打标")}
      description={control === "pause" ? t("暂停后不再派发未执行的打标任务，已完成的标签保留。") : t("继续后按已确认的策略、范围和时间处理待执行任务。")}
      close={() => setControl(null)}><div className="actions"><button type="button" onClick={() => setControl(null)}>{t("取消")}</button>
        <button type="button" className="primary" disabled={busy} onClick={() => void runControl()}>{t("确认")}</button></div></Modal>}
  </section>;
}
