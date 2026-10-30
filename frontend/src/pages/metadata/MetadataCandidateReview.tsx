import { t, tf, formatInterfaceDate } from "../../locales/i18n";
import { useEffect, useState } from "react";
import { api, ApiError, type MediaDetails } from "../../services/api";
import { Modal } from "../../components/Modal";
import type { MetadataCandidate, MetadataReviewResult } from "../../services/metadata-api";

const fields = [
  ["title", "标题"], ["creatorName", "作者"], ["sourceProvider", "来源服务"],
  ["sourceId", "来源 ID"], ["sourceUrl", "来源地址"], ["tags", "标签"],
] as const;
type Field = typeof fields[number][0];
const fieldNames = Object.fromEntries(fields.map(([field, label]) => [field, label])) as Record<Field, string>;
const providerNames = {filename: "本地文件名", vision: "AI 视觉建议", danbooru: "Danbooru", saucenao: "SauceNAO"};
const matchNames = {filename: "文件名解析", md5: "MD5 精确匹配", image: "图片相似匹配", vision: "AI 建议"};
const sourceNames: Record<string, string> = {pixiv: "Pixiv", url: "网页链接", other: "其他来源"};
const namedFields = (values: string[]) => values.map(value => t(fieldNames[value as Field] || value)).join("、");

function valueFor(item: MediaDetails | MetadataCandidate, field: Field): string {
  const value = item[field];
  if (field === "tags") return Array.isArray(value)
    ? value.map(tag => typeof tag === "string" ? tag : tag.name).join("、") : "";
  if (field === "sourceProvider" && typeof value === "string") return t(sourceNames[value] || value);
  return value == null ? "" : String(value);
}

export function MetadataCandidateReview({ mediaId, manual = false, onChanged }: { mediaId: number; manual?: boolean; onChanged?: () => void }) {
  const [current, setCurrent] = useState<MediaDetails | null>(null);
  const [candidates, setCandidates] = useState<MetadataCandidate[] | null>(null);
  const [candidateId, setCandidateId] = useState<string | null>(null);
  const [selected, setSelected] = useState<Field[]>([]);
  const [revision, setRevision] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [message, setMessage] = useState("");
  const [conflict, setConflict] = useState(false);
  const [rejectPrompt, setRejectPrompt] = useState(false);

  useEffect(() => {
    let active = true;
    setCurrent(null); setCandidates(null); setError(""); setMessage(""); setConflict(false);
    Promise.all([
      api<MediaDetails>(`/media/${mediaId}/details?scope=mine`),
      api<{items: MetadataCandidate[]}>(`/admin/metadata/media/${mediaId}/candidates`),
    ]).then(([details, result]) => {
      if (!active) return;
      if (!details.canEdit) throw new Error(t("当前账户不能编辑这张素材。"));
      setCurrent(details); setCandidates(result.items);
      setCandidateId(result.items[0]?.id || null);
      const first = result.items[0];
      setSelected(first ? fields.filter(([field]) => valueFor(first, field) && !valueFor(details, field))
        .map(([field]) => field) : []);
    }).catch(reason => { if (active) setError((reason as Error).message); });
    return () => { active = false; };
  }, [mediaId, revision]);

  const candidate = candidates?.find(item => item.id === candidateId);
  const repeatedNames = candidates?.some((item, index) => item.title && candidates.some((other, otherIndex) =>
    otherIndex !== index && other.provider === item.provider && other.title === item.title));
  const choose = (item: MetadataCandidate) => {
    setCandidateId(item.id); setMessage(""); setConflict(false);
    setSelected(current ? fields.filter(([field]) => valueFor(item, field) && !valueFor(current, field))
      .map(([field]) => field) : []);
  };
  return <section className="metadata-section" aria-label={t("作品候选")}>
    <div className="metadata-section-head"><div>{manual && <span className="metadata-step">05</span>}<h2>{t("候选与现值对照")}</h2></div>
      <button type="button" onClick={() => setRevision(value => value + 1)}>{t("重读候选")}</button></div>
    {error && <p className="error" role="alert">{error}</p>}
    {!error && (!current || !candidates) && <p role="status">{t("正在读取素材与候选…")}</p>}
    {current && candidates && <>
      <p className="hint">{t("作品：")}{current.displayTitle || current.name}{t("。仅展示当前账户有权编辑的内容。")}</p>
      {!candidates.length ? <p className="hint">{t("暂无候选。任务完成后可重读；无结果不会改动原资料。")}</p> : <>
        {repeatedNames && <p className="hint">{t("同名结果按取得时间由新到旧排列，请核对后再应用。")}</p>}
        <div className="metadata-candidate-list" role="group" aria-label={t("选择候选")}>
          {candidates.map((item, index) => <button type="button" key={item.id} aria-pressed={candidateId === item.id}
            className={candidateId === item.id ? "selected" : ""} onClick={() => choose(item)}>
            <strong>{t("候选")}{index + 1} · {t(providerNames[item.provider])}{item.status === "rejected" ? t(" · 已拒绝")
              : item.status !== "pending" ? t(" · 已应用") : ""}</strong>
            <span>{t(matchNames[item.matchedBy])}{item.provider === "saucenao" && item.score !== null
              ? tf(" · 相似度参考 {0}%", Math.round(item.score * 100)) : ""} · {item.title || item.sourceUrl || t("未命名候选")}</span>
            <span>{t("取得于")}{formatInterfaceDate(item.retrievedAt)}</span>
          </button>)}
        </div>
        {candidate && <>
          {candidate.status !== "pending" && <p className="hint">{t("这条候选")}{candidate.status === "rejected" ? t("已拒绝") : t("已应用")}{t("，不能重复处理。")}</p>}
          {candidate.provider === "vision" && <p className="hint">{t("视觉模型给出的文字只是建议，不能作为原作者、作品 ID 或来源的证据。")}</p>}
          <p className="hint">{t("已有文字字段不会被候选覆盖；标签可追加新项。需要修改已有文字，请到作品详情人工编辑。")}</p>
          <div className="metadata-compare" role="group" aria-label={t("候选字段对照")}>
            <div className="metadata-compare-head"><span>{t("应用")}</span><span>{t("字段")}</span><span>{t("当前值")}</span><span>{t("候选值与依据")}</span></div>
            {fields.map(([field, label]) => {
              const existing = valueFor(current, field);
              const proposed = valueFor(candidate, field);
              return <label className="metadata-compare-row" key={field}>
                <input type="checkbox" checked={selected.includes(field)} disabled={!proposed || (!!existing && field !== "tags")}
                  onChange={event => setSelected(previous => event.target.checked
                    ? [...previous, field] : previous.filter(value => value !== field))} />
                <strong>{t(label)}</strong><span>{existing || t("— 空白")}</span>
                <span>{proposed || t("— 无候选")}{candidate.fieldProvenance?.[field] &&
                  <small>{t("依据：")}{t(providerNames[candidate.provider])} · {t(matchNames[candidate.matchedBy])}</small>}</span>
              </label>;
            })}
          </div>
          {conflict && <p className="hint">{t("所选字段仍保留。请重读现值后再核对。")}</p>}
          {message && <p className="success-banner" role="status">{message}</p>}
          <div className="actions"><button type="button" className="primary" disabled={busy || conflict || !selected.length || candidate.status !== "pending"}
            onClick={async () => {
              if (current.metadataVersion === undefined) { setError(t("素材缺少可用的元数据版本。")); return; }
              if ((selected.includes("sourceId") || selected.includes("sourceUrl")) &&
                  !current.sourceProvider && !selected.includes("sourceProvider")) {
                setError(t("来源 ID 或地址需要同时选择来源服务。")); return;
              }
              setBusy(true); setError(""); setMessage("");
              try {
                const result = await api<{appliedFields: string[]; skippedFields: string[]; metadataVersion: number; status: "applied" | "no_change"}>(
                  `/admin/metadata/media/${mediaId}/candidates/${candidate.id}/apply`, "POST",
                  {version: current.metadataVersion, fields: selected, confirm: true});
                if (result.status !== "applied" && result.status !== "no_change") throw new Error(t("审核结果不明确，请重读候选。"));
                setMessage(result.status === "no_change" ? t("无可写入变更；候选仍待审核，请核对其他字段或拒绝。")
                  : tf("已补入：{0}；跳过：{1}。", namedFields(result.appliedFields), namedFields(result.skippedFields) || t("无")));
                if (result.status === "applied") { setSelected([]); onChanged?.(); }
                try {
                  const [details, latest] = await Promise.all([
                    api<MediaDetails>(`/media/${mediaId}/details?scope=mine`),
                    api<{items: MetadataCandidate[]}>(`/admin/metadata/media/${mediaId}/candidates`),
                  ]);
                  setCurrent(details);
                  setCandidates(latest.items);
                } catch (reason) { setError(tf("操作结果已保存，但现值与候选重读失败：{0}", (reason as Error).message)); }
              } catch (reason) {
                if (reason instanceof ApiError && reason.status === 409 && reason.message.includes(t("版本"))) setConflict(true);
                setError((reason as Error).message);
              } finally { setBusy(false); }
            }}>{busy ? t("应用中…") : t("确认应用所选字段")}</button>
            {!manual && <button type="button" disabled={busy || candidate.status !== "pending"} onClick={() => setRejectPrompt(true)}>{t("拒绝这条候选")}</button>}
            {conflict && <button type="button" onClick={() => setRevision(value => value + 1)}>{t("重读现值与候选")}</button>}</div>
        </>}
      </>}
    </>}
    {rejectPrompt && candidate && current && <Modal title={t("确认拒绝候选")} description={t("拒绝会记录这条候选；同一内容重新处理也不会自动补回。")}
      close={() => setRejectPrompt(false)}><p>{t("作品：")}{current.displayTitle || current.name}</p>
      <p>{t("候选：")}{t(providerNames[candidate.provider])} · {candidate.title || candidate.sourceUrl || t("未命名候选")}</p>
      <div className="actions"><button type="button" onClick={() => setRejectPrompt(false)}>{t("返回审核")}</button>
        <button type="button" className="primary" disabled={busy} onClick={async () => {
          if (current.metadataVersion === undefined) { setError(t("素材缺少可用的元数据版本。")); setRejectPrompt(false); return; }
          setBusy(true); setError("");
          try {
            const result = await api<{items: MetadataReviewResult[]}>("/admin/metadata/candidates/batch", "POST", {
              confirm: true, actions: [{mediaId, candidateId: candidate.id, decision: "reject", version: current.metadataVersion}],
            });
            const item = result.items[0];
            if (item?.status !== "rejected") throw new Error(item?.error || t("拒绝未完成，请重读候选后重试。"));
            setCandidates(items => items?.map(value => value.id === candidate.id ? {...value, status: "rejected"} : value) || null);
            setMessage(t("候选已拒绝，原有资料未改动。")); setSelected([]);
            onChanged?.();
          } catch (reason) { setError((reason as Error).message); }
          finally { setBusy(false); setRejectPrompt(false); }
        }}>{t("确认拒绝")}</button></div></Modal>}
  </section>;
}
