import { t, tf, formatInterfaceDate } from "../../locales/i18n";
import { useCallback, useEffect, useRef, useState } from "react";
import { api, albumsUrl, type AlbumPage, type MediaDetails } from "../../services/api";
import { Modal } from "../../components/Modal";
import { MetadataAutomationSettings } from "./MetadataAutomationSettings";
import { MetadataAlbumSelector } from "./MetadataAlbumSelector";
import { MetadataBatchReview } from "./MetadataBatchReview";
import { MetadataCandidateReview } from "./MetadataCandidateReview";
import { MetadataManualWorkspace } from "./MetadataManualWorkspace";
import type { MetadataActivity, MetadataAutomation, MetadataBackfill, MetadataBackfillPreview, MetadataJob, MetadataProviderStatus } from "../../services/metadata-api";
import { effectiveMetadataWrites, metadataDataLabel, metadataProviderNames, metadataWriteLabel } from "./metadata-labels";

type ActivityPage = {items: MetadataActivity[]; next: string | number | null};
type ActivityKind = "review" | "failed";
type Action = "pause" | "resume" | "backfill-pause" | "backfill-resume" | "backfill-cancel";

const actionLabels: Record<Action, string> = {
  pause: "暂停自动处理", resume: "继续自动处理", "backfill-pause": "暂停历史补齐",
  "backfill-resume": "继续历史补齐", "backfill-cancel": "取消历史补齐",
};
const backfillLabels: Record<MetadataBackfill["status"], string> = {
  queued: "排队中", running: "正在补齐", draining: "等待已派发任务完成", paused: "已暂停", ready: "已完成",
  completed: "已完成", failed: "部分失败", cancelled: "已取消",
};
const waitingReasons: Record<string, string> = {
  paused: "已暂停", outside_window: "当前不在设定的运行时间段内", provider_paused: "服务已暂停",
  ready_delay: "等待新图就绪后的延迟", provider_cooldown: "等待服务额度",
};

export function MetadataWorkspace({ initialAlbumId, initialMediaId, ownerId, openSettings, dirtyChanged }: {
  initialAlbumId: number | null;
  initialMediaId: number | null;
  ownerId: number;
  openSettings: (section: string) => void;
  dirtyChanged: (dirty: boolean) => void;
}) {
  const [view, setView] = useState<"overview" | "settings" | "manual">("overview");
  const [policy, setPolicy] = useState<MetadataAutomation | null>(null);
  const [policyError, setPolicyError] = useState("");
  const [providers, setProviders] = useState<MetadataProviderStatus[] | null>(null);
  const [providersError, setProvidersError] = useState("");
  const [backfill, setBackfill] = useState<MetadataBackfill | null>(null);
  const [backfillLoaded, setBackfillLoaded] = useState(false);
  const [backfillError, setBackfillError] = useState("");
  const [activity, setActivity] = useState<Record<ActivityKind, ActivityPage | null>>({review: null, failed: null});
  const [activityError, setActivityError] = useState<Record<ActivityKind, string>>({review: "", failed: ""});
  const [scopeName, setScopeName] = useState("");
  const [contextLabel, setContextLabel] = useState("");
  const [contextError, setContextError] = useState(false);
  const [busy, setBusy] = useState(false);
  const [action, setAction] = useState<Action | null>(null);
  const [backfillPreview, setBackfillPreview] = useState<MetadataBackfillPreview | null>(null);
  const [backfillScopeReady, setBackfillScopeReady] = useState(false);
  const [selectedReview, setSelectedReview] = useState<number | null>(null);
  const [selectedReviewIds, setSelectedReviewIds] = useState<string[]>([]);
  const [batchItems, setBatchItems] = useState<MetadataActivity[] | null>(null);
  const [retry, setRetry] = useState<MetadataActivity | null>(null);
  const [retryJob, setRetryJob] = useState<MetadataJob | null>(null);
  const [retryError, setRetryError] = useState("");
  const [confirmRetry, setConfirmRetry] = useState(false);
  const [notice, setNotice] = useState("");
  const [settingsDirty, setSettingsDirty] = useState(false);
  const [pendingView, setPendingView] = useState<"overview" | "manual" | null>(null);
  const expandedActivity = useRef<Record<ActivityKind, boolean>>({review: false, failed: false});

  useEffect(() => { dirtyChanged(settingsDirty); return () => dirtyChanged(false); }, [dirtyChanged, settingsDirty]);

  const loadOverview = useCallback(async (forceActivity = false) => {
    const results = await Promise.allSettled([
      api<MetadataAutomation>("/admin/metadata/automation"),
      api<{items: MetadataProviderStatus[]}>("/admin/metadata/providers"),
      api<MetadataBackfill | null>("/admin/metadata/automation/backfill"),
      expandedActivity.current.review && !forceActivity ? Promise.resolve(null)
        : api<ActivityPage>("/admin/metadata/automation/activity?state=review&limit=8"),
      expandedActivity.current.failed && !forceActivity ? Promise.resolve(null)
        : api<ActivityPage>("/admin/metadata/automation/activity?state=failed&limit=8"),
    ]);
    const [policyResult, providerResult, backfillResult, reviewResult, failedResult] = results;
    if (policyResult.status === "fulfilled") { setPolicy(policyResult.value); setPolicyError(""); }
    else setPolicyError(t("自动处理状态读取失败，请重试。"));
    if (providerResult.status === "fulfilled") { setProviders(providerResult.value.items); setProvidersError(""); }
    else setProvidersError(t("服务状态读取失败，请重试。"));
    if (backfillResult.status === "fulfilled") { setBackfill(backfillResult.value); setBackfillLoaded(true); setBackfillError(""); }
    else setBackfillError(t("历史补齐进度读取失败，请重试。"));
    if (reviewResult.status === "fulfilled" && reviewResult.value && (!expandedActivity.current.review || forceActivity)) {
      setActivity(current => ({...current, review: reviewResult.value})); setActivityError(current => ({...current, review: ""}));
    } else if (reviewResult.status === "rejected") setActivityError(current => ({...current, review: t("待审核清单读取失败，请重试。")}));
    if (failedResult.status === "fulfilled" && failedResult.value && (!expandedActivity.current.failed || forceActivity)) {
      setActivity(current => ({...current, failed: failedResult.value})); setActivityError(current => ({...current, failed: ""}));
    } else if (failedResult.status === "rejected") setActivityError(current => ({...current, failed: t("失败清单读取失败，请重试。")}));
  }, []);

  useEffect(() => { void loadOverview(); }, [loadOverview]);
  useEffect(() => {
    if (view !== "overview") return;
    const timer = window.setInterval(() => { void loadOverview(); }, 15000);
    return () => window.clearInterval(timer);
  }, [loadOverview, view]);
  useEffect(() => {
    let active = true;
    const albums = policy?.needsConfirmation ? policy.draft.scope.albums
      : policy?.active?.scope.albums || policy?.draft.scope.albums || [];
    setScopeName("");
    if (!albums.length) return;
    Promise.all(albums.map(item => api<AlbumPage>(albumsUrl(item.albumId, "mine"))))
      .then(results => { if (active) setScopeName(results.map(result => result.canEdit
        ? result.path.map(part => part.name).join(" / ") : t("不可用相册")).join("、")); })
      .catch(() => { /* The policy status still shows an actionable scope error. */ });
    return () => { active = false; };
  }, [JSON.stringify(policy?.active?.scope.albums), JSON.stringify(policy?.draft.scope.albums)]);
  useEffect(() => {
    let active = true;
    setContextLabel(""); setContextError(false);
    if (!initialMediaId && !initialAlbumId) return;
    const request = initialMediaId
      ? api<MediaDetails>(`/media/${initialMediaId}/details?scope=mine`)
          .then(value => { if (!value.canEdit || initialAlbumId && value.albumId !== initialAlbumId) throw new Error(t("无权处理"));
            return tf("作品：{0}", value.displayTitle || value.name); })
      : api<AlbumPage>(albumsUrl(initialAlbumId, "mine"))
          .then(value => { if (!value.canEdit) throw new Error(t("无权处理"));
            return tf("相册：{0}", value.path.map(part => part.name).join(" / ")); });
    request.then(value => { if (active) setContextLabel(value); })
      .catch(() => { if (active) setContextError(true); });
    return () => { active = false; };
  }, [initialAlbumId, initialMediaId]);
  useEffect(() => {
    let active = true;
    setRetryJob(null); setRetryError("");
    if (!retry) return;
    api<MetadataJob>(`/admin/metadata/jobs/${retry.jobId}`)
      .then(result => { if (active) setRetryJob(result); })
      .catch(() => { if (active) setRetryError(t("失败任务详情读取失败，请重试。")); });
    return () => { active = false; };
  }, [retry?.jobId]);

  const unreadyProvider = (policy?.active?.providers || policy?.draft.providers)?.find(name => name !== "filename" &&
    providers?.some(item => item.provider === name && ["disabled", "unconfigured", "paused"].includes(item.state)));
  const waitingProvider = providers?.find(item => policy?.active?.providers.includes(item.provider) && item.state === "cooldown");
  const backfillActive = !!backfill && ["running", "paused", "draining"].includes(backfill.status);
  const status = !policy ? t("正在读取") : !policy.draft.scope.albums.length ? t("待配置")
    : policy.needsConfirmation ? t("待确认启用") : !policy.enabled ? t("未启用")
      : policy.paused ? t("已暂停") : unreadyProvider ? t("服务待配置")
        : policy.runtime?.waitingReason ? t(waitingReasons[policy.runtime.waitingReason]) || t("等待执行") : waitingProvider ? t("额度等待") : t("自动处理中");
  const scope = policy?.needsConfirmation ? policy.draft.scope : policy?.active?.scope || policy?.draft.scope;
  const selectedActivities = activity.review?.items.filter(item => selectedReviewIds.includes(item.id)) || [];
  const changeView = (target: "overview" | "manual") => {
    if (settingsDirty) { setPendingView(target); return; }
    setView(target);
  };
  const runAction = async (value: Action) => {
    setBusy(true); setNotice("");
    try {
      if (value === "pause" || value === "resume") {
        setPolicy(await api<MetadataAutomation>(`/admin/metadata/automation/${value}`, "POST", {confirm: true}));
      } else if (backfill) {
        const operation = value.slice("backfill-".length);
        setBackfill(await api<MetadataBackfill>(`/admin/metadata/automation/backfill/${backfill.id}/${operation}`, "POST", {confirm: true}));
      }
      setAction(null); await loadOverview();
    } catch (reason) { setNotice(tf("操作未完成：{0}", (reason as Error).message)); setAction(null); }
    finally { setBusy(false); }
  };
  const loadMore = async (kind: ActivityKind) => {
    const next = activity[kind]?.next;
    if (!next) return;
    setActivityError(current => ({...current, [kind]: ""}));
    try {
      const result = await api<ActivityPage>(`/admin/metadata/automation/activity?state=${kind}&limit=8&after=${encodeURIComponent(next)}`);
      expandedActivity.current[kind] = true;
      setActivity(current => ({...current, [kind]: {items: [...(current[kind]?.items || []), ...result.items], next: result.next}}));
    } catch { setActivityError(current => ({...current, [kind]: t("更多记录读取失败，请重试。")})); }
  };

  return <section className="metadata-page metadata-operations" aria-labelledby="metadata-heading">
    <header className="metadata-operations-header"><div><h1 id="metadata-heading">{t("元数据补充")}</h1>
      <p>{t("新图片按已确认的策略处理；只在需要核对或处理失败时介入。")}</p></div>
      {view !== "overview" && <button type="button" onClick={() => changeView("overview")}>{t("返回工作台")}</button>}</header>
    {view === "settings" && policy ? <MetadataAutomationSettings policy={policy}
      onPolicy={value => { setPolicy(value); setNotice(""); }} onDirty={setSettingsDirty} />
      : view === "manual" ? <MetadataManualWorkspace initialAlbumId={initialAlbumId} initialMediaId={initialMediaId}
        ownerId={ownerId} openSettings={openSettings} /> : <>
      {policyError && <p className="error" role="alert">{policyError} <button type="button" onClick={() => void loadOverview()}>{t("重试")}</button></p>}
      {!policy && !policyError && <p role="status">{t("正在读取自动处理状态…")}</p>}
      {(contextLabel || contextError) && <div className="metadata-ops-context"><span>{contextLabel || t("带入的作品不在本人可处理范围")}</span>
        <button type="button" onClick={() => changeView("manual")}>{contextLabel ? t("手动处理这项内容") : t("选择本人相册")}</button></div>}
      {policy && <>
        <section className="metadata-ops-status" aria-label={t("自动处理状态")}><div>
          <span className="metadata-ops-eyebrow">{t("自动处理")}</span><strong>{status}</strong>
          <p>{scope?.albums.length ? scopeName || tf("已选择 {0} 本相册", scope.albums.length) : t("尚未选择相册范围")}
            {policy.enabled && policy.active?.processNewUploads ? t(" · 新上传持续处理") : t(" · 新上传未自动处理")}</p>
          {policy.runtime && <p>{t("运行时区：")}{policy.runtime.timezone}
            {policy.runtime.nextRunAt && tf(" · 预计下次处理 {0}", formatInterfaceDate(policy.runtime.nextRunAt))}
            {policy.runtime.nextWindowAt && tf(" · 下次运行窗口 {0}", formatInterfaceDate(policy.runtime.nextWindowAt))}</p>}
          {waitingProvider?.nextAllowedAt && <p>{t("服务等待至")}{formatInterfaceDate(waitingProvider.nextAllowedAt)}{t("后继续。")}</p>}
        </div><div className="metadata-ops-actions">
          <button type="button" className="primary" onClick={() => setView("settings")}>{t("自动处理设置")}</button>
          <button type="button" disabled={busy || backfillActive || !policy.enabled || policy.paused || policy.needsConfirmation} onClick={async () => {
            setBusy(true); setNotice("");
            try { setBackfillScopeReady(false); setBackfillPreview(await api<MetadataBackfillPreview>("/admin/metadata/automation/backfill/preview", "POST", {version: policy.version})); }
            catch (reason) { setNotice(tf("无法预览历史补齐：{0}", (reason as Error).message)); }
            finally { setBusy(false); }
          }}>{t("补齐历史资料")}</button>
          {policy.enabled && policy.active && <button type="button" disabled={busy || policy.needsConfirmation} onClick={() => setAction(policy.paused ? "resume" : "pause")}>
            {policy.paused ? t("继续") : t("暂停")}</button>}
        </div></section>
        {(policy.needsConfirmation || unreadyProvider || providersError) && <p className="metadata-ops-alert" role="status">
          {policy.needsConfirmation ? t("处理范围或服务已变更，请重新确认启用。")
            : unreadyProvider ? t("所选服务尚未就绪，自动处理会等待配置。") : providersError}
          <button type="button" onClick={() => policy.needsConfirmation ? setView("settings")
            : unreadyProvider ? openSettings(unreadyProvider === "vision" ? "metadata-ai" : "metadata-search") : void loadOverview()}>
            {providersError && !unreadyProvider && !policy.needsConfirmation ? t("重试") : t("前往设置")}</button></p>}
        {notice && <p className="error" role="alert">{notice}</p>}
        <div className="metadata-ops-summary" aria-label={t("处理概况")}>
          <div><span>{t("待处理")}</span><strong>{policy.summary.queued + policy.summary.running}</strong></div>
          <div><span>{t("处理完成")}</span><strong>{policy.summary.ready}</strong></div>
          <div><span>{t("待审核")}</span><strong>{policy.summary.review}</strong></div>
          <div><span>{t("失败")}</span><strong>{policy.summary.failed}</strong></div>
        </div>
        <p className="metadata-ops-footnote">{tf("处理数按服务步骤计，待审核按候选计；完成不等于写回。无匹配结果 {0} 项。", policy.summary.empty)}</p>
      </>}
      <section className="metadata-section metadata-ops-backfill" aria-labelledby="metadata-backfill-heading">
        <div className="metadata-section-head"><h2 id="metadata-backfill-heading">{t("历史补齐")}</h2>
          {backfill && <span className="metadata-ops-state">{t(backfillLabels[backfill.status]) || t("处理中")}</span>}</div>
        {backfillError && <p className="error" role="alert">{backfillError} <button type="button" onClick={() => void loadOverview()}>{t("重试")}</button></p>}
        {!backfillLoaded && !backfillError && <p role="status">{t("正在读取历史补齐进度…")}</p>}
        {backfillLoaded && !backfill && !backfillError && <p className="hint">{t("未开始历史补齐。自动处理启用后也不会扫描已有图片。")}</p>}
        {backfill && <><p>{tf("已完成 {0} / {1}；已派发 {2}，失败 {3}。", backfill.completed, backfill.total, backfill.queued, backfill.failed)}</p>
          <progress max={Math.max(1, backfill.total)} value={backfill.completed} aria-label={t("历史补齐进度")} />
          <div className="actions">{["running", "draining"].includes(backfill.status) && <button type="button" onClick={() => setAction("backfill-pause")}>{t("暂停剩余处理")}</button>}
            {backfill.status === "paused" && <button type="button" onClick={() => setAction("backfill-resume")}>{t("继续批次")}</button>}
            {["running", "paused", "draining"].includes(backfill.status) && <button type="button" onClick={() => setAction("backfill-cancel")}>{t("取消未处理部分")}</button>}</div></>}
      </section>
      <div className="metadata-ops-queues">{(["review", "failed"] as const).map(kind => <section className="metadata-section" key={kind}
        aria-labelledby={`metadata-${kind}-heading`}><div className="metadata-section-head"><h2 id={`metadata-${kind}-heading`}>{kind === "review" ? t("待审核") : t("处理失败")}</h2>
          {kind === "review" && <button type="button" disabled={!selectedActivities.length} onClick={() => setBatchItems(selectedActivities)}>{tf("批量审核（已选 {0} / 最多 20 项）", selectedActivities.length)}</button>}</div>
        {activityError[kind] && <p className="error" role="alert">{activityError[kind]} <button type="button" onClick={() => void loadOverview(true)}>{t("重试")}</button></p>}
        {!activity[kind] && !activityError[kind] && <p role="status">{t("正在读取清单…")}</p>}
        {activity[kind] && !activity[kind]?.items.length && <p className="hint">{kind === "review" ? t("目前没有待审核的结果。") : t("目前没有失败项。")}</p>}
        <div className="metadata-ops-activity">{activity[kind]?.items.map(item => <div className="metadata-activity-row" key={item.id}>
          {kind === "review" && <input type="checkbox" aria-label={tf("选择审核 {0}", item.mediaName || t(metadataProviderNames[item.provider]))}
            checked={selectedReviewIds.includes(item.id)} disabled={!selectedReviewIds.includes(item.id) && selectedReviewIds.length >= 20}
            onChange={event => setSelectedReviewIds(ids => event.target.checked ? [...ids, item.id] : ids.filter(id => id !== item.id))} />}
          <button type="button" onClick={() => kind === "review" ? setSelectedReview(item.mediaId) : setRetry(item)}>
            <strong>{kind === "review" ? t("查看待审核结果") : t("查看失败任务")}</strong>
            <span>{item.mediaName ? `${item.mediaName} · ` : ""}{t(metadataProviderNames[item.provider])} · {formatInterfaceDate(item.createdAt)}</span>
          </button></div>)}</div>
        {activity[kind]?.next && <button type="button" className="metadata-more" onClick={() => void loadMore(kind)}>{t("查看更多")}</button>}
      </section>)}</div>
      {selectedReview && <MetadataCandidateReview key={selectedReview} mediaId={selectedReview} onChanged={() => void loadOverview(true)} />}
      {batchItems && <MetadataBatchReview activities={batchItems} close={() => setBatchItems(null)}
        complete={() => { setSelectedReviewIds([]); void loadOverview(true); }} />}
      {retry && <section className="metadata-section" aria-label={t("失败处理")}><div className="metadata-section-head"><h2>{t("失败处理")}</h2>
        <button type="button" onClick={() => setRetry(null)}>{t("关闭")}</button></div>
        <p>{t(metadataProviderNames[retry.provider])}{t("的处理没有完成。")}{retry.error || t("可在服务设置中检查状态。")}</p>
        {retryError && <p className="error" role="alert">{retryError} <button type="button" onClick={() => {
          setRetryError(""); api<MetadataJob>(`/admin/metadata/jobs/${retry.jobId}`)
            .then(setRetryJob).catch(() => setRetryError(t("任务详情仍无法读取，请稍后重试。")));
        }}>{t("重试读取")}</button></p>}
        {!retryJob && !retryError && <p role="status">{t("正在读取任务详情…")}</p>}
        {retryJob && <><p>{t("此任务共有")}{retryJob.failed}{t("个失败步骤；重试会处理此任务的全部失败项。")}</p>
          <p className="hint">{t("涉及服务：")}{retryJob.providers.map(name => t(metadataProviderNames[name])).join("、")}</p>
          <button type="button" disabled={!retryJob.failed} onClick={() => setConfirmRetry(true)}>{t("重试该任务的失败项")}</button></>}
        {confirmRetry && <Modal title={t("确认重试失败项")} description={t("重试可能再次向已确认的服务发送数据，仍受当前预算限制。")}
          close={() => setConfirmRetry(false)}><div className="actions"><button type="button" onClick={() => setConfirmRetry(false)}>{t("取消")}</button>
            <button type="button" className="primary" disabled={busy} onClick={async () => {
              setBusy(true); setNotice("");
              try { await api(`/admin/metadata/jobs/${retry.jobId}/retry`, "POST", {confirm: true}); setRetry(null); setConfirmRetry(false); await loadOverview(); }
              catch (reason) { setNotice(tf("重试未完成：{0}", (reason as Error).message)); setConfirmRetry(false); }
              finally { setBusy(false); }
            }}>{t("确认重试")}</button></div></Modal>}</section>}
      <div className="metadata-ops-manual"><span>{t("需要只处理一张作品或当前相册？")}</span>
        <button type="button" onClick={() => changeView("manual")}>{t("打开手动处理")}</button></div>
    </>}
    {action && <Modal title={t(actionLabels[action])} description={action === "backfill-cancel"
      ? t("取消后不再处理剩余图片，已完成的结果会保留。")
      : action === "backfill-pause" ? t("暂停后，尚未执行的图片不会继续处理或外传；已完成的结果会保留。")
        : action === "pause" ? t("暂停后不再派发自动处理；尚未执行的图片不会继续外传。")
          : t("将按已确认的范围和服务继续处理剩余图片。")} close={() => setAction(null)}>
      <div className="actions"><button type="button" onClick={() => setAction(null)}>{t("返回")}</button>
        <button type="button" className="primary" disabled={busy} onClick={() => void runAction(action)}>{t("确认")}{t(actionLabels[action])}</button></div></Modal>}
    {backfillPreview && <Modal title={t("确认补齐历史资料")} description={t("这只处理预览范围内的现有图片；今后的新上传由自动处理策略单独管理。")}
      close={() => setBackfillPreview(null)}><div className="metadata-confirm-content">
      <strong>{t("范围")}</strong><MetadataAlbumSelector albums={backfillPreview.scope.albums} readOnly onReady={setBackfillScopeReady} />
      <p><strong>{t("匹配：")}</strong>{backfillPreview.matchedCount}{t("张，其中可处理")}{backfillPreview.readyCount}{t("张。后台会持续分批完成，不需要重复点选。")}</p>
      <strong>{t("服务与发送内容")}</strong><ul>{backfillPreview.transmissions.map((item, index) => <li key={`${item.provider}:${index}`}>
        {t(metadataProviderNames[item.provider])} → {item.provider === "filename" ? t("本站") : item.destination}；
        {item.dataCategories.length ? item.dataCategories.map(metadataDataLabel).join("、") : t("仅本地解析，不外发")}
      </li>)}</ul>
      <p><strong>{t("自动写入：")}</strong>{effectiveMetadataWrites(backfillPreview.automaticWrites, backfillPreview.transmissions.map(item => item.provider)).length
        ? effectiveMetadataWrites(backfillPreview.automaticWrites, backfillPreview.transmissions.map(item => item.provider)).map(metadataWriteLabel).join("、")
        : t("不自动写入，结果留待审核")}</p>
      <div className="actions"><button type="button" onClick={() => setBackfillPreview(null)}>{t("取消")}</button>
        <button type="button" className="primary" disabled={busy || !backfillScopeReady} onClick={async () => {
          setBusy(true); setNotice("");
          try {
            setBackfill(await api<MetadataBackfill>("/admin/metadata/automation/backfill", "POST", {previewId: backfillPreview.previewId, confirm: true}));
            setBackfillPreview(null); await loadOverview();
          } catch (reason) { setNotice(tf("历史补齐未开始：{0}", (reason as Error).message)); setBackfillPreview(null); }
          finally { setBusy(false); }
        }}>{t("确认补齐历史资料")}</button></div>
      </div></Modal>}
    {pendingView && <Modal title={t("未保存的自动处理设置")} description={t("离开前可继续编辑或舍弃当前草稿修改。")}
      close={() => setPendingView(null)}><div className="actions"><button type="button" onClick={() => setPendingView(null)}>{t("继续编辑")}</button>
        <button type="button" className="primary" onClick={() => { setSettingsDirty(false); setView(pendingView); setPendingView(null); }}>{t("舍弃修改并离开")}</button></div></Modal>}
  </section>;
}
