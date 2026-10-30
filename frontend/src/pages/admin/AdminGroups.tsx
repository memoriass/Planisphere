import { t, tf } from "../../locales/i18n";
import { useEffect, useState } from "react";
import { api, ApiError, formatBytes, type GroupSettings, type GroupValues, type StorageSettings, type UploadFormat, type UploadGroup, type UploadRateLimits } from "../../services/api";
import { Modal } from "../../components/Modal";

const windows: { key: keyof UploadRateLimits; label: string }[] = [
  { key: "minute", label: t("最近 1 分钟") }, { key: "hour", label: t("最近 1 小时") },
  { key: "day", label: t("最近 24 小时") }, { key: "week", label: t("最近 7 天") },
  { key: "month", label: t("最近 30 天") },
];
type SizeUnit = "B" | "KB" | "MB";
const unitBytes: Record<SizeUnit, number> = { B: 1, KB: 1000, MB: 1_000_000 };

function exactUnit(bytes: number): SizeUnit {
  return bytes >= 1_000_000 && bytes % 1_000_000 === 0 ? "MB"
    : bytes >= 1000 && bytes % 1000 === 0 ? "KB" : "B";
}

function exactText(bytes: number, unit: SizeUnit): string {
  const factor = unitBytes[unit];
  const whole = Math.floor(bytes / factor);
  const remainder = bytes % factor;
  if (!remainder) return String(whole);
  return `${whole}.${String(remainder).padStart(unit === "MB" ? 6 : 3, "0").replace(/0+$/, "")}`;
}

function parseExactBytes(value: string, unit: SizeUnit): number | null {
  const match = /^(\d+)(?:\.(\d+))?$/.exec(value);
  if (!match) return null;
  const digits = unit === "MB" ? 6 : unit === "KB" ? 3 : 0;
  if ((match[2]?.length || 0) > digits) return null;
  const bytes = Number(match[1]) * unitBytes[unit] +
    Number((match[2] || "").padEnd(digits, "0"));
  return Number.isSafeInteger(bytes) ? bytes : null;
}

function readableSize(bytes: number): string {
  const unit = exactUnit(bytes);
  return unit === "B" && bytes >= 1000 ? `${formatBytes(bytes)}（${bytes.toLocaleString()} B）`
    : `${exactText(bytes, unit)} ${unit}`;
}

function newValues(locationId: number, formats: UploadFormat[]): GroupValues {
  return { name: "", quotaMode: "inherit", quotaBytes: null, maxUploadBytes: null,
    maxConcurrentUploads: null, uploadRateLimits: { minute: null, hour: null, day: null, week: null, month: null },
    allowedFormats: [...formats], storageLocationIds: [locationId], defaultStorageLocationId: locationId };
}

export function AdminGroups({ formats, group, changeGroup, dirtyChanged, changed }: {
  formats: UploadFormat[];
  group: string | null; changeGroup: (group: string | null, saved?: boolean) => void;
  dirtyChanged: (dirty: boolean) => void; changed?: () => void;
}) {
  const [settings, setSettings] = useState<GroupSettings | null>(null);
  const [storage, setStorage] = useState<StorageSettings | null>(null);
  const [defaultGroupId, setDefaultGroupId] = useState<number | null>(null);
  const [guestGroupId, setGuestGroupId] = useState<number | null>(null);
  const [draft, setDraft] = useState<GroupValues | null>(null);
  const [storageMode, setStorageMode] = useState<"inherit" | "custom">("custom");
  const [quotaUnit, setQuotaUnit] = useState<SizeUnit>("MB");
  const [quotaText, setQuotaText] = useState("");
  const [uploadUnit, setUploadUnit] = useState<SizeUnit>("MB");
  const [uploadText, setUploadText] = useState("");
  const [error, setError] = useState("");
  const [formError, setFormError] = useState("");
  const [success, setSuccess] = useState("");
  const [busy, setBusy] = useState(false);
  const [conflict, setConflict] = useState(false);
  const [confirmGroupSave, setConfirmGroupSave] = useState(false);
  const [confirmDefaultSave, setConfirmDefaultSave] = useState(false);
  const [confirmReload, setConfirmReload] = useState(false);
  const [revision, setRevision] = useState(0);
  const groupId = group && group !== "new" && /^[1-9]\d*$/.test(group) ? Number(group) : null;
  const isEditor = group !== null;
  const isNew = group === "new";

  useEffect(() => {
    let active = true;
    Promise.all([api<GroupSettings>("/admin/groups"), api<StorageSettings>("/admin/storage")])
      .then(([groups, locations]) => {
        if (!active) return;
        const selected = groups.groups.find(item => item.id === groupId);
        const values = isNew ? newValues(locations.defaultLocationId, formats) : selected ? structuredClone(selected.values) : null;
        setSettings(groups); setStorage(locations);
        setDefaultGroupId(groups.defaultGroupId); setGuestGroupId(groups.guestGroupId);
        setDraft(values); setStorageMode(values && !values.storageLocationIds.length ? "inherit" : "custom");
        const quotaBytes = values?.quotaBytes ?? 0;
        const quotaDisplayUnit = exactUnit(quotaBytes);
        setQuotaUnit(quotaBytes > 0 ? quotaDisplayUnit : "MB");
        setQuotaText(quotaBytes > 0 ? exactText(quotaBytes, quotaDisplayUnit) : "");
        const maxBytes = values?.maxUploadBytes ?? 0;
        const maxDisplayUnit = exactUnit(maxBytes);
        setUploadUnit(maxBytes > 0 ? maxDisplayUnit : "MB");
        setUploadText(maxBytes > 0 ? exactText(maxBytes, maxDisplayUnit) : "");
        setConflict(false); setError(""); setFormError(""); setSuccess("");
      })
      .catch(reason => { if (active) setError((reason as Error).message); });
    return () => { active = false; };
  }, [groupId, isNew, revision, formats.join(",")]);

  const original = settings?.groups.find(item => item.id === groupId);
  const policyDirty = !!settings && !isEditor &&
    (defaultGroupId !== settings.defaultGroupId || guestGroupId !== settings.guestGroupId);
  const formDirty = !!draft && (isNew
    ? JSON.stringify(draft) !== JSON.stringify(newValues(storage?.defaultLocationId ?? 1, formats))
    : JSON.stringify(draft) !== JSON.stringify(original?.values));
  useEffect(() => { dirtyChanged(policyDirty || formDirty); }, [policyDirty, formDirty, dirtyChanged]);

  if (!settings || !storage) return error ? <p role="alert" className="error">{t("角色组尚未可读：")}{error}
    <button type="button" onClick={() => setRevision(value => value + 1)}>{t("重试")}</button></p>
    : <p role="status">{t("正在加载角色组…")}</p>;

  const availableLocations = storage.locations.filter(item => item.enabled && (item.kind === "local" || item.lastTestedAt));
  const availableIds = new Set(availableLocations.map(item => item.id));
  const locationName = (id: number) => storage.locations.find(item => item.id === id)?.name || tf("位置 #{0}（已失效）", id);
  const locationLabel = (values: GroupValues) => values.storageLocationIds.length
    ? values.defaultStorageLocationId === null ? t("尚未指定") : locationName(values.defaultStorageLocationId)
    : tf("站点默认：{0}", locationName(storage.defaultLocationId));
  const capacityLabel = (values: GroupValues) => values.quotaMode === "inherit" ? t("使用全站设置")
    : values.quotaMode === "unlimited" ? t("不限制") : values.quotaBytes === 0 ? t("禁止上传")
      : readableSize(values.quotaBytes ?? 0);
  const update = (patch: Partial<GroupValues>) => setDraft(current => current ? { ...current, ...patch } : current);
  const invalidLocations = draft?.storageLocationIds.filter(id => !availableIds.has(id)) || [];

  async function saveDefaultGroups() {
    setConfirmDefaultSave(false); setBusy(true); setError(""); setSuccess("");
    try {
      const result = await api<GroupSettings>("/admin/groups", "PATCH", {
        version: settings!.version, defaultGroupId, guestGroupId,
      });
      setSettings(result); setDefaultGroupId(result.defaultGroupId); setGuestGroupId(result.guestGroupId);
      setSuccess(t("默认分配已保存。")); changed?.();
    } catch (reason) {
      setError((reason as Error).message);
      if (reason instanceof ApiError && reason.status === 409) setConflict(true);
    } finally { setBusy(false); }
  }

  async function saveGroup() {
    if (!draft || !isEditor) return;
    setConfirmGroupSave(false); setBusy(true); setFormError(""); setSuccess("");
    try {
      const saved = await api<UploadGroup>(isNew ? "/admin/groups" : `/admin/groups/${groupId}`,
        isNew ? "POST" : "PATCH", isNew ? draft : { version: original?.version, values: draft });
      setSettings(current => current ? { ...current,
        groups: [...current.groups.filter(item => item.id !== saved.id), saved].sort((a, b) => a.id - b.id) } : current);
      setDraft(structuredClone(saved.values)); setConflict(false); changed?.();
      if (saved.values.quotaBytes && saved.values.quotaBytes > 0) {
        const unit = exactUnit(saved.values.quotaBytes);
        setQuotaUnit(unit); setQuotaText(exactText(saved.values.quotaBytes, unit));
      }
      if (saved.values.maxUploadBytes) {
        const unit = exactUnit(saved.values.maxUploadBytes);
        setUploadUnit(unit); setUploadText(exactText(saved.values.maxUploadBytes, unit));
      }
      if (isNew) changeGroup(String(saved.id), true);
      else setSuccess(t("角色组设置已保存。"));
    } catch (reason) {
      setFormError((reason as Error).message);
      if (reason instanceof ApiError && reason.status === 409) setConflict(true);
    } finally { setBusy(false); }
  }

  if (!isEditor) return <div className="admin-tab-pane admin-form admin-groups">
    <div className="admin-group-list-head">
      <div><h2>{t("角色组")}</h2><p>{t("查看每组的上传规则。每位用户分别计算容量。")}</p></div>
      <button type="button" className="primary" onClick={() => changeGroup("new")}>{t("新增角色组")}</button>
    </div>
    {error && <p role="alert" className="error">{error}</p>}
    {success && <p role="status" className="success-banner">{success}</p>}
    <div className="admin-group-list">{settings.groups.map(item => <article key={item.id} className="admin-group-card">
      <div className="admin-group-card-head">
        <div><h3>{item.values.name}</h3><p>
          {item.id === settings.defaultGroupId && <span>{t("新用户默认组")}</span>}
          {item.id === settings.guestGroupId && <span>{t("访客组")}</span>}
          {item.id !== settings.defaultGroupId && item.id !== settings.guestGroupId && <span>{t("自定义角色组")}</span>}
        </p></div>
        <button type="button" onClick={() => changeGroup(String(item.id))} aria-label={tf("编辑角色组：{0}", item.values.name)}>{t("编辑")}</button>
      </div>
      <dl>
        <div><dt>{t("每位用户可用容量")}</dt><dd>{capacityLabel(item.values)}</dd></div>
        <div><dt>{t("单张大小上限")}</dt><dd>{item.values.maxUploadBytes === null ? t("使用全站上限") : readableSize(item.values.maxUploadBytes)}</dd></div>
        <div><dt>{t("允许格式")}</dt><dd>{item.values.allowedFormats.map(value => value === "WEBP" ? "WebP" : value).join("、")}</dd></div>
        <div><dt>{t("默认存储位置")}</dt><dd>{locationLabel(item.values)}</dd></div>
      </dl>
    </article>)}</div>
    <section className="admin-group-defaults" aria-labelledby="group-defaults-heading">
      <h3 id="group-defaults-heading">{t("新用户与访客默认组")}</h3>
      <p>{t("只影响之后创建的用户或访客身份；现有用户不会自动转组。")}</p>
      <form className="admin-form" onSubmit={event => {
        event.preventDefault();
        if (defaultGroupId === null || guestGroupId === null || defaultGroupId === guestGroupId) {
          setError(t("新用户默认组与访客组须不同。")); return;
        }
        setConfirmDefaultSave(true);
      }}>
        <div className="homepage-action-fields">
          <label>{t("新用户默认组")}<select value={defaultGroupId ?? ""} disabled={busy || conflict}
            onChange={event => setDefaultGroupId(Number(event.target.value))}>
            {settings.groups.map(item => <option key={item.id} value={item.id}>{item.values.name}</option>)}
          </select></label>
          <label>{t("访客组")}<select value={guestGroupId ?? ""} disabled={busy || conflict}
            onChange={event => setGuestGroupId(Number(event.target.value))}>
            {settings.groups.map(item => <option key={item.id} value={item.id}>{item.values.name}</option>)}
          </select></label>
        </div>
        <div className="actions">
          {conflict && <button type="button" onClick={() => setConfirmReload(true)}>{t("重新加载")}</button>}
          <button type="submit" className="primary" disabled={!policyDirty || busy || conflict}>{t("保存默认分配")}</button>
        </div>
      </form>
    </section>
    {confirmDefaultSave && <Modal title={t("保存默认分配")} description={t("新的分配只影响之后创建的用户或访客身份。")}
      close={() => setConfirmDefaultSave(false)}><div className="actions">
        <button type="button" onClick={() => setConfirmDefaultSave(false)}>{t("继续编辑")}</button>
        <button type="button" className="primary" disabled={busy} onClick={() => void saveDefaultGroups()}>{t("确认保存")}</button>
      </div></Modal>}
    {confirmReload && <Modal title={t("重新加载角色组")} description={t("重新加载会舍弃当前未保存的默认分配。")}
      close={() => setConfirmReload(false)}><div className="actions">
        <button type="button" onClick={() => setConfirmReload(false)}>{t("继续编辑")}</button>
        <button type="button" className="primary" onClick={() => { setConfirmReload(false); setRevision(value => value + 1); }}>{t("舍弃并重新加载")}</button>
      </div></Modal>}
  </div>;

  if (!draft) return <div className="admin-tab-pane admin-form">
    <button type="button" className="admin-group-back" onClick={() => changeGroup(null)}>{t("← 返回角色组")}</button>
    <p role="alert" className="error">{t("找不到这个角色组。请从列表重新选择。")}</p>
  </div>;

  const capacityMode = draft.quotaMode === "fixed" && draft.quotaBytes === 0 ? "blocked" : draft.quotaMode;
  return <div className="admin-tab-pane admin-groups">
    <header className="admin-group-editor-head">
      <button type="button" className="admin-group-back" onClick={() => changeGroup(null)}>{t("← 返回角色组")}</button>
      <h2>{isNew ? t("新增角色组") : tf("编辑角色组：{0}", original?.values.name || draft.name)}</h2>
      <p>{t("设置此组每位用户的容量、上传限制与新图片的存储位置。")}</p>
    </header>
    {success && <p role="status" className="success-banner">{success}</p>}
    {formError && <p role="alert" className="error">{formError}</p>}
    {conflict && <p className="hint">{t("服务器上的角色组已更改。当前草稿未丢失；重新加载会舍弃草稿并读取最新设置。")}</p>}
    <form className="admin-form admin-group-editor" onSubmit={event => {
      event.preventDefault();
      if (!draft.name.trim() || !draft.allowedFormats.length) {
        setFormError(t("请填写组名称，并至少选择一种图片格式。")); return;
      }
      if (draft.quotaMode === "fixed" && (draft.quotaBytes === null || draft.quotaBytes < 0) ||
        draft.maxUploadBytes !== null && draft.maxUploadBytes < 1 ||
        draft.maxConcurrentUploads !== null && draft.maxConcurrentUploads < 1 ||
        Object.values(draft.uploadRateLimits).some(value => value !== null && value < 0)) {
        setFormError(t("请补全自定义的正数上限；需要禁止上传时请选择对应选项。")); return;
      }
      if (storageMode === "custom" && (!draft.storageLocationIds.length ||
        invalidLocations.length || !availableIds.has(draft.defaultStorageLocationId ?? -1) ||
        !draft.storageLocationIds.includes(draft.defaultStorageLocationId ?? -1))) {
        setFormError(t("请选择可用的存储位置，并从已选位置中指定默认位置。")); return;
      }
      setConfirmGroupSave(true);
    }}>
      <fieldset disabled={busy || conflict} className="admin-group-fieldset">
        <section className="admin-group-section" aria-labelledby="group-basic-heading">
          <h3 id="group-basic-heading">{t("基本信息")}</h3>
          <label>{t("角色组名称")}<input required maxLength={120} value={draft.name} onChange={event => update({ name: event.target.value })} /></label>
          <label>{t("每位用户可用容量")}<select value={capacityMode} onChange={event => {
            const mode = event.target.value;
            const bytes = draft.quotaBytes && draft.quotaBytes > 0 ? draft.quotaBytes : 10_000_000;
            const unit = exactUnit(bytes);
            setQuotaUnit(unit); setQuotaText(mode === "fixed" ? exactText(bytes, unit) : "");
            update({ quotaMode: mode === "blocked" ? "fixed" : mode as GroupValues["quotaMode"],
              quotaBytes: mode === "blocked" ? 0 : mode === "fixed" ? bytes : null });
          }}>
            <option value="inherit">{t("使用全站设置")}</option><option value="unlimited">{t("不限制")}</option>
            <option value="fixed">{t("自定义容量")}</option><option value="blocked">{t("禁止上传")}</option>
          </select></label>
          {capacityMode === "fixed" && <div className="admin-group-size-field">
            <label htmlFor="group-quota-amount">{t("每位用户容量")}</label>
            <div className="admin-group-size-control"><input id="group-quota-amount" type="text" inputMode="decimal" required
              value={quotaText} aria-invalid={quotaText !== "" && parseExactBytes(quotaText, quotaUnit) === null}
              aria-describedby="group-quota-exact"
              onChange={event => {
                const text = event.target.value;
                setQuotaText(text);
                const bytes = parseExactBytes(text, quotaUnit);
                update({ quotaBytes: bytes !== null && bytes > 0 ? bytes : null });
              }} />
              <select aria-label={t("容量单位")} value={quotaUnit} onChange={event => {
                const unit = event.target.value as SizeUnit;
                setQuotaUnit(unit);
                setQuotaText(draft.quotaBytes && draft.quotaBytes > 0 ? exactText(draft.quotaBytes, unit) : "");
              }}><option value="B">B</option><option value="KB">KB</option><option value="MB">MB</option></select>
            </div>
            <small id="group-quota-exact">{t("精确值：")}{draft.quotaBytes && draft.quotaBytes > 0
              ? `${draft.quotaBytes.toLocaleString()} bytes` : t("请输入大于 0 的整数字节换算值")}</small>
          </div>}
          <p className="hint">{t("每位用户分别计算配额，仅计原图逻辑大小，不与同组其他用户共用。")}</p>
        </section>

        <section className="admin-group-section" aria-labelledby="group-upload-heading">
          <h3 id="group-upload-heading">{t("上传限制")}</h3>
          <div className="homepage-action-fields">
            <label>{t("单张图片大小")}<select value={draft.maxUploadBytes === null ? "site" : "custom"}
              onChange={event => {
                const bytes = draft.maxUploadBytes && draft.maxUploadBytes > 0 ? draft.maxUploadBytes : 1_000_000;
                const unit = exactUnit(bytes);
                setUploadUnit(unit); setUploadText(event.target.value === "custom" ? exactText(bytes, unit) : "");
                update({ maxUploadBytes: event.target.value === "site" ? null : bytes });
              }}>
              <option value="site">{t("使用全站上限")}</option><option value="custom">{t("自定义上限")}</option>
            </select></label>
            {draft.maxUploadBytes !== null && <div className="admin-group-size-field">
              <label htmlFor="group-upload-size">{t("单张上限")}</label>
              <div className="admin-group-size-control"><input id="group-upload-size" type="text" inputMode="decimal" required
                value={uploadText} aria-invalid={uploadText !== "" && parseExactBytes(uploadText, uploadUnit) === null}
                aria-describedby="group-upload-exact"
                onChange={event => {
                  const text = event.target.value;
                  setUploadText(text);
                  const bytes = parseExactBytes(text, uploadUnit);
                  update({ maxUploadBytes: bytes ?? 0 });
                }} />
                <select aria-label={t("单张上限单位")} value={uploadUnit} onChange={event => {
                  const unit = event.target.value as SizeUnit;
                  setUploadUnit(unit);
                  setUploadText(draft.maxUploadBytes && draft.maxUploadBytes > 0 ? exactText(draft.maxUploadBytes, unit) : "");
                }}><option value="B">B</option><option value="KB">KB</option><option value="MB">MB</option></select>
              </div>
              <small id="group-upload-exact">{t("精确值：")}{draft.maxUploadBytes && draft.maxUploadBytes > 0
                ? `${draft.maxUploadBytes.toLocaleString()} bytes` : t("请输入大于 0 的整数字节换算值")}</small>
            </div>}
            <label>{t("同时处理图片")}<select value={draft.maxConcurrentUploads === null ? "unlimited" : "custom"}
              onChange={event => update({ maxConcurrentUploads: event.target.value === "unlimited" ? null : draft.maxConcurrentUploads ?? 3 })}>
              <option value="unlimited">{t("不限制")}</option><option value="custom">{t("自定义数量")}</option>
            </select></label>
            {draft.maxConcurrentUploads !== null && <label>{t("最多同时处理（张）")}<input type="number" min={1} max={100} step={1} required
              value={draft.maxConcurrentUploads === 0 ? "" : draft.maxConcurrentUploads}
              onChange={event => update({ maxConcurrentUploads: event.target.value === "" ? 0 : Number(event.target.value) })} /></label>}
          </div>
          <p className="hint">{t("单张图片始终受全站硬上限约束。同时处理包含排队、处理和生成预览中的图片，不是网络连接数。")}</p>
          <fieldset className="admin-fields"><legend>{t("允许上传的图片格式")}</legend><div className="admin-toggles-row">
            {formats.map(format => <label key={format} className="admin-checkbox-label"><input type="checkbox"
              checked={draft.allowedFormats.includes(format)} onChange={event => update({ allowedFormats: event.target.checked
                ? formats.filter(value => value === format || draft.allowedFormats.includes(value))
                : draft.allowedFormats.filter(value => value !== format) })} />{format === "WEBP" ? "WebP" : format === "PNG" ? "PNG/APNG" : format === "AVIF" ? t("AVIF（仅静态）") : format}</label>)}
          </div></fieldset>
          <details className="admin-group-rates"><summary>{t("上传频次限制（最近时间窗口）")}</summary>
            <p className="hint">{t("各窗口分别计算。选择“禁止上传”会阻止新的上传。")}</p>
            <div className="homepage-action-fields">{windows.map(({ key, label }) => {
              const limit = draft.uploadRateLimits[key];
              return <div className="admin-group-rate" key={key}>
                <label>{t(label)}<select value={limit === null ? "unlimited" : limit === 0 ? "blocked" : "custom"}
                  onChange={event => update({ uploadRateLimits: { ...draft.uploadRateLimits,
                    [key]: event.target.value === "unlimited" ? null : event.target.value === "blocked" ? 0 : limit && limit > 0 ? limit : 100 } })}>
                  <option value="unlimited">{t("不限制")}</option><option value="custom">{t("自定义张数")}</option>
                  <option value="blocked">{t("禁止上传")}</option>
                </select></label>
                {limit !== null && limit !== 0 && <label>{t("最多上传（张）")}<input type="number" min={1} max={100000} step={1} required
                  value={limit < 0 ? "" : limit} onChange={event => update({ uploadRateLimits: {
                    ...draft.uploadRateLimits, [key]: event.target.value === "" ? -1 : Number(event.target.value),
                  } })} /></label>}
              </div>;
            })}</div>
          </details>
        </section>

        <section className="admin-group-section" aria-labelledby="group-storage-heading">
          <h3 id="group-storage-heading">{t("存储策略")}</h3>
          <label>{t("新上传图片的存储位置")}<select value={storageMode} onChange={event => {
            if (event.target.value === "inherit") {
              setStorageMode("inherit"); update({ storageLocationIds: [], defaultStorageLocationId: null });
            } else {
              const first = availableLocations[0]?.id ?? null;
              setStorageMode("custom");
              update({ storageLocationIds: first === null ? [] : [first], defaultStorageLocationId: first });
            }
          }}>
            {!isNew && <option value="inherit">{t("使用站点默认位置")}</option>}
            <option value="custom">{t("指定此组可用位置")}</option>
          </select></label>
          {storageMode === "inherit" ? <p className="hint">{t("当前站点默认：")}{locationName(storage.defaultLocationId)}。</p> : <>
            <fieldset className="admin-fields"><legend>{t("此组允许使用的位置")}</legend>
              <div className="admin-group-locations">{storage.locations.map(item => {
                const available = availableIds.has(item.id);
                const checked = draft.storageLocationIds.includes(item.id);
                return <label key={item.id} className="admin-checkbox-label"><input type="checkbox"
                  checked={checked} disabled={!available && !checked}
                  onChange={event => {
                    const ids = event.target.checked ? [...draft.storageLocationIds, item.id].sort((a, b) => a - b)
                      : draft.storageLocationIds.filter(id => id !== item.id);
                    update({ storageLocationIds: ids, defaultStorageLocationId: ids.includes(draft.defaultStorageLocationId ?? -1)
                      && availableIds.has(draft.defaultStorageLocationId ?? -1) ? draft.defaultStorageLocationId
                      : ids.find(id => availableIds.has(id)) ?? null });
                  }} />{item.name}（{item.kind === "local" ? t("本机") : "S3"}；{available ? t("可用") : item.enabled ? t("未通过连接测试") : t("已停用")}）</label>;
              })}
              {draft.storageLocationIds.filter(id => !storage.locations.some(item => item.id === id)).map(id =>
                <label key={id} className="admin-checkbox-label"><input type="checkbox" checked
                  onChange={() => update({ storageLocationIds: draft.storageLocationIds.filter(value => value !== id),
                    defaultStorageLocationId: draft.defaultStorageLocationId === id ? null : draft.defaultStorageLocationId })} />{t("位置 #")}{id}{t("（已失效，请取消选择）")}</label>)}
              </div>
            </fieldset>
            {!!invalidLocations.length && <p role="alert" className="error">{t("所选位置已不可用。请取消选择失效位置，再指定可用的默认位置。")}</p>}
            <label>{t("默认存储位置")}<select value={draft.defaultStorageLocationId ?? ""}
              onChange={event => update({ defaultStorageLocationId: Number(event.target.value) })}>
              <option value="" disabled>{t("请选择已授权的位置")}</option>
              {draft.storageLocationIds.filter(id => availableIds.has(id)).map(id =>
                <option key={id} value={id}>{locationName(id)}</option>)}
            </select></label>
            <p className="hint">{t("用户只可选择这里授权的位置；没有个人选择时，新的上传使用此默认位置。已有图片不会移动。")}</p>
          </>}
        </section>
      </fieldset>
      <div className="admin-group-savebar">
        <span>{conflict ? t("版本冲突，请先重新加载") : formDirty ? t("有未保存的修改") : isNew ? t("填写组名称后可建立") : t("当前设置已保存")}</span>
        <div className="actions">
          {conflict && <button type="button" onClick={() => setConfirmReload(true)}>{t("重新加载")}</button>}
          <button type="submit" className="primary" disabled={!formDirty || busy || conflict}>
            {busy ? t("保存中…") : isNew ? t("建立角色组") : t("保存角色组")}
          </button>
        </div>
      </div>
    </form>
    {confirmGroupSave && <Modal title={isNew ? t("建立角色组") : t("保存角色组")}
      description={tf("保存后，「{0}」的规则只影响之后的上传，不会迁移已有图片。", draft.name)}
      close={() => setConfirmGroupSave(false)}><div className="actions">
        <button type="button" onClick={() => setConfirmGroupSave(false)}>{t("继续编辑")}</button>
        <button type="button" className="primary" disabled={busy} onClick={() => void saveGroup()}>
          {isNew ? t("确认建立") : t("确认保存")}
        </button>
      </div></Modal>}
    {confirmReload && <Modal title={t("重新加载角色组")} description={t("重新加载会舍弃当前草稿，并读取服务器上的最新设置。")}
      close={() => setConfirmReload(false)}><div className="actions">
        <button type="button" onClick={() => setConfirmReload(false)}>{t("继续编辑")}</button>
        <button type="button" className="primary" onClick={() => { setConfirmReload(false); setRevision(value => value + 1); }}>{t("舍弃并重新加载")}</button>
      </div></Modal>}
  </div>;
}
