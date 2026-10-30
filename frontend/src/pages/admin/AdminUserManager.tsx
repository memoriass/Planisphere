import { t, tf } from "../../locales/i18n";
import { useEffect, useState } from "react";
import { api, formatBytes, type AdminSettings, type AdminUser, type AdminUserPage, type GroupSettings, type StorageSettings } from "../../services/api";

function UserForm({ user, close, saved, dirtyChanged }: {
  user: AdminUser | null; close: () => void; saved: () => void; dirtyChanged: (dirty: boolean) => void;
}) {
  const [name, setName] = useState(user?.name ?? "");
  const [password, setPassword] = useState("");
  const [enabled, setEnabled] = useState(user?.enabled ?? true);
  const [admin, setAdmin] = useState(user?.admin ?? false);
  const [quota, setQuota] = useState<number | null>(user?.quotaOverrideBytes ?? user?.quotaBytes ?? 10 * 1024 ** 3);
  const [initialQuota, setInitialQuota] = useState<number | null>(quota);
  const [quotaInherited, setQuotaInherited] = useState(user?.quotaInherited ?? true);
  const [groups, setGroups] = useState<GroupSettings | null>(null);
  const [groupId, setGroupId] = useState<number | null>(user?.groupId ?? null);
  const [storage, setStorage] = useState<StorageSettings | null>(null);
  const [storageLocationId, setStorageLocationId] = useState<number | null>(user?.storageLocationId ?? null);
  const [storageError, setStorageError] = useState("");
  const [ready, setReady] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  useEffect(() => {
    let active = true;
    Promise.all([api<GroupSettings>("/admin/groups"), api<StorageSettings>("/admin/storage"),
      ...(user ? [] : [api<AdminSettings>("/admin/settings")])]).then(([groupSettings, locations, siteSettings]) => {
      if (!active) return;
      setGroups(groupSettings as GroupSettings); setStorage(locations as StorageSettings);
      if (!user) {
        setGroupId((groupSettings as GroupSettings).defaultGroupId);
        const quotaDefault = (siteSettings as AdminSettings).defaultQuotaBytes;
        setQuota(quotaDefault); setInitialQuota(quotaDefault);
      }
      setReady(true);
    }).catch(e => { if (active) { setError(e.message); setStorageError(e.message); } });
    return () => { active = false; };
  }, [user]);
  const dirty = user ? enabled !== user.enabled || admin !== user.admin || groupId !== user.groupId ||
    quotaInherited !== user.quotaInherited || (!quotaInherited && quota !== user.quotaOverrideBytes) ||
    storageLocationId !== user.storageLocationId || password !== ""
    : name !== "" || password !== "" || groupId !== groups?.defaultGroupId ||
      !quotaInherited || quota !== initialQuota;
  useEffect(() => { dirtyChanged(dirty); }, [dirty, dirtyChanged]);
  const selectedGroup = groups?.groups.find(group => group.id === groupId);
  const allowedIds = selectedGroup?.values.storageLocationIds || [];
  return <form className="admin-form" onSubmit={async e => {
    e.preventDefault(); setBusy(true); setError("");
    try {
      await api(user ? `/admin/users/${user.id}` : "/users", user ? "PATCH" : "POST",
        user ? { enabled, admin, groupId,
          ...(quotaInherited ? { inheritQuota: true } : { quotaBytes: quota }),
          storageLocationId, ...(password ? { password } : {}) }
          : { name, password, groupId, ...(!quotaInherited ? { quotaBytes: quota } : {}) });
      saved();
    } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
  }}>
    <div className="admin-subhead"><h3>{user ? tf("编辑 {0}", user.name) : t("建立用户")}</h3>
      <button type="button" onClick={() => { if (!dirty || window.confirm(t("舍弃尚未保存的用户修改？"))) close(); }} disabled={busy}>{t("返回列表")}</button></div>
    {error && <p className="error" role="alert">{error}</p>}
    {!ready && !error && <p>{t("正在读取角色组与存储政策…")}</p>}
    <fieldset className="admin-fields" disabled={busy || !ready}>
      {!user && <label>{t("用户名称")}<input required maxLength={50} autoComplete="off" value={name} onChange={e => setName(e.target.value)} /></label>}
      {user && <div className="admin-toggles-row">
        <label className="admin-checkbox-label"><input type="checkbox" checked={enabled} onChange={e => setEnabled(e.target.checked)} />{t("启用账号")}</label>
        <label className="admin-checkbox-label"><input type="checkbox" checked={admin} onChange={e => setAdmin(e.target.checked)} />{t("管理员权限")}</label>
      </div>}
      {groups && <label>{t("角色组")}<select value={groupId ?? ""} onChange={e => {
        const nextId = Number(e.target.value);
        const nextGroup = groups.groups.find(group => group.id === nextId);
        setGroupId(nextId);
        if (storageLocationId !== null && nextGroup?.values.storageLocationIds.length &&
            !nextGroup.values.storageLocationIds.includes(storageLocationId)) setStorageLocationId(null);
      }}>{groups.groups.map(group => <option key={group.id} value={group.id}>{group.values.name}</option>)}</select></label>}
      <label className="admin-checkbox-label"><input type="checkbox" checked={quotaInherited}
        onChange={e => setQuotaInherited(e.target.checked)} />{t("继承角色组容量配额")}</label>
      {!quotaInherited && <><label className="admin-checkbox-label"><input type="checkbox" checked={quota === null}
        onChange={e => setQuota(e.target.checked ? null : 10 * 1024 ** 3)} />{t("个人不限容量")}</label>
        {quota !== null && <label>{t("个人容量配额（GiB，0 为禁止上传）")}<input type="number" min={0} max={8388607} step="any" required
          value={quota / 1024 ** 3} onChange={e => setQuota(Math.round(Number(e.target.value) * 1024 ** 3))} /></label>}</>}
      <p className="hint">{quotaInherited ? t("容量依角色组设置，转组后会重新计算。") : t("个人容量覆盖角色组；不影响已有图片。")}</p>
      {user && storage && <label>{t("新上传存储位置")}<select value={storageLocationId ?? ""}
        onChange={e => setStorageLocationId(e.target.value ? Number(e.target.value) : null)}>
        <option value="">{t("使用组／站点默认")}</option>
        {storage.locations.filter(item => ((item.enabled && (item.kind === "local" || item.lastTestedAt)) &&
          (!allowedIds.length || allowedIds.includes(item.id))) || item.id === storageLocationId)
          .map(item => <option key={item.id} value={item.id}>{item.name}{!item.enabled ? t("（已停用）") : !item.lastTestedAt && item.kind === "s3" ? t("（未测通）") : ""}</option>)}
      </select></label>}
      {user && storage && <p className="hint">{t("只影响此用户的新上传；已有图片不搬移。可选角色组允许且已测通的位置。")}</p>}
      {storageError && <p role="alert" className="error">{t("无法加载存储位置：")}{storageError}{t("；其他用户设置仍可保存。")}</p>}
      <label>{user ? t("重设密码（留白则保留）") : t("密码")}<input type="password" required={!user} minLength={10} maxLength={200}
        autoComplete="new-password" value={password} onChange={e => setPassword(e.target.value)} /></label>
      {user && <p className="hint">{t("停用账号或重设密码会结束该账号现有登录。降低配额不会删除图片。")}</p>}
      <div className="actions"><button type="submit" className="primary">{busy ? t("保存中…") : user ? t("确认保存变更") : t("建立用户")}</button></div>
    </fieldset>
  </form>;
}

export function AdminUserManager({ changed, dirtyChanged }: { changed?: () => void; dirtyChanged: (dirty: boolean) => void }) {
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [groups, setGroups] = useState<GroupSettings | null>(null);
  const [next, setNext] = useState<number | null>(null);
  const [busy, setBusy] = useState(true);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const [editing, setEditing] = useState<AdminUser | "new" | null>(null);
  const [revision, setRevision] = useState(0);
  useEffect(() => { if (!editing) dirtyChanged(false); }, [editing, dirtyChanged]);
  useEffect(() => {
    let active = true; setBusy(true); setError("");
    Promise.all([api<AdminUserPage>("/admin/users?limit=30"), api<GroupSettings>("/admin/groups")]).then(([page, groupSettings]) => {
      if (active) { setUsers(page.items); setNext(page.next); setGroups(groupSettings); }
    }).catch(e => { if (active) setError(e.message); }).finally(() => { if (active) setBusy(false); });
    return () => { active = false; };
  }, [revision]);
  if (editing) return <UserForm user={editing === "new" ? null : editing} close={() => { dirtyChanged(false); setEditing(null); }} saved={() => {
    dirtyChanged(false); setEditing(null); setSuccess(t("用户资料已保存。")); setRevision(v => v + 1); changed?.();
  }} dirtyChanged={dirtyChanged} />;
  return <div className="admin-users-list-pane">
    <div className="admin-subhead"><span>{t("已加载")}{users.length}{t("位用户")}</span><button className="primary" onClick={() => setEditing("new")}>{t("建立用户")}</button></div>
    {success && <p className="success-banner" role="status">{success}</p>}
    {error && <p className="error" role="alert">{error}<button onClick={() => setRevision(v => v + 1)}>{t("重新加载")}</button></p>}
    <div className="admin-table-container"><table className="admin-table"><thead><tr>
      <th>{t("用户")}</th><th>{t("管理权限")}</th><th>{t("角色组")}</th><th>{t("状态")}</th><th>{t("容量用量")}</th><th>{t("操作")}</th>
    </tr></thead><tbody>{users.map(u => <tr key={u.id}>
      <td><strong>{u.name}</strong></td><td>{u.admin ? t("管理员") : t("一般用户")}</td>
      <td>{groups?.groups.find(group => group.id === u.groupId)?.values.name || tf("组 {0}", u.groupId)}</td><td>{u.enabled ? t("启用") : t("停用")}</td>
      <td>{formatBytes(u.usedBytes)} / {formatBytes(u.quotaBytes)}{u.quotaInherited ? t(" · 继承") : t(" · 个人覆盖")}</td>
      <td><button aria-label={tf("编辑 {0}", u.name)} onClick={() => setEditing(u)}>{t("编辑")}</button></td>
    </tr>)}</tbody></table></div>
    {busy && <p role="status">{t("正在加载用户…")}</p>}
    {next && <div className="admin-pager-row"><button disabled={busy} onClick={async () => {
      setBusy(true); setError("");
      try {
        const page = await api<AdminUserPage>(`/admin/users?limit=30&after=${next}`);
        setUsers(old => [...old, ...page.items.filter(u => !old.some(v => v.id === u.id))]); setNext(page.next);
      } catch (e) { setError((e as Error).message); } finally { setBusy(false); }
    }}>{t("加载更多用户")}</button></div>}
  </div>;
}
