import { t, tf } from "../../locales/i18n";
import { useState } from "react";
import { Upload } from "lucide-react";
import { api } from "../../services/api";
import { Modal } from "../../components/Modal";
export function UploadDialog({
  albumId,
  name,
  publicAccess,
  close,
  done,
}: {
  albumId: number;
  name: string;
  publicAccess: boolean;
  close: () => void;
  done: () => void;
}) {
  const [files, setFiles] = useState<File[]>([]);
  const [busy, setBusy] = useState(false);
  const [progress, setProgress] = useState(0);
  const [errors, setErrors] = useState<string[]>([]);
  const [finished, setFinished] = useState(false);
  return (
    <Modal
      title={t("上传图片")}
      description={tf("存入「{0}」· {1}", name, publicAccess ? t("公开相册，访客可见") : t("私密相册，仅自己可见"))}
      close={() => {
        if (!busy) close();
      }}
    >
      <label className="dropzone">
        <Upload size={32} />
        <strong>{t("选择要上传的素材")}</strong>
        <span>{t("JPEG、PNG、WebP、GIF · 每张最多 100 MB")}</span>
        <input
          aria-label={t("选择图片")}
          type="file"
          multiple
          accept="image/jpeg,image/png,image/webp,image/gif"
          disabled={busy}
          onChange={(e) => {
            setFiles(Array.from(e.target.files ?? []));
            setFinished(false);
            setProgress(0);
            setErrors([]);
          }}
        />
      </label>
      <p className="hint">
        {busy
          ? tf("正在上传 {0} / {1}", progress + 1, files.length)
          : finished
            ? tf("已处理 {0} 个文件", progress)
            : tf("已选择 {0} 个文件", files.length)}{t("。原图保存后，缩略图会在背景处理。")}</p>
      {!!errors.length && (
        <div className="error" role="alert">
          {errors.map((e, i) => (
            <p key={i}>{e}</p>
          ))}
        </div>
      )}
      <div className="actions">
        <button disabled={busy} onClick={close}>
          {finished ? t("完成") : t("取消")}
        </button>
        <button
          className="primary"
          disabled={busy || !files.length || finished}
          onClick={async () => {
            setBusy(true);
            setErrors([]);
            for (let i = 0; i < files.length; i++) {
              setProgress(i);
              const form = new FormData();
              form.append("file", files[i]);
              try {
                await api(`/albums/${albumId}/media`, "POST", form);
              } catch (e) {
                setErrors((old) => [
                  ...old,
                  `${files[i].name}：${(e as Error).message}`,
                ]);
              }
            }
            setProgress(files.length);
            setBusy(false);
            setFinished(true);
            done();
          }}
        >
          {busy ? t("上传中…") : t("确认上传")}
        </button>
      </div>
    </Modal>
  );
}
