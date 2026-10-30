import { t, tf } from "../../locales/i18n";
import { useEffect, useState } from "react";
import { api, albumsUrl, type AdminUser, type AdminUserPage, type AlbumPage } from "../../services/api";
import { UploadAlbumPicker } from "../upload/UploadAlbumPicker";

export function MetadataScopeSelector({ userIds, albumIds, changeUsers, changeAlbums }: {
  userIds: number[]; albumIds: number[];
  changeUsers: (ids: number[]) => void; changeAlbums: (ids: number[]) => void;
}) {
  const [users, setUsers] = useState<AdminUser[]>([]);
  const [next, setNext] = useState<number | null>(null);
  const [userError, setUserError] = useState("");
  const [userBusy, setUserBusy] = useState(false);
  const [filter, setFilter] = useState("");
  const [albumNames, setAlbumNames] = useState<Record<number, string>>({});
  const [picker, setPicker] = useState(false);

  useEffect(() => {
    let active = true;
    setUserBusy(true); setUserError("");
    api<AdminUserPage>("/admin/users?limit=100")
      .then(page => { if (active) { setUsers(page.items); setNext(page.next); } })
      .catch(reason => { if (active) setUserError((reason as Error).message); })
      .finally(() => { if (active) setUserBusy(false); });
    return () => { active = false; };
  }, []);

  useEffect(() => {
    let active = true;
    const missing = albumIds.filter(id => albumNames[id] === undefined);
    if (!missing.length) return;
    Promise.allSettled(missing.map(id => api<AlbumPage>(albumsUrl(id, "mine", null, 1))))
      .then(results => {
        if (!active) return;
        setAlbumNames(current => ({...current, ...Object.fromEntries(results.map((result, index) => [missing[index],
          result.status === "fulfilled" ? result.value.path.map(part => part.name).join(" / ") || tf("相册 {0}", missing[index]) : t("当前账户无法读取此相册"),
        ]))}));
      });
    return () => { active = false; };
  }, [albumIds, albumNames]);

  const visibleUsers = users.filter(user => user.admin && user.name.toLocaleLowerCase().includes(filter.trim().toLocaleLowerCase()));
  return <div className="metadata-scope-selector">
    <div><strong>{t("允许的管理员账户")}</strong><p className="hint">{t("按名称选择可发起任务的管理员；只有同时位于允许相册内的本人素材可用。")}</p></div>
    {userError && <p className="error" role="alert">{t("用户列表读取失败：")}{userError}</p>}
    {userBusy && <p role="status">{t("正在加载用户…")}</p>}
    {!userError && <>
      <label>{t("筛选已加载用户")}<input value={filter} onChange={event => setFilter(event.target.value)} placeholder={t("输入用户名")} /></label>
      <div className="metadata-user-list">{visibleUsers.map(user => <label key={user.id}>
        <input type="checkbox" checked={userIds.includes(user.id)} onChange={event => changeUsers(event.target.checked
          ? [...userIds, user.id] : userIds.filter(id => id !== user.id))} />
        <span>{user.name}{!user.enabled && t("（已停用）")}</span>
      </label>)}
      {!visibleUsers.length && !userBusy && <p className="hint">{t("已加载的用户中没有匹配项。")}</p>}</div>
      {next && <button type="button" disabled={userBusy} onClick={async () => {
        setUserBusy(true); setUserError("");
        try {
          const page = await api<AdminUserPage>(`/admin/users?limit=100&after=${next}`);
          setUsers(current => [...current, ...page.items.filter(item => !current.some(old => old.id === item.id))]);
          setNext(page.next);
        } catch (reason) { setUserError((reason as Error).message); }
        finally { setUserBusy(false); }
      }}>{t("加载更多用户")}</button>}
    </>}
    {userIds.filter(id => !users.some(user => user.id === id && user.admin)).map(id => <p className="hint" key={id}>
      {users.find(user => user.id === id)?.name || tf("已保存用户 #{0}", id)}{t("当前不是可选管理员或尚未加载；可继续加载用户或移除此项。")}<button type="button" onClick={() => changeUsers(userIds.filter(value => value !== id))}>{t("移除")}</button>
    </p>)}

    <div className="metadata-scope-albums"><strong>{t("允许的相册")}</strong>
      <p className="hint">{t("逐层选择自己可管理的相册；授权只作用于所选相册的直属素材，不递归包含子相册。")}</p>
      <button type="button" onClick={() => setPicker(true)}>{t("添加相册")}</button>
      {!albumIds.length && <p className="hint">{t("尚未选择相册，外部服务不会收到图库素材。")}</p>}
      <ul>{albumIds.map(id => <li key={id}><span>{albumNames[id] || t("正在读取相册路径…")}</span>
        <button type="button" aria-label={tf("移除相册 {0}", albumNames[id] || id)}
          onClick={() => changeAlbums(albumIds.filter(value => value !== id))}>{t("移除")}</button></li>)}</ul>
    </div>
    {picker && <UploadAlbumPicker allowCreate={false} title={t("添加允许相册")}
      description={t("仅列出当前账户可管理的相册；允许范围只包含所选相册的直属素材。")}
      emptyHint={t("这一层没有子相册。")} close={() => setPicker(false)}
      choose={id => { if (!albumIds.includes(id)) changeAlbums([...albumIds, id]); setPicker(false); }} />}
  </div>;
}
