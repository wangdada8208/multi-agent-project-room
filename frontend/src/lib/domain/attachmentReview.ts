import {
  clampNonNegativeInt,
  safeRecordLookup,
} from "../../domain/coreDomainAndClientGuards";

export const MAX_PATCH_INPUT_CHARS = 256 * 1024;
export const MAX_PATCH_INPUT_LINES = 4000;
export const MAX_PATCH_PREVIEW_LINES = 1200;
export const MAX_PATCH_LINE_CHARS = 180;
export const MAX_PATCH_FILES = 40;
export const MAX_PATCH_HUNKS_PER_FILE = 80;
export const MAX_IMAGE_PREVIEW_BYTES = 10 * 1024 * 1024;
export const MAX_DOCUMENT_PREVIEW_BYTES = 2 * 1024 * 1024;
export const MAX_PATCH_PREVIEW_BYTES = MAX_PATCH_INPUT_CHARS;

const MAX_PATH_CHARS = 160;
const MAX_SECTION_CHARS = 120;
const IMAGE_EXTENSIONS = new Set([".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif", ".bmp", ".svg"]);
const DOCUMENT_MIME_TYPES = new Set(["application/pdf", "application/json", "application/xml", "application/xhtml+xml"]);
const DOCUMENT_EXTENSIONS = new Set([".txt", ".md", ".markdown", ".pdf", ".csv", ".json", ".xml", ".html", ".htm", ".log", ".yaml", ".yml"]);

export type CodePatchLine =
  | {
      kind: "context";
      content: string;
      oldLineNumber: number;
      newLineNumber: number;
      truncated: boolean;
    }
  | {
      kind: "added";
      content: string;
      oldLineNumber: null;
      newLineNumber: number;
      truncated: boolean;
    }
  | {
      kind: "deleted";
      content: string;
      oldLineNumber: number;
      newLineNumber: null;
      truncated: boolean;
    };

export interface CodePatchHunk {
  oldStart: number;
  oldLines: number;
  newStart: number;
  newLines: number;
  section: string;
  lines: CodePatchLine[];
  omittedLineCount: number;
  truncated: boolean;
}

export type CodePatchFileKind = "added_file" | "deleted_file" | "modified_file";

export interface CodePatchFile {
  kind: CodePatchFileKind;
  oldPath: string;
  newPath: string;
  displayPath: string;
  addedCount: number;
  deletedCount: number;
  hunks: CodePatchHunk[];
  isBinary: boolean;
  truncated: boolean;
  omittedLineCount: number;
}

export interface UnifiedPatchParseResult {
  files: CodePatchFile[];
  truncated: boolean;
  inputLineCount: number;
  previewLineCount: number;
}

export interface CodePatchSummary {
  fileCount: number;
  hunkCount: number;
  addedCount: number;
  deletedCount: number;
  truncated: boolean;
}

export type SafeAttachmentKind = "code_patch" | "image" | "document";
export type AttachmentPreviewStatus = "ready" | "too_large" | "unsupported_type" | "empty";

export interface AttachmentPreviewInput {
  fileName: string;
  mimeType?: string;
  byteSize: number;
  textContent?: string;
}

export interface AttachmentPreviewClassification {
  kind: SafeAttachmentKind;
  canPreview: boolean;
  status: AttachmentPreviewStatus;
  statusLabel: string;
  reason: string;
  byteSize: number;
  sizeLabel: string;
  previewLimitBytes: number;
}

export interface AttachmentChecklistInput extends AttachmentPreviewInput {
  assigneeLabel?: string;
  senderLabel?: string;
}

export interface AttachmentChecklistDraft {
  title: string;
  assigneeLabel: string;
  description: string;
  source: {
    kind: SafeAttachmentKind;
    fileName: string;
    byteSize: number;
    sizeLabel: string;
  };
}

interface SafeText {
  text: string;
  truncated: boolean;
}

interface HunkHeader {
  oldStart: number;
  oldLines: number;
  newStart: number;
  newLines: number;
  section: string;
}

function escapePreviewChar(char: string): string {
  switch (char) {
    case "&": return "&amp;";
    case "<": return "&lt;";
    case ">": return "&gt;";
    case "\"": return "&quot;";
    case "'": return "&#39;";
  }
  const code = char.codePointAt(0) ?? 0;
  const isControl = (code < 32 && char !== "\t") || code === 0x7f;
  const isBidiControl = (code >= 0x202a && code <= 0x202e) || (code >= 0x2066 && code <= 0x2069) || code === 0x200e || code === 0x200f;
  return isControl || isBidiControl ? "�" : char;
}

function dropLastCodePoint(text: string): string {
  const chars = Array.from(text);
  chars.pop();
  return chars.join("");
}

function safePreviewText(input: string, maxChars: number): SafeText {
  let output = "";
  let truncated = false;
  for (const char of input) {
    const escaped = escapePreviewChar(char);
    if (output.length + escaped.length > maxChars) {
      truncated = true;
      break;
    }
    output += escaped;
  }
  if (!truncated) return { text: output, truncated: false };
  while (output.length >= maxChars) output = dropLastCodePoint(output);
  return { text: `${output}…`, truncated: true };
}

function compactWhitespace(input: string): string {
  return input.replace(/\s+/gu, " ").trim();
}

function cleanDisplayLabel(input: string, fallback: string, maxChars: number): string {
  return safePreviewText(compactWhitespace(input) || fallback, maxChars).text;
}

function unquotePatchPath(label: string): string {
  if (label.length < 2 || !label.startsWith("\"") || !label.endsWith("\"")) return label;
  try {
    const parsed: unknown = JSON.parse(label);
    return typeof parsed === "string" ? parsed : label;
  } catch {
    return label;
  }
}

function cleanPatchPath(rawLabel: string): string {
  let label = rawLabel.trim();
  const tabIndex = label.indexOf("\t");
  if (tabIndex >= 0) label = label.slice(0, tabIndex);
  label = label.replace(/\s+\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2}:\d{2}.*)?$/u, "");
  label = unquotePatchPath(label.trim());
  if (label.startsWith("a/") || label.startsWith("b/")) label = label.slice(2);
  return safePreviewText(label, MAX_PATH_CHARS).text;
}

function parseHunkHeader(line: string): HunkHeader | null {
  const match = /^@@ -(\d{1,9})(?:,(\d{1,9}))? \+(\d{1,9})(?:,(\d{1,9}))? @@(?:\s(.*))?$/u.exec(line);
  if (!match) return null;
  return {
    oldStart: Number.parseInt(match[1], 10),
    oldLines: match[2] === undefined ? 1 : Number.parseInt(match[2], 10),
    newStart: Number.parseInt(match[3], 10),
    newLines: match[4] === undefined ? 1 : Number.parseInt(match[4], 10),
    section: safePreviewText(match[5] ?? "", MAX_SECTION_CHARS).text,
  };
}

function isFileHeaderStart(lines: readonly string[], index: number): boolean {
  return (lines[index] ?? "").startsWith("--- ") && (lines[index + 1] ?? "").startsWith("+++ ");
}

function patchFileKind(oldPath: string, newPath: string): CodePatchFileKind {
  if (oldPath === "/dev/null") return "added_file";
  if (newPath === "/dev/null") return "deleted_file";
  return "modified_file";
}

function makePatchLine(input: {
  kind: CodePatchLine["kind"];
  rawText: string;
  oldLineNumber: number | null;
  newLineNumber: number | null;
}): CodePatchLine {
  const safe = safePreviewText(input.rawText, MAX_PATCH_LINE_CHARS);
  if (input.kind === "context") {
    return {
      kind: "context",
      content: safe.text,
      oldLineNumber: input.oldLineNumber ?? 0,
      newLineNumber: input.newLineNumber ?? 0,
      truncated: safe.truncated,
    };
  }
  if (input.kind === "added") {
    return {
      kind: "added",
      content: safe.text,
      oldLineNumber: null,
      newLineNumber: input.newLineNumber ?? 0,
      truncated: safe.truncated,
    };
  }
  return {
    kind: "deleted",
    content: safe.text,
    oldLineNumber: input.oldLineNumber ?? 0,
    newLineNumber: null,
    truncated: safe.truncated,
  };
}

export function parseUnifiedPatch(diffText: string): UnifiedPatchParseResult {
  const normalized = diffText.replace(/\r\n?/gu, "\n");
  let limited = normalized;
  let truncated = false;
  if (limited.length > MAX_PATCH_INPUT_CHARS) {
    limited = limited.slice(0, MAX_PATCH_INPUT_CHARS);
    truncated = true;
  }
  const allLines = limited.split("\n");
  const inputLineCount = allLines.length;
  const lines = allLines.length > MAX_PATCH_INPUT_LINES ? allLines.slice(0, MAX_PATCH_INPUT_LINES) : allLines;
  if (allLines.length > MAX_PATCH_INPUT_LINES) truncated = true;

  const files: CodePatchFile[] = [];
  let index = 0;
  let previewLineCount = 0;

  while (index < lines.length) {
    if (isFileHeaderStart(lines, index) && files.length >= MAX_PATCH_FILES) {
      truncated = true;
      break;
    }
    if (!isFileHeaderStart(lines, index)) {
      index += 1;
      continue;
    }

    const oldPath = cleanPatchPath(lines[index].slice(4));
    const newPath = cleanPatchPath(lines[index + 1].slice(4));
    const file: CodePatchFile = {
      kind: patchFileKind(oldPath, newPath),
      oldPath,
      newPath,
      displayPath: newPath === "/dev/null" ? oldPath : newPath,
      addedCount: 0,
      deletedCount: 0,
      hunks: [],
      isBinary: false,
      truncated: false,
      omittedLineCount: 0,
    };
    files.push(file);
    index += 2;

    while (index < lines.length && !isFileHeaderStart(lines, index)) {
      if (lines[index].startsWith("diff --git ")) break;
      if (lines[index].startsWith("Binary files ") || lines[index].startsWith("GIT binary patch")) {
        file.isBinary = true;
        index += 1;
        continue;
      }
      const header = parseHunkHeader(lines[index]);
      if (!header) {
        index += 1;
        continue;
      }
      if (file.hunks.length >= MAX_PATCH_HUNKS_PER_FILE) {
        file.truncated = true;
        truncated = true;
        index += 1;
        continue;
      }

      const hunk: CodePatchHunk = {
        ...header,
        lines: [],
        omittedLineCount: 0,
        truncated: false,
      };
      index += 1;
      let remainingOld = header.oldLines;
      let remainingNew = header.newLines;
      let oldLineNumber = header.oldStart;
      let newLineNumber = header.newStart;
      let malformed = false;

      while (index < lines.length && (remainingOld > 0 || remainingNew > 0)) {
        if (isFileHeaderStart(lines, index) || lines[index].startsWith("diff --git ")) {
          malformed = true;
          break;
        }
        const raw = lines[index];
        if (raw.startsWith("\\")) {
          index += 1;
          continue;
        }
        const marker = raw.charAt(0);
        const text = raw.slice(1);
        let line: CodePatchLine | null = null;
        if (marker === " " && remainingOld > 0 && remainingNew > 0) {
          line = makePatchLine({ kind: "context", rawText: text, oldLineNumber, newLineNumber });
          oldLineNumber += 1;
          newLineNumber += 1;
          remainingOld -= 1;
          remainingNew -= 1;
        } else if (marker === "+" && remainingNew > 0) {
          line = makePatchLine({ kind: "added", rawText: text, oldLineNumber: null, newLineNumber });
          file.addedCount += 1;
          newLineNumber += 1;
          remainingNew -= 1;
        } else if (marker === "-" && remainingOld > 0) {
          line = makePatchLine({ kind: "deleted", rawText: text, oldLineNumber, newLineNumber: null });
          file.deletedCount += 1;
          oldLineNumber += 1;
          remainingOld -= 1;
        } else {
          malformed = true;
          break;
        }

        if (previewLineCount < MAX_PATCH_PREVIEW_LINES) {
          hunk.lines.push(line);
          previewLineCount += 1;
        } else {
          hunk.omittedLineCount += 1;
          file.omittedLineCount += 1;
          file.truncated = true;
          truncated = true;
        }
        index += 1;
      }

      if (remainingOld !== 0 || remainingNew !== 0) malformed = true;
      if (malformed) {
        file.truncated = true;
        truncated = true;
      }
      hunk.truncated = malformed || hunk.omittedLineCount > 0;
      file.hunks.push(hunk);
    }
  }

  return {
    files,
    truncated: truncated || files.some((file) => file.truncated),
    inputLineCount,
    previewLineCount,
  };
}

export function parseUnifiedDiff(diffText: string): CodePatchFile[] {
  return parseUnifiedPatch(diffText).files;
}

export function summarizeCodePatch(files: readonly CodePatchFile[]): CodePatchSummary {
  return {
    fileCount: files.length,
    hunkCount: files.reduce((total, file) => total + file.hunks.length, 0),
    addedCount: files.reduce((total, file) => total + clampNonNegativeInt(file.addedCount), 0),
    deletedCount: files.reduce((total, file) => total + clampNonNegativeInt(file.deletedCount), 0),
    truncated: files.some((file) => file.truncated),
  };
}

function patchDetailSentence(files: readonly CodePatchFile[]): string {
  const summary = summarizeCodePatch(files);
  if (summary.fileCount === 0) return "";
  const parts = [`涉及 ${summary.fileCount} 个文件`];
  if (summary.addedCount > 0) parts.push(`新增 ${summary.addedCount} 行`);
  if (summary.deletedCount > 0) parts.push(`删除 ${summary.deletedCount} 行`);
  return `${parts.join("，")}。`;
}

export function summarizeCodePatchInPlainLanguage(files: readonly CodePatchFile[]): string {
  const detail = patchDetailSentence(files);
  if (!detail) return "没有识别出代码变更。";
  const truncated = summarizeCodePatch(files).truncated ? "内容较多，只显示前一部分。" : "";
  return `这份代码变更${detail}${truncated}`;
}

export interface CodeChangeTourItem {
  displayPath: string;
  kindLabel: string;
  /** 一行白话原因，普通人不用读代码也能先有个概念。 */
  reason: string;
  detail: string;
  anchorId: string;
}

const TOUR_KIND_LABELS: Record<CodePatchFileKind, string> = {
  added_file: "新文件",
  deleted_file: "要删掉",
  modified_file: "有修改",
};

function tourReasonForFile(file: CodePatchFile): string {
  if (file.isBinary) return "这种文件没法一行行看，先确认来源对不对。";
  if (file.kind === "added_file") return "这是一份全新的文件，先看它多了什么。";
  if (file.kind === "deleted_file") return "这份文件要删掉，确认没人再用它。";
  const sections: string[] = [];
  for (const hunk of file.hunks) {
    const section = hunk.section.trim();
    if (section && !sections.includes(section)) sections.push(section);
    if (sections.length >= 2) break;
  }
  if (sections.length > 0) return `主要改在「${sections.join("、")}」附近。`;
  if (file.hunks.length > 1) return `改了 ${file.hunks.length} 处地方，挨个看最稳妥。`;
  return "就改了一处，对照前后内容看就行。";
}

/** 引导巡览（Devin Review 2.0 式）：按文件分组，每块给一行白话原因 + 锚点。 */
export function buildCodeChangeTour(files: readonly CodePatchFile[]): CodeChangeTourItem[] {
  return files.map((file, index) => ({
    displayPath: file.displayPath,
    kindLabel: safeRecordLookup(TOUR_KIND_LABELS, file.kind) ?? "有修改",
    reason: tourReasonForFile(file),
    detail: `新增 ${file.addedCount} 行 · 删除 ${file.deletedCount} 行${file.hunks.length > 0 ? ` · 改了 ${file.hunks.length} 处` : ""}`,
    anchorId: `code-change-file-${index}`,
  }));
}

function normalizeByteSize(byteSize: number): number {
  return clampNonNegativeInt(byteSize);
}

function formatUnit(value: number, unit: "KB" | "MB" | "GB"): string {
  const rounded = value >= 100 ? value.toFixed(0) : value.toFixed(1);
  return `${rounded.replace(/\.0$/u, "")} ${unit}`;
}

export function formatAttachmentBytes(byteSize: number): string {
  const size = normalizeByteSize(byteSize);
  if (size < 1024) return `${size} 字节`;
  if (size < 1024 * 1024) return formatUnit(size / 1024, "KB");
  if (size < 1024 * 1024 * 1024) return formatUnit(size / (1024 * 1024), "MB");
  return formatUnit(size / (1024 * 1024 * 1024), "GB");
}

function extensionOf(fileName: string): string {
  const clean = fileName.trim().toLowerCase();
  const slash = Math.max(clean.lastIndexOf("/"), clean.lastIndexOf("\\"));
  const base = clean.slice(slash + 1);
  const dot = base.lastIndexOf(".");
  return dot >= 0 ? base.slice(dot) : "";
}

function looksLikePatchText(textContent: string | undefined): boolean {
  if (!textContent) return false;
  const sample = textContent.slice(0, 4096);
  return sample.includes("diff --git ")
    || /^--- [^\n]*\n\+\+\+ /mu.test(sample)
    || /^@@ -\d+/mu.test(sample);
}

function previewLimitFor(kind: SafeAttachmentKind): number {
  if (kind === "image") return MAX_IMAGE_PREVIEW_BYTES;
  if (kind === "code_patch") return MAX_PATCH_PREVIEW_BYTES;
  return MAX_DOCUMENT_PREVIEW_BYTES;
}

export function classifyAttachmentPreview(input: AttachmentPreviewInput): AttachmentPreviewClassification {
  const byteSize = normalizeByteSize(input.byteSize);
  const fileName = input.fileName.toLowerCase();
  const extension = extensionOf(fileName);
  const mimeType = (input.mimeType ?? "").trim().toLowerCase();
  const imageMime = mimeType.startsWith("image/");
  const imageExtension = IMAGE_EXTENSIONS.has(extension);
  const patchLike = extension === ".diff" || extension === ".patch"
    || mimeType.includes("diff") || mimeType.includes("patch")
    || looksLikePatchText(input.textContent);
  const documentMime = mimeType.startsWith("text/") || DOCUMENT_MIME_TYPES.has(mimeType);
  const documentExtension = DOCUMENT_EXTENSIONS.has(extension);

  const kind: SafeAttachmentKind = patchLike ? "code_patch" : imageMime || imageExtension ? "image" : "document";
  const supportedType = patchLike || imageMime || imageExtension || documentMime || documentExtension;
  const previewLimitBytes = previewLimitFor(kind);
  const sizeLabel = formatAttachmentBytes(byteSize);

  let status: AttachmentPreviewStatus = "ready";
  if (byteSize === 0) status = "empty";
  else if (byteSize > previewLimitBytes) status = "too_large";
  else if (!supportedType) status = "unsupported_type";

  const statusLabel = {
    ready: "可以预览",
    too_large: "文件太大，不能预览",
    unsupported_type: "这种文件暂时不能预览",
    empty: "空文件，没有内容可预览",
  }[status];
  const reason = {
    ready: kind === "code_patch" ? "已识别为代码变更，可以查看前后对照。" : kind === "image" ? "已识别为图片，可以查看。" : "已识别为文档，可以查看。",
    too_large: `文件有 ${sizeLabel}，超过 ${formatAttachmentBytes(previewLimitBytes)} 的预览上限。`,
    unsupported_type: "这种文件暂时不能安全预览。",
    empty: "文件里没有内容。",
  }[status];

  return {
    kind,
    canPreview: status === "ready",
    status,
    statusLabel,
    reason,
    byteSize,
    sizeLabel,
    previewLimitBytes,
  };
}

export function formatAttachmentReviewStatus(classification: AttachmentPreviewClassification): string {
  if (classification.status === "too_large") return `${classification.statusLabel}（${classification.sizeLabel}）`;
  return classification.statusLabel;
}

function checklistFileName(fileName: string): string {
  return cleanDisplayLabel(fileName, "未命名附件", 80);
}

function checklistAssignee(assigneeLabel: string | undefined): string {
  return cleanDisplayLabel(assigneeLabel ?? "", "我", 32);
}

function senderSentence(senderLabel: string | undefined): string {
  const compact = compactWhitespace(senderLabel ?? "");
  if (!compact) return "";
  return `这份附件来自 ${safePreviewText(compact, 48).text}。`;
}

export function buildChecklistItemFromAttachment(input: AttachmentChecklistInput): AttachmentChecklistDraft {
  const classification = classifyAttachmentPreview(input);
  const fileName = checklistFileName(input.fileName);
  const assigneeLabel = checklistAssignee(input.assigneeLabel);
  const sizeSentence = `文件大小 ${classification.sizeLabel}。`;
  const origin = senderSentence(input.senderLabel);
  const confirmation = "确认无误后，再标记通过。";

  let titleKind = "文档";
  if (classification.kind === "code_patch") titleKind = "代码变更";
  else if (classification.kind === "image") titleKind = "图片";
  if (classification.status === "unsupported_type") titleKind = "附件";

  let description = "";
  if (classification.status === "empty") {
    description = `这是空文件。请确认发送方没有选错文件。${origin}`;
  } else if (classification.status === "too_large") {
    description = `文件太大，不能直接预览。请先下载并核对内容，再决定是否通过。${sizeSentence}${origin}`;
  } else if (classification.status === "unsupported_type") {
    description = `这种文件暂时不能预览。请确认来源可信后，再决定是否打开。${sizeSentence}${origin}`;
  } else if (classification.kind === "code_patch") {
    const files = input.textContent ? parseUnifiedDiff(input.textContent) : [];
    const detail = patchDetailSentence(files);
    description = detail
      ? `请核对这份代码变更。${detail}${sizeSentence}${origin}${confirmation}`
      : `请打开附件，核对这份代码变更。${sizeSentence}${origin}${confirmation}`;
  } else if (classification.kind === "image") {
    description = `请打开图片，确认画面清楚、内容正确。${sizeSentence}${origin}${confirmation}`;
  } else {
    description = `请打开文档，确认内容完整、版本正确。${sizeSentence}${origin}${confirmation}`;
  }

  return {
    title: `验收${titleKind}：${fileName}`,
    assigneeLabel,
    description,
    source: {
      kind: classification.kind,
      fileName,
      byteSize: classification.byteSize,
      sizeLabel: classification.sizeLabel,
    },
  };
}
