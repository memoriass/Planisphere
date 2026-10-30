import { t, tf, formatInterfaceDate } from "../../locales/i18n";
import { useEffect, useState } from "react";
import { api, type MediaDetails } from "../../services/api";
import { Modal } from "../../components/Modal";
import type { MetadataActivity, MetadataCandidate, MetadataReviewAction, MetadataReviewResult } from "../../services/metadata-api";
import { metadataProviderNames } from "./metadata-labels";

const fields = [
  ["title", "标题"], ["creatorName", "作者"], ["sourceProvider", "来源服务"],
  ["sourceId", "来源 ID"], ["sourceUrl", "来源地址"], ["tags", "标签"],
] as const;
const matchNames: Record<string, string> = {filename: "文件名解析", md5: "MD5 精确匹配", image: "图片相似匹配", vision: "AI 建议"};
type Field = typeof fields[number][0];
type ReviewItem = {activity: MetadataActivity; current: MediaDetails; candidates: MetadataCandidate[];
  candidateId: string; decision: "accept" | "reject"; fields: Field[]};

function valueFor(item: MediaDetails | MetadataCandidate, field: Field): string {
  const value = item[field];
  if (field === "tags") return Array.isArray(value) ? value.map(tag => typeof tag === "string" ? tag : tag.name).join("、") : "";
  return value == null ? "" : String(value);
}

export function MetadataBatchReview({ activities, close, complete }: {
  activities: MetadataActivity[];
  close: () => void;
  complete: () => void;
}) {
  const [items, setItems] = useState<ReviewItem[] | null>(null);
  const [loadError, setLoadError] = useState("");
  const [error, setError] = useState("");
  const [results, setResults] = useState<MetadataReviewResult[] | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => {
    let active = true;
    Promise.all(activities.map(async activity => {
      const [current, candidates] = await Promise.all([
        api<MediaDetails>(`/media/${activity.mediaId}/details?scope=mine`),
        api<{items: MetadataCandidate[]}>(`/admin/metadata/media/${activity.mediaId}/candidates`),
      ]);
      if (!current.canEdit) throw new Error(t("当前账户不能审核所选作品。"));
      return {activity, current, candidates: candidates.items.filter(candidate => candidate.status === "pending" && candidate.provider === activity.provider),
        candidateId: "", decision: "accept" as const, fields: [] as Field[]};
    })).then(value => { if (active) setItems(value); })
      .catch(reason => { if (active) setLoadError(tf("审核资料读取失败：{0}", (reason as Error).message)); });
    return () => { active = false; };
  }, [activities]);
  const update = (index: number, patch: Partial<ReviewItem>) => setItems(current => current?.map((item, at) =>
    at === index ? {...item, ...patch} : item) || null);
  const actions = items?.map(item => ({mediaId: item.activity.mediaId, candidateId: item.candidateId,
    decision: item.decision, version: item.current.metadataVersion,
    ...(item.decision === "accept" ? {fields: item.fields} : {}),
  })) || [];
  const valid = !!items?.length && items.every(item => item.candidateId && item.current.metadataVersion !== undefined &&
    (item.decision === "reject" || item.fields.length > 0 &&
      (!(item.fields.includes("sourceId") || item.fields.includes("sourceUrl")) ||
        !!item.current.sourceProvider || item.fields.includes("sourceProvider")))) &&
    new Set(items.map(item => item.candidateId)).size === items.length;
  return <Modal title={tf("批量审核 {0} 项", activities.length)} description={t("每项先选择候选与处理方式。提交后逐项处理，失败项不会撤销其他已完成项。")} close={close} wide>
    {loadError && <p className="error" role="alert">{loadError}</p>}
    {!items && !loadError && <p role="status">{t("正在读取候选与现值…")}</p>}
    {items && <div className="metadata-batch-review">{items.map((item, index) => {
      const candidate = item.candidates.find(value => value.id === item.candidateId);
      return <section key={item.activity.id} className="metadata-batch-item">
        <h3>{index + 1}. {item.current.displayTitle || item.current.name}</h3>
        <p className="hint">{t(metadataProviderNames[item.activity.provider])}{t("· 当前标题：")}{item.current.title || t("空白")}</p>
        <label>{t("候选")}<select value={item.candidateId} disabled={!!results} onChange={event => update(index, {candidateId: event.target.value, fields: []})}>
          <option value="">{t("请选择候选")}</option>
          {item.candidates.map(value => <option key={value.id} value={value.id}>
            {t(metadataProviderNames[value.provider])} · {value.title || value.sourceUrl || t("未命名候选")} · {formatInterfaceDate(value.retrievedAt)}
          </option>)}
        </select></label>
        {!item.candidates.length && <p className="error">{t("没有仍待审的候选，请关闭后刷新清单。")}</p>}
        {candidate && <>
          <p className="hint">{t("依据：")}{t(matchNames[candidate.matchedBy] || candidate.matchedBy)}{t("· 取得于")}{formatInterfaceDate(candidate.retrievedAt)}</p>
          <div className="metadata-review-mode" role="group" aria-label={tf("第 {0} 项处理方式", index + 1)}>
            <label><input type="radio" name={`batch-decision-${index}`} checked={item.decision === "accept"} disabled={!!results}
              onChange={() => update(index, {decision: "accept"})} />{t("接受所选字段")}</label>
            <label><input type="radio" name={`batch-decision-${index}`} checked={item.decision === "reject"} disabled={!!results}
              onChange={() => update(index, {decision: "reject", fields: []})} />{t("拒绝候选")}</label>
          </div>
          {item.decision === "accept" && <div className="metadata-batch-fields">{fields.map(([field, label]) => {
            const existing = valueFor(item.current, field);
            const proposed = valueFor(candidate, field);
            return <label key={field}><input type="checkbox" checked={item.fields.includes(field)}
              disabled={!!results || !proposed || (!!existing && field !== "tags")}
              onChange={event => update(index, {fields: event.target.checked ? [...item.fields, field] : item.fields.filter(value => value !== field)})} />
              <strong>{t(label)}</strong><span>{existing || t("空白")} → {proposed || t("无候选")}
                {candidate.fieldProvenance?.[field] && <small>{t("依据：")}{t(matchNames[candidate.fieldProvenance[field].matchedBy] || candidate.fieldProvenance[field].matchedBy)}</small>}</span></label>;
          })}</div>}
        </>}
        {results?.[index] && <p className={results[index].status === "failed" ? "error" : "success-banner"}>
          {results[index].status === "applied" ? tf("已更新 {0} 个字段", results[index].appliedFields?.length || 0)
            : results[index].status === "rejected" ? t("已拒绝")
            : results[index].status === "no_change" ? t("无可写入变更") : tf("失败：{0}", results[index].error || t("请重新读取候选"))}</p>}
      </section>;
    })}</div>}
    {error && <p className="error" role="alert">{error}</p>}
    <div className="actions"><button type="button" onClick={close}>{results ? t("关闭") : t("返回清单")}</button>
      {!results && <button type="button" className="primary" disabled={!valid || busy} onClick={async () => {
        setBusy(true); setError("");
        try {
          const result = await api<{items: MetadataReviewResult[]}>("/admin/metadata/candidates/batch", "POST", {
            confirm: true, actions: actions as MetadataReviewAction[],
          });
          setResults(result.items); complete();
        } catch (reason) { setError((reason as Error).message); }
        finally { setBusy(false); }
      }}>{busy ? t("处理中…") : t("确认逐项处理")}</button>}</div>
  </Modal>;
}
