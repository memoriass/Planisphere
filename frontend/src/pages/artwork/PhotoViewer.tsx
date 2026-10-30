import { t } from "../../locales/i18n";
import { useRef, useState, type CSSProperties } from "react";
import * as Dialog from "@radix-ui/react-dialog";
import { X, Download, Maximize2 } from "lucide-react";
import { photoTitle, type Photo } from "../../services/api";

/** Second step: original file only. Artwork metadata stays on the work page. */
export function PhotoViewer({ photo, background, close }: { photo: Photo; background?: CSSProperties; close: () => void }) {
  const returnFocus = useRef(document.activeElement as HTMLElement | null);
  const [actualSize, setActualSize] = useState(true);
  const [ready, setReady] = useState(false);
  const [error, setError] = useState(false);
  const [retry, setRetry] = useState(0);
  return <Dialog.Root open onOpenChange={open => !open && close()}>
    <Dialog.Portal>
      <Dialog.Overlay className="viewer-overlay" />
      <Dialog.Content className="viewer-dialog" aria-describedby={undefined}
        onCloseAutoFocus={event => { event.preventDefault(); if (returnFocus.current?.isConnected) returnFocus.current.focus({preventScroll: true}); }}>
        <Dialog.Title className="sr-only">{t("原图：")}{photoTitle(photo)}</Dialog.Title>
        <header className="viewer-topbar">
          <div className="viewer-topbar-left">
            <Dialog.Close className="viewer-icon-btn" aria-label={t("返回作品详情")} title={t("返回作品详情 (Esc)")}><X size={20} /></Dialog.Close>
            <h2 className="viewer-filename" title={photoTitle(photo)}>{photoTitle(photo)}</h2>
          </div>
          <div className="viewer-topbar-right">
            <button type="button" className="viewer-icon-btn" aria-label={actualSize ? t("适合画面") : t("原尺寸")}
              onClick={() => setActualSize(value => !value)}><Maximize2 size={18} /><span className="viewer-btn-label">{actualSize ? t("适合画面") : t("原尺寸")}</span></button>
            <a className="viewer-icon-btn" href={photo.original} download aria-label={t("下载原图")}><Download size={18} /><span className="viewer-btn-label">{t("下载")}</span></a>
          </div>
        </header>
        <div className="viewer-body"><div className="viewer-main">
          <div className={`viewer-stage ${actualSize ? "original-size" : ""}`}>
            <button className="viewer-image-button" aria-label={actualSize ? t("缩放至适合画面") : t("缩放至原尺寸")}
              onClick={() => setActualSize(value => !value)} style={actualSize ? {width: photo.width, height: photo.height} : undefined}>
              <img key={retry} style={background} className="viewer-img" src={`${photo.original}?inline=1`} alt={photoTitle(photo)}
                onLoad={() => setReady(true)} onError={() => setError(true)} />
            </button>
          </div>
          {error ? <div className="viewer-image-status" role="alert">{t("原图加载失败")}<button className="viewer-icon-btn" onClick={() => {setError(false); setReady(false); setRetry(value => value + 1);}}>{t("重试")}</button></div> :
            !ready && <div className="viewer-image-status" role="status">{t("正在加载原图…")}</div>}
        </div></div>
      </Dialog.Content>
    </Dialog.Portal>
  </Dialog.Root>;
}
