// 成果物卡与文件预览（Wave 144C §1.1）：类型徽标与一行白话出处。
// 只做纯分类与文案，不触网、不碰正文；预览是否允许同时看扩展名与体积。

import {
  normalizeSafeTimestampMs,
  safeStringField,
  stripControlAndZeroWidthChars,
} from "../../domain/coreDomainAndClientGuards";

export const ARTIFACT_PREVIEW_MAX_BYTES = 256 * 1024;
export const ARTIFACT_PREVIEW_MAX_CHARS = 20_000;

const TEXT_EXTENSIONS = new Set(["txt", "text", "log"]);
const MARKDOWN_EXTENSIONS = new Set(["md", "markdown"]);
const DATA_EXTENSIONS = new Set(["json"]);
const TABLE_EXTENSIONS = new Set(["csv", "tsv"]);
const IMAGE_EXTENSIONS = new Set(["png", "jpg", "jpeg", "gif", "webp", "svg", "bmp", "avif"]);
const CODE_EXTENSIONS = new Set([
  "ts", "tsx", "js", "jsx", "mjs", "cjs", "py", "rb", "go", "rs", "java", "c", "h", "cpp", "hpp",
  "cs", "php", "sh", "bash", "yml", "yaml", "toml", "ini", "css", "html", "htm", "xml", "sql",
]);

export function fileExtension(filename: string): string {
  const cleaned = stripControlAndZeroWidthChars(filename).trim().toLowerCase();
  const slash = Math.max(cleaned.lastIndexOf("/"), cleaned.lastIndexOf("\\"));
  const name = slash >= 0 ? cleaned.slice(slash + 1) : cleaned;
  const dot = name.lastIndexOf(".");
  if (dot <= 0 || dot === name.length - 1) return "";
  return name.slice(dot + 1);
}

/** 成果物类型徽标：普通人一眼能懂的说法，不出现工程术语。 */
export function artifactKindLabel(filename: string): string {
  const ext = fileExtension(filename);
  if (MARKDOWN_EXTENSIONS.has(ext)) return "成果物 · 文字稿";
  if (TEXT_EXTENSIONS.has(ext)) return "成果物 · 纯文字";
  if (TABLE_EXTENSIONS.has(ext)) return "成果物 · 表格";
  if (DATA_EXTENSIONS.has(ext)) return "成果物 · 数据清单";
  if (IMAGE_EXTENSIONS.has(ext)) return "成果物 · 图片";
  if (CODE_EXTENSIONS.has(ext)) return "成果物 · 代码";
  if (ext === "pdf") return "成果物 · 文档";
  if (ext === "zip" || ext === "tar" || ext === "gz") return "成果物 · 压缩包";
  return "成果物 · 文件";
}

export function isMarkdownArtifact(filename: string): boolean {
  return MARKDOWN_EXTENSIONS.has(fileExtension(filename));
}

/** 只有小体积纯文本类文件允许在房内预览；其余一律走下载，绝不把二进制当文字渲染。 */
export function isPreviewableTextFile(filename: string, sizeBytes: number): boolean {
  if (!Number.isFinite(sizeBytes) || sizeBytes < 0 || sizeBytes > ARTIFACT_PREVIEW_MAX_BYTES) return false;
  const ext = fileExtension(filename);
  return MARKDOWN_EXTENSIONS.has(ext) || TEXT_EXTENSIONS.has(ext)
    || TABLE_EXTENSIONS.has(ext) || DATA_EXTENSIONS.has(ext) || CODE_EXTENSIONS.has(ext);
}

/** 结论类成果物按正文形态分徽标。 */
export function conclusionKindLabel(content: string): string {
  if (/```/u.test(content)) return "成果物 · 带代码的总结";
  if (/^\s*\|.*\|\s*$/mu.test(content)) return "成果物 · 带表格的总结";
  return "成果物 · 文字总结";
}

function plainDateLabel(iso: string | null | undefined): string {
  const parsed = normalizeSafeTimestampMs(iso);
  if (parsed === null) return "";
  const date = new Date(parsed);
  return `${date.getFullYear()} 年 ${date.getMonth() + 1} 月 ${date.getDate()} 日`;
}

/** 一行白话出处：谁产出/放入、何时；缺信息时只说能确定的部分。 */
export function artifactSourceLabel(input: {
  actorName?: string | null;
  uploadedAt?: string | null;
  fromTask?: boolean;
}): string {
  const cleanedActor = safeStringField(input.actorName) ?? "";
  input = { ...input, actorName: cleanedActor };
  const who = (input.actorName ?? "").trim() || "一位成员";
  const when = plainDateLabel(input.uploadedAt);
  const origin = input.fromTask ? "这次任务的产出" : "放入本房";
  return [who, origin, when].filter(Boolean).join(" · ");
}
