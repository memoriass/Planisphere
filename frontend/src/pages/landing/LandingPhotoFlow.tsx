import { t, tf } from "../../locales/i18n";
import { useEffect, useMemo, useRef, useState } from "react";
import { Image as ImageIcon, Pause, Play, Shuffle } from "lucide-react";
import { api, type HomepageSettings, type Photo, type PhotoPage } from "../../services/api";
import clsx from "clsx";

// Keep the manual choice while navigating this document; a new page starts fresh.
let motionChoice: "playing" | "paused" | null = null;

export function LandingPhotoFlow({ settings, onOpenAlbum, active }: {
  settings: HomepageSettings; onOpenAlbum: (id: number) => void; active: boolean;
}) {
  const [photos, setPhotos] = useState<Photo[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [batch, setBatch] = useState(0);
  const viewport = useRef<HTMLDivElement>(null);
  const [distances, setDistances] = useState([0, 0, 0]);
  const [choice, setChoice] = useState(motionChoice);
  const [reducedMotion, setReducedMotion] = useState(() => matchMedia("(prefers-reduced-motion: reduce)").matches);
  const paused = choice === "paused" || (choice === null && !settings.autoplay);
  const [visible, setVisible] = useState(false);
  const [foreground, setForeground] = useState(!document.hidden);
  useEffect(() => {
    const controller = new AbortController();
    setLoading(true); setError("");
    api<PhotoPage>(`/explore/sample?limit=${settings.photoCount}`, "GET", undefined, controller.signal)
      .then(result => { if (!controller.signal.aborted) setPhotos(result.items.filter(photo => photo.thumbnail)); })
      .catch(reason => { if (!controller.signal.aborted) setError(reason.message); })
      .finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [batch, settings.photoCount, settings.sourceAlbumId, settings.includeDescendants]);
  useEffect(() => {
    const groups = viewport.current?.querySelectorAll<HTMLElement>(".flow-column .flow-group:first-child");
    if (!groups?.length) return;
    const measure = () => setDistances(Array.from(groups, group => group.offsetHeight));
    const observer = new ResizeObserver(measure);
    groups.forEach(group => observer.observe(group));
    measure();
    return () => observer.disconnect();
  }, [photos]);
  useEffect(() => {
    const preference = matchMedia("(prefers-reduced-motion: reduce)");
    const changed = () => setReducedMotion(preference.matches);
    preference.addEventListener("change", changed);
    return () => preference.removeEventListener("change", changed);
  }, []);
  useEffect(() => {
    const observer = new IntersectionObserver(([entry]) => setVisible(entry.isIntersecting));
    if (viewport.current) observer.observe(viewport.current);
    const visibility = () => setForeground(!document.hidden);
    document.addEventListener("visibilitychange", visibility);
    return () => { observer.disconnect(); document.removeEventListener("visibilitychange", visibility); };
  }, []);
  const columns = useMemo(() => {
    const groups: Photo[][] = [[], [], []];
    const heights = [0, 0, 0];
    for (const photo of photos) {
      const column = heights.indexOf(Math.min(...heights));
      groups[column].push(photo);
      heights[column] += photo.height / photo.width;
    }
    return groups.map(group => {
      const source = group.length ? group : photos;
      return source.length ? Array.from({ length: Math.max(6, source.length) }, (_, i) => source[i % source.length]) : [];
    });
  }, [photos]);
  return <div className="landing-flow" ref={viewport}>
    {error ? <div className="landing-flow-message" role="alert"><p>{t("公开图片暂时无法加载")}</p><button onClick={() => setBatch(value => value + 1)}>{t("重试")}</button></div>
      : !photos.length ? <div className="landing-flow-message" role="status"><ImageIcon size={36} /><p>{loading ? t("正在加载公开图片…") : t("尚无公开图片")}</p></div>
      : <>
        <div key={photos.map(photo => photo.id).join("-")} className={clsx("flow-columns", paused || !active || !visible || !foreground ? "is-paused" : "is-running")}>
          {columns.map((columnPhotos, column) => {
            return <div className="flow-column" key={column}><div className="flow-track"
              style={{animationDuration: `${(distances[column] || 2000) / settings.speedPixelsPerSecond * (reducedMotion ? 2 : 1)}s`}}>
              {[0, 1].map(copy => <div className="flow-group" key={copy}>
                {columnPhotos.map((photo, index) => <a className="flow-photo" key={`${photo.id}-${index}`}
                  href={`/?scope=public&album=${photo.albumId}`} tabIndex={copy ? -1 : 0}
                  aria-label={tf("进入相册：{0}", photo.albumPath || photo.albumName || photo.name) + (photo.animated === true ? ` · ${t("动图")}` : "")}
                  title={photo.albumPath || photo.albumName || photo.name}
                  onClick={event => {
                    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
                    event.preventDefault(); onOpenAlbum(photo.albumId);
                  }} style={{aspectRatio: photo.width / photo.height}}>
                  <img src={photo.thumbnail!} alt="" decoding="async" width={photo.width} height={photo.height} />
                  {photo.animated === true && <span className="flow-animated-badge" aria-hidden="true">{t("动图")}</span>}
                </a>)}
              </div>)}
            </div></div>;
          })}
        </div>
        <div className="flow-controls">
          <button className="icon" aria-label={t("随机换一批图片")} title={t("随机换一批")} disabled={loading}
            onClick={() => setBatch(value => value + 1)}><Shuffle size={16} /></button>
          <button className="icon" aria-label={paused ? t("播放照片流动") : t("暂停照片流动")}
            title={paused ? t("播放照片流动") : t("暂停照片流动")} aria-pressed={!paused} onClick={() => {
              motionChoice = paused ? "playing" : "paused"; setChoice(motionChoice);
            }}>{paused ? <Play size={16} /> : <Pause size={16} />}</button>
        </div>
      </>}
  </div>;
}
