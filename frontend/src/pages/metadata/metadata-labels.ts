import { t } from "../../locales/i18n";
import type { MetadataProviderName } from "../../services/metadata-api";

export const metadataProviderNames: Record<MetadataProviderName, string> = {
  filename: "本地文件名", danbooru: "Danbooru 精确匹配",
  saucenao: "SauceNAO 搜图", vision: "AI 视觉",
};

export function metadataDataLabel(value: string) {
  const labels: Record<string, string> = {
    filename: t("文件名（仅在本站处理）"), original_md5: t("原件 MD5 指纹"),
    md5: t("原件 MD5 指纹"), downscaled_image: t("缩小图片"), image: t("缩小图片"),
  };
  return labels[value] || value;
}

export function metadataWriteLabel(value: string) {
  const labels: Record<string, string> = {
    filenameFields: t("文件名中明确识别的空白资料"), exactMd5Source: t("精确匹配的空白来源资料"),
    visionTags: t("追加 AI 视觉标签"), title: t("空白标题"), creatorName: t("空白作者"),
    sourceProvider: t("空白来源服务"), sourceId: t("空白来源编号"), sourceUrl: t("空白来源地址"),
    tags: t("追加标签"),
  };
  return labels[value] || value;
}

export function effectiveMetadataWrites(writes: string[], providers: MetadataProviderName[]) {
  const required: Record<string, MetadataProviderName> = {
    filenameFields: "filename", exactMd5Source: "danbooru", visionTags: "vision",
  };
  return writes.filter(value => !required[value] || providers.includes(required[value]));
}
