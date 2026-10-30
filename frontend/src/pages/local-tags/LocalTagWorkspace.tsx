import { useCallback, useEffect, useState } from "react";
import { api } from "../../services/api";
import { formatInterfaceDate, formatInterfaceNumber, t, tf } from "../../locales/i18n";
import { Modal } from "../../components/Modal";
import type { LocalTagBackfill, LocalTagBackfillPreview, LocalTagMedia, LocalTagPolicy, LocalTagTask } from "../../services/local-tags-api";

type TaskPage = {items: LocalTagTask[]; next: string | null};
type Decision = "accept" | "reject";
type ReviewResult = {candidateId: number; status: string; error?: string};
const taskStatus = (value: string) => ({queued: t("排队中"), running: t("处理中"), ready: t("已完成"), completed: t("已完成"),
  failed: t("失败"), paused: t("已暂停"), cancelled: t("已取消"), applied: t("已应用"),
  rejected: t("已拒绝"), no_change: t("无变化")})[value] || value;
const controlLabel = (value: "pause" | "resume" | "cancel") =>
  value === "pause" ? t("暂停") : value === "resume" ? t("继续") : t("取消");

export function LocalTagWorkspace({ initialMediaId, openSettings, openArtwork }: {
  initialMediaId: number | null; openSettings: () => void; openArtwork: (id: number) => void;
}) {
  const [policy, setPolicy] = useState<LocalTagPolicy | null>(null);
  const [backfill, setBackfill] = useState<LocalTagBackfill | null>(null);
  const [filter, setFilter] = useState<"review" | "failed" | "recent">("review");
  const [page, setPage] = useState<TaskPage | null>(null);
  const [selectedMedia, setSelectedMedia] = useState<number | null>(initialMediaId);
  const [media, setMedia] = useState<LocalTagMedia | null>(null);
  const [decisions, setDecisions] = useState<Record<number, Decision>>({});
  const [results, setResults] = useState<ReviewResult[]>([]);
  const [preview, setPreview] = useState<LocalTagBackfillPreview | null>(null);
  const [control, setControl] = useState<"pause" | "resume" | "cancel" | null>(null);
  const [confirmReview, setConfirmReview] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [revision, setRevision] = useState(0);
  const load = useCallback(async () => {
    const settled = await Promise.allSettled([
      api<LocalTagPolicy>("/admin/local-tags"),
      api<LocalTagBackfill | null>("/admin/local-tags/backfill"),
      api<TaskPage>(`/admin/local-tags/tasks?state=${filter}&limit=20`),
    ]);
    if (settled[0].status === "fulfilled") setPolicy(settled[0].value);
    if (settled[1].status === "fulfilled") setBackfill(settled[1].value);
    if (settled[2].status === "fulfilled") setPage(settled[2].value);
    const failure = settled.find(item => item.status === "rejected");
    setError(failure?.status === "rejected" ? (failure.reason as Error).message : "");
  }, [filter]);
  useEffect(() => { void load(); }, [load, revision]);
  useEffect(() => {
    if (!selectedMedia) { setMedia(null); setDecisions({}); setResults([]); return; }
    let active = true;
    setError(""); setMedia(null); setDecisions({}); setResults([]);
    api<LocalTagMedia>(`/admin/local-tags/media/${selectedMedia}`)
      .then(value => { if (active) setMedia(value); })
      .catch(reason => { if (active) setError((reason as Error).message); });
    return () => { active = false; };
  }, [selectedMedia, revision]);
  const startPreview = async () => {
    if (!policy) return;
    setBusy(true); setError(""); setPreview(null);
    try { setPreview(await api<LocalTagBackfillPreview>("/admin/local-tags/backfill/preview", "POST", {version: policy.version})); }
    catch (reason) { setError((reason as Error).message); }
    finally { setBusy(false); }
  };
  const startBackfill = async () => {
    if (!preview) return;
    setBusy(true); setError("");
    try {
      setBackfill(await api<LocalTagBackfill>("/admin/local-tags/backfill", "POST", {previewId: preview.previewId, confirm: true}));
      setPreview(null); setMessage(t("历史打标已排队；进度会在本页更新。")); setRevision(value => value + 1);
    } catch (reason) { setError((reason as Error).message); }
    finally { setBusy(false); }
  };
  const controlBackfill = async () => {
    if (!backfill || !control) return;
    setBusy(true); setError("");
    try {
      setBackfill(await api<LocalTagBackfill>(`/admin/local-tags/backfill/${backfill.id}/${control}`, "POST", {confirm: true}));
      setControl(null); setRevision(value => value + 1);
    } catch (reason) { setError((reason as Error).message); }
    finally { setBusy(false); }
  };
  const choices = Object.entries(decisions).map(([candidateId, decision]) => ({candidateId: Number(candidateId), decision}));
  const review = async () => {
    if (!choices.length || choices.length > 20) return;
    setBusy(true); setError(""); setResults([]);
    try {
      const response = await api<{items: ReviewResult[]}>("/admin/local-tags/candidates/batch", "POST", {confirm: true, actions: choices});
      setResults(response.items); setDecisions({}); setConfirmReview(false);
      if (selectedMedia) setMedia(await api<LocalTagMedia>(`/admin/local-tags/media/${selectedMedia}`));
      void load();
    } catch (reason) { setError((reason as Error).message); }
    finally { setBusy(false); }
  };
  return <section className="metadata-page local-tag-workspace" aria-labelledby="local-tag-heading">
    <header className="metadata-operations-header"><div><h1 id="local-tag-heading">{t("本地自动打标")}</h1>
      <p>{t("使用本机 WD 模型建立标签候选；正式标签进入现有分类搜索，资料补全独立运行。")}</p></div>
      <button type="button" onClick={openSettings}>{t("打开打标设置")}</button></header>
    {error && <p className="error banner" role="alert">{error}<button type="button" onClick={() => setRevision(value => value + 1)}>{t("重试")}</button></p>}
    {message && <p className="success-banner" role="status">{message}</p>}
    {!policy && !error && <p role="status">{t("正在读取打标状态…")}</p>}
    {policy && <>
      <section className="metadata-section"><div className="metadata-section-head"><h2>{t("模型与策略")}</h2>
        <button type="button" onClick={() => setRevision(value => value + 1)}>{t("刷新")}</button></div>
        <p>{policy.model.id} · {policy.model.release} · {policy.model.device} · {policy.model.status === "ready" ? t("已就绪") : t("不可用")}</p>
        {policy.model.error && <p className="error" role="alert">{policy.model.error}</p>}
        <p className="hint">{tf("模型版本 {0}；策略 {1}。", policy.model.revision,
          policy.enabled ? policy.paused ? t("已暂停") : t("运行中") : t("未启用"))}</p>
        <div className="local-tag-summary">{(["queued", "running", "review", "failed", "ready"] as const).map((key, index) =>
          <div key={key}><span>{[t("待处理"), t("处理中"), t("待审核"), t("失败"), t("已完成")][index]}</span>
            <strong>{policy.summary[key]}</strong></div>)}</div>
      </section>
      <section className="metadata-section"><div className="metadata-section-head"><h2>{t("历史图片打标")}</h2>
        <button type="button" disabled={busy || !policy.enabled || policy.paused} onClick={() => void startPreview()}>{t("预览历史范围")}</button></div>
        <p className="hint">{t("启用新图处理不会扫描已有图片；历史任务需要单独预览与确认。")}</p>
        {backfill ? <><p>{tf("已排队 {0} / {1}；完成 {2}，失败 {3}。", backfill.queued, backfill.total, backfill.completed, backfill.failed)}</p>
          <progress max={Math.max(1, backfill.total)} value={backfill.completed} aria-label={t("历史打标进度")} />
          <p className="hint">{tf("历史批次状态：{0}", taskStatus(backfill.status))}</p>
          <div className="actions">{backfill.status === "running" && <button type="button" onClick={() => setControl("pause")}>{t("暂停剩余任务")}</button>}
            {backfill.status === "paused" && <button type="button" onClick={() => setControl("resume")}>{t("继续剩余任务")}</button>}
            {["running", "paused"].includes(backfill.status) && <button type="button" onClick={() => setControl("cancel")}>{t("取消未处理任务")}</button>}</div></>
          : <p className="hint">{t("尚未建立历史打标批次。")}</p>}
      </section>
    </>}
    <section className="metadata-section"><div className="metadata-section-head"><h2>{t("打标任务")}</h2>
      <div className="local-tag-filters" role="group" aria-label={t("任务筛选")}>{(["review", "failed", "recent"] as const).map((value, index) =>
        <button key={value} type="button" aria-pressed={filter === value} onClick={() => { setFilter(value); setPage(null); }}>
          {[t("待审核"), t("失败"), t("最近任务")][index]}</button>)}</div></div>
      {!page && !error && <p role="status">{t("正在读取打标任务…")}</p>}
      {page && !page.items.length && <p className="hint">{t("当前筛选下没有打标任务。")}</p>}
      <div className="local-tag-tasks">{page?.items.map(item => <button type="button" key={item.id}
        aria-pressed={selectedMedia === item.mediaId} onClick={() => setSelectedMedia(item.mediaId)}>
        <strong>{item.mediaName}</strong><span>{taskStatus(item.status)} · {formatInterfaceNumber(item.candidateCount)} {t("个候选")} · {formatInterfaceDate(item.createdAt)}</span>
        {item.error && <small className="error">{item.error}</small>}</button>)}</div>
      {page?.next && <button type="button" onClick={async () => {
        setBusy(true); setError("");
        try { const more = await api<TaskPage>(`/admin/local-tags/tasks?state=${filter}&limit=20&after=${encodeURIComponent(page.next!)}`);
          setPage({items: [...page.items, ...more.items], next: more.next}); }
        catch (reason) { setError((reason as Error).message); }
        finally { setBusy(false); }
      }} disabled={busy}>{t("加载更多")}</button>}
    </section>
    {selectedMedia && <section className="metadata-section local-tag-review" aria-labelledby="local-tag-review-heading">
      <div className="metadata-section-head"><h2 id="local-tag-review-heading">{tf("作品 #{0} 的打标候选", selectedMedia)}</h2>
        <div className="actions"><button type="button" onClick={() => openArtwork(selectedMedia)}>{t("查看作品")}</button>
          <button type="button" onClick={() => setSelectedMedia(null)}>{t("关闭")}</button></div></div>
      {!media && !error && <p role="status">{t("正在读取作品标签…")}</p>}
      {media && <><p className="hint">{t("正式标签：")}{media.tags.length ? media.tags.map(item => `${item.name} (${t(item.categoryName)})`).join(" · ") : t("尚无")}</p>
        <p className="hint">{t("分数是模型输出值，不代表正确率；未审核候选不会进入公开搜索。")}</p>
        <div className="local-tag-candidates">{media.candidates.map(item => <div key={item.id} className="local-tag-candidate">
          <div><strong>#{item.name}</strong><small>{item.category === "character" ? t("角色") : t("一般")} · {formatInterfaceNumber(Math.round(item.score * 100))}% · {item.modelRevision}</small></div>
          {item.status === "pending" ? <div className="local-tag-decision" role="group" aria-label={tf("审核 {0}", item.name)}>
            <button type="button" aria-pressed={decisions[item.id] === "accept"} onClick={() => setDecisions(current => ({...current, [item.id]: "accept"}))}>{t("接受")}</button>
            <button type="button" aria-pressed={decisions[item.id] === "reject"} onClick={() => setDecisions(current => ({...current, [item.id]: "reject"}))}>{t("拒绝")}</button>
            {decisions[item.id] && <button type="button" onClick={() => setDecisions(current => { const next = {...current}; delete next[item.id]; return next; })}>{t("清除选择")}</button>}
          </div> : <span>{item.status === "applied" ? t("已应用") : item.status === "rejected" ? t("已拒绝") : t("无变化")}</span>}
        </div>)}</div>
        {!media.candidates.length && <p className="hint">{t("此作品暂无打标候选。")}</p>}
        {!!choices.length && <button type="button" className="primary" disabled={choices.length > 20 || busy}
          onClick={() => setConfirmReview(true)}>{tf("审核所选 {0} 个标签", choices.length)}</button>}
        {choices.length > 20 && <p className="error" role="alert">{t("每次最多审核 20 个候选。")}</p>}
        {!!results.length && <div role="status" className="local-tag-results">{results.map(item => <p key={item.candidateId}>
          #{item.candidateId}: {taskStatus(item.status)}{item.error ? ` · ${item.error}` : ""}</p>)}</div>}
      </>}
    </section>}
    {preview && <Modal title={t("确认历史图片打标")} description={t("此操作会为快照范围内已有图片排队，不会改变原图或与资料补全合并。")}
      close={() => setPreview(null)}><p>{tf("将处理 {0} 张就绪图片；范围 {1} 本相册；模型 {2}。", preview.readyCount, preview.scope.albums.length, preview.modelRevision)}</p>
      <p className="hint">{t("预览有效至")}{formatInterfaceDate(preview.expiresAt)}</p>
      <div className="actions"><button type="button" onClick={() => setPreview(null)}>{t("取消")}</button>
        <button type="button" className="primary" disabled={busy} onClick={() => void startBackfill()}>{t("确认排队")}</button></div></Modal>}
    {control && <Modal title={t("确认历史任务操作")} description={tf("将对当前历史批次执行 {0}；已完成的标签不会移除。", controlLabel(control))}
      close={() => setControl(null)}><div className="actions"><button type="button" onClick={() => setControl(null)}>{t("取消")}</button>
        <button type="button" className="primary" disabled={busy} onClick={() => void controlBackfill()}>{t("确认")}</button></div></Modal>}
    {confirmReview && <Modal title={t("确认标签审核")} description={tf("将接受 {0} 个、拒绝 {1} 个候选；接受项会追加正式标签，拒绝项不会在相同模型版本重新补回。",
      choices.filter(item => item.decision === "accept").length, choices.filter(item => item.decision === "reject").length)}
      close={() => setConfirmReview(false)}><div className="actions"><button type="button" onClick={() => setConfirmReview(false)}>{t("继续核对")}</button>
        <button type="button" className="primary" disabled={busy} onClick={() => void review()}>{t("确认审核")}</button></div></Modal>}
  </section>;
}
