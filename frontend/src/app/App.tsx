import { t, tf } from "../locales/i18n";
import { AppHeader } from "./AppHeader";
import { appearanceStyle } from "./appearance";
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import {
  api,
  ApiError,
  albumsUrl,
  baseUploadFormats,
  type Album,
  type AlbumPage,
  type Photo,
  type PhotoPage,
  type SiteInfo,
  type UploadPreferences,
  type User,
} from "../services/api";
import { AlbumWorkspace } from "../pages/albums/AlbumWorkspace";
import { AlbumEditor } from "../pages/albums/AlbumEditor";
import { AccountDialog } from "../pages/personal/AccountDialog";
import { SetupWizard } from "../pages/personal/SetupWizard";
import { EmailActionDialog, EmailRecoveryDialog } from "../pages/personal/EmailRecoveryDialog";
import { AccountPanel } from "../pages/personal/AccountPanel";
import { PersonalSettingsPage } from "../pages/personal/PersonalSettingsPage";
import { AdminPanel, adminFormScope } from "../pages/admin/AdminPanel";
import { Modal } from "../components/Modal";
import { UploadPage } from "../pages/upload/UploadPage";
import { ArtworkPage } from "../pages/artwork/ArtworkPage";
import { TransparencyProvider } from "../components/TransparencyPreferences";
import { ExploreSquare } from "../pages/explore/ExploreSquare";
import { CollectionPage } from "../pages/collections/CollectionPage";
import { LandingHero } from "../pages/landing/LandingHero";
import { SiteAnnouncement, SiteFooter } from "../pages/landing/SitePublicContent";
import { MetadataWorkspace } from "../pages/metadata/MetadataWorkspace";
import { LocalTagWorkspace } from "../pages/local-tags/LocalTagWorkspace";
import { defaultHomepage } from "./homepage";
import { BrandingContext, defaultBranding } from "./branding";
import { useInterfacePreferences } from "../hooks/interface-preferences";
import { setLocale } from "../locales/i18n";
import defaultLogo from "../assets/planisphere-plana.png";
import type { PhotoFeedCache } from "../hooks/usePhotoFeed";
import {clearFeedArchives} from "../hooks/feedWindow";
import { cursors, metadataQuery } from "./navigation";

type ScrollAnchor = {id: number | null; offset: number; y: number; focusId: number | null};

function captureScrollAnchor(): ScrollAnchor {
  const activeCard = (document.activeElement as HTMLElement | null)?.closest<HTMLElement>(".photo-card[data-photo-id]");
  const cards = [...document.querySelectorAll<HTMLElement>(".photo-card[data-photo-id]")];
  const visible = (element: HTMLElement) => {
    const rect = element.getBoundingClientRect();
    return rect.bottom > 0 && rect.top < window.innerHeight;
  };
  const card = activeCard && visible(activeCard) ? activeCard : cards.find(visible);
  const id = card ? Number(card.dataset.photoId) || null : null;
  return {id, offset: card?.getBoundingClientRect().top ?? 0, y: window.scrollY,
    focusId: activeCard ? Number(activeCard.dataset.photoId) || null : null};
}

export function App() {
  const [url, setUrl] = useState(location.search);
  const params = new URLSearchParams(url);
  const albumId = Number(params.get("album")) || null;
  const photoId = params.get("scope") === "metadata" ? null : Number(params.get("photo")) || null;
  const metadataMediaId = Number(params.get("media")) || null;
  const collectionParams = new URLSearchParams(url);
  collectionParams.delete("photo");
  const collectionQuery = collectionParams.toString();
  const scopeParam = params.get("scope");

  const [user, setUser] = useState<User | null>(null);
  const [siteInfo, setSiteInfo] = useState<SiteInfo | null>(null);
  const [collectionsError, setCollectionsError] = useState("");
  const [uploadPreferences, setUploadPreferences] = useState<UploadPreferences | null>(null);
  const [uploadPreferencesError, setUploadPreferencesError] = useState("");
  const [uploadPreferencesLoading, setUploadPreferencesLoading] = useState(false);
  const [preferencesRevision, setPreferencesRevision] = useState(0);
  const listPageSize = siteInfo?.upload?.listPageSize ?? 48;
  const [sessionReady, setSessionReady] = useState(false);
  const interfacePreference = useInterfacePreferences(user, sessionReady, siteInfo?.branding?.defaultLocale);

  // Homepage and public feed are separate destinations.
  const scope = scopeParam === "mine" || scopeParam === "public" ? scopeParam
    : scopeParam === "admin" ? "admin" : scopeParam === "metadata" ? "metadata" : scopeParam === "local-tags" ? "local-tags" : scopeParam === "profile" ? "profile"
      : scopeParam === "upload" ? "upload" : scopeParam === "explore" ? "explore" : scopeParam === "collections" ? "collections" : scopeParam === "home" ? "home" : user ? "mine" : "home";
  const artworkScope = scope === "mine" || (scope === "explore" || scope === "collections") && params.get("visibility") === "mine" ? "mine" : "public";

  const albumStack = cursors(params, "ac");
  const [page, setPage] = useState<AlbumPage | null>(null);
  const [photos, setPhotos] = useState<PhotoPage>({ items: [], next: null });
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [siteError, setSiteError] = useState("");
  const [siteBusy, setSiteBusy] = useState(false);
  const [sessionError, setSessionError] = useState("");
  const [sessionBusy, setSessionBusy] = useState(false);
  const [revision, setRevision] = useState(0);

  // Dialog & Modal states
  const [accountDialog, setAccountDialog] = useState<"setup" | "login" | "register" | null>(null);
  const [recoverPassword, setRecoverPassword] = useState(false);
  const [emailAction, setEmailAction] = useState<{ action: "verify" | "reset"; token: string } | null>(() => {
    const query = new URLSearchParams(location.search);
    const action = query.get("emailAction");
    return action === "verify" || action === "reset" ? {action, token: query.get("token") || ""} : null;
  });
  const [showAccountPanel, setShowAccountPanel] = useState(false);
  const [editor, setEditor] = useState<Album | "new" | null>(null);
  const [creationParent, setCreationParent] = useState<number | null>(null);
  const [viewerPhoto, setViewerPhoto] = useState<Photo | null>(null);
  const [updatedPhoto, setUpdatedPhoto] = useState<Photo | null>(null);

  const scrolls = useRef(new Map<string, ScrollAnchor>());
  const scrollsByUrl = useRef(new Map<string, ScrollAnchor>());
  const entryId = useRef<string>(history.state?.galleryEntryId || crypto.randomUUID());
  const locations = useRef(new Map<string, string>());
  const photoCache = useRef<PhotoFeedCache>(new Map());
  const restore = useRef<ScrollAnchor | null>({id: null, offset: 0, y: 0, focusId: null});
  const [restoreRevision, setRestoreRevision] = useState(0);
  const artworkTrigger = useRef<HTMLElement | null>(null);
  const restoreArtworkFocus = useRef(false);
  const adminDirty = useRef(false);
  const metadataDirtyChanged = useCallback((dirty: boolean) => { adminDirty.current = dirty; }, []);
  const activeLocation = useRef(location.search);
  const [pendingAdminNavigation, setPendingAdminNavigation] = useState<string | null>(null);

  useLayoutEffect(() => {
    history.replaceState({...history.state, galleryEntryId: entryId.current}, "", location.href);
  }, []);

  const saveScroll = useCallback(() => {
    const anchor = captureScrollAnchor();
    scrolls.current.set(entryId.current, anchor);
    scrollsByUrl.current.set(activeLocation.current, anchor);
    while (scrolls.current.size > 40) scrolls.current.delete(scrolls.current.keys().next().value!);
    while (scrollsByUrl.current.size > 20) scrollsByUrl.current.delete(scrollsByUrl.current.keys().next().value!);
  }, []);

  useLayoutEffect(() => {
    const clean = new URL(location.href);
    if (!clean.searchParams.has("emailAction") && !clean.searchParams.has("token")) return;
    clean.searchParams.delete("emailAction");
    clean.searchParams.delete("token");
    history.replaceState(history.state, "", clean.pathname + clean.search + clean.hash);
    activeLocation.current = location.search;
    setUrl(location.search);
  }, []);

  const commitNavigation = useCallback((query: string) => {
    const previous = new URLSearchParams(location.search);
    previous.delete("photo");
    locations.current.set(
      `${previous.get("scope") || "home"}:${previous.get("album") || "root"}`,
      previous.toString(),
    );
    saveScroll();
    entryId.current = crypto.randomUUID();
    history.pushState({...history.state, galleryEntryId: entryId.current}, "", "/?" + query);
    activeLocation.current = location.search;
    restore.current = scrollsByUrl.current.get("?" + query) || {id: null, offset: 0, y: 0, focusId: null};
    setUrl(location.search);
  }, [saveScroll]);

  const navigate = useCallback((query: string) => {
    if ("?" + query === location.search) return;
    const current = new URLSearchParams(location.search);
    const next = new URLSearchParams(query);
    const keepAdminForms = current.get("scope") === "admin" && next.get("scope") === "admin" &&
      adminFormScope(current.get("section") || "settings", current.get("group")) === adminFormScope(next.get("section") || "settings", next.get("group"));
    if (!keepAdminForms && adminDirty.current) { setPendingAdminNavigation(query); return; }
    if (!keepAdminForms) adminDirty.current = false;
    commitNavigation(query);
  }, [commitNavigation]);

  const go = (id: number | null) =>
    navigate(
      locations.current.get(`${scope}:${id || "root"}`) ||
        `scope=${scope}${id ? `&album=${id}` : ""}`,
    );

  const refresh = () => setRevision((v) => v + 1);

  // Popstate
  useEffect(() => {
    const previousRestoration = history.scrollRestoration;
    history.scrollRestoration = "manual";
    const pop = () => {
      const current = new URLSearchParams(activeLocation.current);
      const next = new URLSearchParams(location.search);
      const keepAdminForms = current.get("scope") === "admin" && next.get("scope") === "admin" &&
        adminFormScope(current.get("section") || "settings", current.get("group")) === adminFormScope(next.get("section") || "settings", next.get("group"));
      if (!keepAdminForms && adminDirty.current) {
        const target = location.search.slice(1);
        history.pushState({...history.state, galleryEntryId: entryId.current}, "", "/" + activeLocation.current);
        setPendingAdminNavigation(target);
        return;
      }
      if (!keepAdminForms) adminDirty.current = false;
      if (current.has("photo") && !next.has("photo")) restoreArtworkFocus.current = true;
      saveScroll();
      entryId.current = history.state?.galleryEntryId || crypto.randomUUID();
      activeLocation.current = location.search;
      restore.current = scrolls.current.get(entryId.current) || scrollsByUrl.current.get(location.search) ||
        {id: null, offset: 0, y: 0, focusId: null};
      setUrl(location.search);
    };
    window.addEventListener("popstate", pop);
    return () => { window.removeEventListener("popstate", pop); history.scrollRestoration = previousRestoration; };
  }, [saveScroll]);

  useEffect(() => {
    const warn = (event: BeforeUnloadEvent) => { if (adminDirty.current) { event.preventDefault(); event.returnValue = ""; } };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, []);

  // Fetch Site Info
  const loadSiteInfo = useCallback(() => {
    setSiteBusy(true);
    api<SiteInfo>("/site")
      .then((data) => { setSiteInfo(data); setSiteError(""); })
      .catch((e) => setSiteError(tf("站点设置加载失败：{0}", e.message)))
      .finally(() => setSiteBusy(false));
  }, []);

  useEffect(() => {
    loadSiteInfo();
  }, [loadSiteInfo]);

  useEffect(() => {
    if (scope !== "collections") return;
    api<{items: unknown[]}>("/collection-categories")
      .then(() => setCollectionsError(""))
      .catch(reason => setCollectionsError(reason instanceof ApiError && reason.status === 404 ? "" : (reason as Error).message));
  }, [scope]);

  useEffect(() => {
    if (!siteInfo) return;
    document.title = siteInfo.name;
    document.querySelector('meta[name="description"]')?.setAttribute("content", siteInfo.description || siteInfo.name);
    document.querySelector('meta[name="keywords"]')?.setAttribute("content", siteInfo.siteContent?.keywords || "");
    document.querySelector('link[rel="icon"]')?.setAttribute("href", siteInfo.branding?.favicon || defaultLogo);
  }, [siteInfo]);

  // Fetch Session
  const loadSession = useCallback(() => {
    setSessionBusy(true);
    api<{ user: User | null; needsSetup: boolean }>("/session")
      .then((s) => {
        setUser(s.user);
        setSessionReady(true);
        setSessionError("");
        if (s.needsSetup) setAccountDialog("setup");
      })
      .catch((e) => setSessionError(e.message))
      .finally(() => setSessionBusy(false));
  }, []);
  useEffect(() => { loadSession(); }, [loadSession]);

  useEffect(() => {
    if (!user) { setUploadPreferences(null); setUploadPreferencesError(""); setUploadPreferencesLoading(false); return; }
    let active = true;
    setUploadPreferences(null); setUploadPreferencesError(""); setUploadPreferencesLoading(true);
    api<UploadPreferences>("/me/upload-preferences")
      .then(value => { if (active) { setUploadPreferences(value); setUploadPreferencesError(""); } })
      .catch(reason => { if (active) setUploadPreferencesError((reason as Error).message); })
      .finally(() => { if (active) setUploadPreferencesLoading(false); });
    return () => { active = false; };
  }, [user?.id, preferencesRevision]);

  // Fetch Albums & Photos when viewing Album scopes
  useEffect(() => {
    if (!sessionReady || scope === "explore" || scope === "collections" || scope === "home" || scope === "upload" || scope === "admin" || scope === "metadata" || scope === "local-tags" || scope === "profile") {
      setLoading(false);
      return;
    }
    let active = true;
    setLoading(true);
    setError("");
    setPage(null);
    setPhotos({ items: [], next: null });
    const p = new URLSearchParams(collectionQuery);
    const id = Number(p.get("album")) || null;
    const view = scope === "mine" ? "mine" : "public";

    api<AlbumPage>(albumsUrl(id, view, cursors(p, "ac").at(-1) || null, listPageSize))
      .then(async albumPage => {
        if (view === "public" && id && !albumPage.effectivePublic) {
          throw new Error(t("找不到公开相册，或此相册的父层未公开。"));
        }
        const mediaPage = id ? await api<PhotoPage>(`/albums/${id}/media?scope=${view}&limit=${listPageSize}`) : { items: [], next: null };
        return [albumPage, mediaPage] as const;
      })
      .then(([a, b]) => {
        if (active) {
          setPage(a);
          setPhotos(b);
          setLoading(false);
        }
      })
      .catch((e) => {
        if (active) {
          setError(e.message);
          setLoading(false);
        }
      });
    return () => {
      active = false;
    };
  }, [collectionQuery, revision, sessionReady, user, scope, listPageSize]);

  useEffect(() => {
    if (loading || !sessionReady || restore.current === null) return;
    if (!photoId && (scope === "mine" || scope === "public") && (!page || (albumId && page.path.at(-1)?.id !== albumId))) return;
    const anchor = restore.current;
    const wallScope = !photoId && (scope === "mine" || scope === "public" || scope === "explore");
    let frame = 0;
    let timeout = 0;
    let observer: MutationObserver | null = null;
    const finish = () => {
      observer?.disconnect(); clearTimeout(timeout);
      restore.current = null;
      if (restoreArtworkFocus.current) {
        const focusId = anchor.focusId || anchor.id;
        const button = focusId ? document.querySelector<HTMLElement>(`.photo-card[data-photo-id="${focusId}"] .photo-open`) : null;
        if (button) button.focus({preventScroll: true});
        else if (artworkTrigger.current?.isConnected) artworkTrigger.current.focus({preventScroll: true});
        restoreArtworkFocus.current = false;
      }
      setRestoreRevision(value => value + 1);
    };
    const attempt = () => {
      if (wallScope && anchor.id) {
        const element = document.querySelector<HTMLElement>(`.photo-card[data-photo-id="${anchor.id}"]`);
        if (!element) return false;
        window.scrollTo(0, window.scrollY + element.getBoundingClientRect().top - anchor.offset);
      } else window.scrollTo(0, wallScope ? anchor.y : 0);
      finish(); return true;
    };
    frame = requestAnimationFrame(() => {frame = requestAnimationFrame(() => {
      if (attempt()) return;
      observer = new MutationObserver(() => {attempt();});
      observer.observe(document.querySelector("main.main-content") || document.body, {childList: true, subtree: true});
      timeout = window.setTimeout(() => {window.scrollTo(0, anchor.y); finish();}, 6000);
    });});
    return () => {cancelAnimationFrame(frame); observer?.disconnect(); clearTimeout(timeout);};
  }, [loading, sessionReady, url, scope, photoId, restoreRevision]);

  function openPhoto(photo: Photo) {
    if (!photoId) artworkTrigger.current = document.activeElement as HTMLElement;
    setViewerPhoto(photo);
    const target = new URLSearchParams(collectionQuery);
    target.set("photo", String(photo.id));
    navigate(target.toString());
  }

  function setCursor(key: string, values: number[]) {
    const p = new URLSearchParams(url);
    p.set(key, values.join(","));
    navigate(p.toString());
  }

  async function logout() {
    try {
      await api("/logout", "POST");
      await api("/session");
      setViewerPhoto(null);
      setUpdatedPhoto(null);
      locations.current.clear();
      scrolls.current.clear();
      photoCache.current.clear();
      clearFeedArchives();
      setUser(null);
      navigate("scope=home");
    } catch (e) {
      setError((e as Error).message);
    }
  }

  const canCreate = scope === "mine" && !!user && (!albumId || !!page?.canEdit);
  function createChild(parent: number | null) {
    setCreationParent(parent);
    setEditor("new");
  }
  function openEditor(value: Album | "new") {
    if (value === "new") createChild(albumId);
    else setEditor(value);
  }

  function signedIn(value: User) {
    photoCache.current.clear();
    clearFeedArchives();
    setUpdatedPhoto(null);
    setUser(value);
    setAccountDialog(null);
    if (scope !== "upload") navigate("scope=mine");
    refresh();
  }

  setLocale(interfacePreference.values.locale, siteInfo?.branding?.timeZone || defaultBranding.timeZone);
  return (
    <TransparencyProvider userId={user?.id || null} siteDefault={siteInfo?.transparency} sessionReady={sessionReady}>
    <BrandingContext.Provider value={{...(siteInfo?.branding || defaultBranding), defaultLocale: interfacePreference.values.locale}}>
    <div className={"app-layout" + (scope === "home" ? " guest-home" : "")}
      style={scope === "home" ? appearanceStyle(siteInfo?.appearance, siteInfo?.branding?.overlayOpacity) : undefined}>
      <AppHeader user={user} siteInfo={siteInfo} scope={scope}
        navigate={navigate} metadata={() => void metadataQuery(scope, albumId, photoId, viewerPhoto).then(navigate)} localTags={() => {
          const target = new URLSearchParams({scope: "local-tags"});
          if (photoId) target.set("media", String(photoId));
          navigate(target.toString());
        }} account={setAccountDialog}
        profile={() => setShowAccountPanel(true)} admin={() => navigate("scope=admin")}
        interfaceValues={interfacePreference.values} interfaceBusy={interfacePreference.busy || interfacePreference.loading}
        changeInterface={value => void interfacePreference.change(value)} />
      {interfacePreference.error && <p className="interface-error" role="alert">{t(interfacePreference.error)}
        {user && <button type="button" onClick={interfacePreference.retry}>{t("重试读取")}</button>}</p>}
      {sessionError && <p className="interface-error" role="alert" aria-busy={sessionBusy}>{sessionError}{" "}
        <button type="button" disabled={sessionBusy} onClick={loadSession}>{t("重试读取")}</button></p>}
      {siteError && <p className="interface-error" role="alert" aria-busy={siteBusy}>{siteError}{" "}
        <button type="button" disabled={siteBusy} onClick={loadSiteInfo}>{t("重试读取")}</button></p>}

      {!photoId && scope !== "admin" && scope !== "metadata" && scope !== "local-tags" && siteInfo?.siteContent?.announcement &&
        <SiteAnnouncement html={siteInfo.siteContent.announcement.html} />}

      <main hidden={!!photoId} className={scope === "explore" ? "main-content explore-main" :
        scope === "mine" || scope === "public" ? "main-content album-workspace" : "main-content"}>
        {(scope === "explore" || scope === "collections" || scope === "home" || scope === "upload" || scope === "admin" || scope === "metadata" || scope === "local-tags" || scope === "profile") && error && <p className="error" role="alert">{error}</p>}
          {scope === "profile" ? (user ? <PersonalSettingsPage user={user} preferences={uploadPreferences}
            alphaEnabled={!!siteInfo?.transparency}
            alphaCapabilities={siteInfo?.alphaBackfillCapabilities}
            preferencesError={uploadPreferencesError} preferencesSaved={setUploadPreferences} dirtyChanged={metadataDirtyChanged}
            mediaRestored={refresh} />
            : <div className="empty"><h1>{t("个人设置")}</h1><p>{t("请先登录。")}</p><button onClick={() => setAccountDialog("login")}>{t("登录")}</button></div>
          ) : scope === "admin" ? (user?.admin ? <AdminPanel key={adminFormScope(params.get("section") || "settings", params.get("group"))} section={params.get("section") || "settings"} group={params.get("group")}
            changeGroup={(group, saved) => {
              const target = `scope=admin&section=groups${group ? `&group=${encodeURIComponent(group)}` : ""}`;
              if (saved) { adminDirty.current = false; commitNavigation(target); }
              else navigate(target);
            }}
          siteName={siteInfo?.name || "Planisphere"}
          homepage={siteInfo?.homepage || defaultHomepage}
          branding={siteInfo?.branding || defaultBranding}
          uploadFormats={siteInfo?.uploadCapabilities?.formats ?? baseUploadFormats}
          transparencyEnabled={!!siteInfo?.transparency}
          appearance={siteInfo?.appearance}
          dirtyChanged={dirty => {adminDirty.current = dirty;}}
          changeSection={section => navigate(new URLSearchParams({scope:"admin", section}).toString())}
          onSettingsChanged={() => {
            loadSiteInfo();
            setPreferencesRevision(value => value + 1);
            api<{user: User | null}>("/session").then(s => {
              setUser(s.user);
              if (!s.user?.admin) navigate(s.user ? "scope=mine" : "scope=home");
              if (!s.user) {photoCache.current.clear(); clearFeedArchives();}
            }).catch(e => setError(e.message));
          }} /> : <div className="empty"><h1>{t("管理中心")}</h1><p>{sessionReady ? t("请以有管理权限的账号登录。") : t("正在确认账户权限…")}</p>
            {sessionReady && !user && <button onClick={() => setAccountDialog("login")}>{t("登录")}</button>}</div>
        ) : scope === "metadata" ? (user?.admin
          ? <MetadataWorkspace key={`${albumId || "root"}:${metadataMediaId || "none"}`}
              initialAlbumId={albumId} initialMediaId={metadataMediaId} ownerId={user.id}
              dirtyChanged={metadataDirtyChanged}
              openSettings={section => navigate(new URLSearchParams({scope: "admin", section}).toString())} />
          : <div className="empty"><h1>{t("元数据补充")}</h1><p>{sessionReady ? t("仅管理员可使用。") : t("正在确认账户权限…")}</p></div>
        ) : scope === "local-tags" ? (user?.admin
          ? <LocalTagWorkspace initialMediaId={metadataMediaId}
              openSettings={() => navigate("scope=admin&section=local-tags")}
              openArtwork={id => navigate(`scope=mine&photo=${id}`)} />
          : <div className="empty"><h1>{t("本地自动打标")}</h1><p>{sessionReady ? t("仅管理员可使用。") : t("正在确认账户权限…")}</p></div>
        ) : scope === "home" ? (
          <LandingHero active={!photoId} settings={siteInfo?.homepage || defaultHomepage}
            onAction={action => navigate(`scope=${action}`)}
            onOpenAlbum={id => navigate(`scope=public&album=${id}`)} />
        ) : scope === "upload" ? (
          <UploadPage user={user} siteInfo={siteInfo} albumId={albumId}
            preferences={uploadPreferences} preferencesError={uploadPreferencesError}
            preferencesLoading={uploadPreferencesLoading}
            login={() => setAccountDialog("login")} navigate={navigate}
            uploaded={() => setPreferencesRevision(value => value + 1)}
            retryPreferences={() => setPreferencesRevision(value => value + 1)} />
        ) : scope === "explore" ? (
          <ExploreSquare key={revision} onOpenPhoto={openPhoto} queryString={collectionQuery} navigate={navigate}
            updatedPhoto={updatedPhoto} pageSize={listPageSize} user={user} alphaEnabled={!!siteInfo?.transparency}
            cache={photoCache.current} restoreAnchorId={restore.current?.id} restoreAnchorY={restore.current?.y} />
        ) : scope === "collections" ? (
          <CollectionPage key={revision} user={user} queryString={collectionQuery} navigate={navigate} featureError={collectionsError} />
        ) : (
          <AlbumWorkspace albumId={albumId} scope={scope === "mine" ? "mine" : "public"}
            page={page} photos={photos} user={user} siteInfo={siteInfo} albumStack={albumStack}
            canCreate={canCreate} loading={loading} error={error} updatedPhoto={updatedPhoto}
            photoCache={photoCache.current} listPageSize={listPageSize} go={go} openEditor={openEditor}
            upload={() => navigate(`scope=upload&album=${albumId}`)} refresh={refresh}
            setCursor={setCursor} openPhoto={openPhoto} setError={setError}
            restoreAnchorId={restore.current?.id} restoreAnchorY={restore.current?.y} />
        )}
      </main>
      {!photoId && scope !== "admin" && scope !== "metadata" && scope !== "local-tags" && siteInfo?.siteContent && <SiteFooter content={siteInfo.siteContent} />}
      {photoId && <ArtworkPage key={`${user?.id || "guest"}:${artworkScope}:${photoId}`} id={photoId} initialPhoto={viewerPhoto} user={user}
        scope={artworkScope}
        metadataSaved={details => {
          const updated = { ...details, albumPath: details.albumPath.map(part => part.name).join(" / ") };
          setViewerPhoto(updated); setUpdatedPhoto(updated);
          setPhotos(previous => ({ ...previous, items: previous.items.map(photo => photo.id === updated.id ? { ...photo, ...updated } : photo) }));
          for (const [key, entry] of photoCache.current) photoCache.current.set(key, {...entry,
            batches: entry.batches.map(batch => ({...batch,
              items: batch.items.map(photo => photo.id === updated.id ? {...photo, ...updated} : photo)}))});
        }}
        mediaTrashed={details => {
          const gone: Photo = {...details, albumPath: details.albumPath.map(part => part.name).join(" / "), status: "trashed"};
          setUpdatedPhoto(gone); setViewerPhoto(null);
          setPhotos(previous => ({...previous, items: previous.items.filter(photo => photo.id !== gone.id)}));
          for (const [key, entry] of photoCache.current) photoCache.current.set(key, {...entry,
            batches: entry.batches.map(batch => ({...batch,
              items: batch.items.filter(photo => photo.id !== gone.id)}))});
          refresh();
        }}
        mediaRestored={() => {setUpdatedPhoto(null); refresh();}}
        back={() => { restoreArtworkFocus.current = true; navigate(collectionQuery); }}
        openPhoto={openPhoto}
        openAlbum={id => navigate(`scope=${artworkScope}&album=${id}`)}
        openLocalTags={() => navigate(new URLSearchParams({scope: "local-tags", media: String(photoId)}).toString())}
        searchTag={tag => navigate(new URLSearchParams({scope: "explore", ...(artworkScope === "mine" ? {visibility: "mine"} : {}), q: `tag:${JSON.stringify(tag)}`}).toString())} />}

      {accountDialog === "setup" && <SetupWizard siteName={siteInfo?.name || "Planisphere"}
        locale={interfacePreference.values.locale}
        localeError={interfacePreference.error}
        changeLocale={locale => void interfacePreference.change({...interfacePreference.values, locale})}
        done={value => { signedIn(value); loadSiteInfo(); }} openLogin={() => setAccountDialog("login")} />}
      {accountDialog && accountDialog !== "setup" && (
        <AccountDialog
          mode={accountDialog}
          siteInfo={siteInfo}
          close={() => setAccountDialog(null)}
          forgot={() => { setAccountDialog(null); setRecoverPassword(true); }}
          done={signedIn}
        />
      )}
      {recoverPassword && <EmailRecoveryDialog close={() => setRecoverPassword(false)} />}
      {emailAction && <EmailActionDialog action={emailAction.action} token={emailAction.token}
        close={() => { setEmailAction(null); if (emailAction.action === "reset") setUser(null);
          navigate(emailAction.action === "verify" && user ? "scope=profile" : "scope=home"); }} />}

      {/* Compact account summary */}
      {showAccountPanel && (
        <AccountPanel close={() => setShowAccountPanel(false)} settings={() => navigate("scope=profile")} logout={() => void logout()} />
      )}

      {/* Album Editor Dialog */}
      {editor && (
        <AlbumEditor
          defaultVisibility={uploadPreferences?.effective.defaultVisibility || siteInfo?.upload?.defaultVisibility}
          parentVisibility={page?.path.at(-1)?.visibility === "public" ? "public" : "private"}
          ancestorPrivate={page?.path.some(item => item.id !== (editor === "new" ? -1 : editor.id)
            && item.visibility === "private") ?? false}
          album={editor === "new" ? undefined : editor}
          parent={creationParent}
          close={() => setEditor(null)}
          saved={(newAlbum) => {
            const wasNew = editor === "new";
            setEditor(null);
            refresh();
            if (wasNew && newAlbum?.id) {
              navigate(`scope=mine&album=${newAlbum.id}`);
            }
          }}
        />
      )}

      {pendingAdminNavigation !== null && <Modal title={t("未保存的管理设置")}
        description={t("离开当前页面会舍弃未保存的修改。")}
        close={() => setPendingAdminNavigation(null)}>
        <div className="actions">
          <button type="button" onClick={() => setPendingAdminNavigation(null)}>{t("继续编辑")}</button>
          <button type="button" className="primary" onClick={() => {
            const target = pendingAdminNavigation;
            setPendingAdminNavigation(null);
            adminDirty.current = false;
            commitNavigation(target);
          }}>{t("舍弃修改并离开")}</button>
        </div>
      </Modal>}

    </div>
    </BrandingContext.Provider>
    </TransparencyProvider>
  );
}
