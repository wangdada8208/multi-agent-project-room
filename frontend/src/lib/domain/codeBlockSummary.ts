import {
  clampNonNegativeInt,
  dedupeByKey,
  isDangerousPrototypeKey,
  MAX_CODE_BLOCK_SUMMARY_LINES,
  safeRecordLookup,
  stripControlAndZeroWidthChars,
} from "../../domain/coreDomainAndClientGuards";

export interface CodeBlockSummary {
  isDiff: boolean;
  label: string;
  lineCountLabel: string;
  files: string[];
  fileCount: number;
  addedLines: number;
  removedLines: number;
  headerTitle: string;
  statsSummary: string;
  isLarge: boolean;
}

const LANGUAGE_LABELS: Readonly<Record<string, string>> = {
  bash: "终端命令",
  c: "C",
  cpp: "C++",
  css: "CSS 样式",
  diff: "改动摘要",
  go: "Go",
  html: "HTML 页面",
  java: "Java",
  javascript: "JavaScript",
  js: "JavaScript",
  json: "JSON 数据",
  jsx: "React JSX",
  markdown: "Markdown 文本",
  md: "Markdown 文本",
  patch: "改动摘要",
  py: "Python",
  python: "Python",
  rs: "Rust",
  rust: "Rust",
  sh: "终端命令",
  shell: "终端命令",
  sql: "SQL 查询",
  ts: "TypeScript",
  tsx: "React TSX",
  typescript: "TypeScript",
  text: "纯文本",
  plaintext: "纯文本",
  yaml: "YAML 配置",
  yml: "YAML 配置",
};

const LARGE_BLOCK_LINE_THRESHOLD = 14;

export function plainLanguageLabel(language: string): string {
  const trimmed = stripControlAndZeroWidthChars(language).trim();
  if (!trimmed) return "代码";
  const key = trimmed.toLowerCase();
  if (isDangerousPrototypeKey(key) || !safeRecordLookup(LANGUAGE_LABELS, key)) return trimmed;
  return LANGUAGE_LABELS[trimmed.toLowerCase()] ?? trimmed;
}

export function isDiffBlockContent(language: string, lines: readonly string[]): boolean {
  const normalized = stripControlAndZeroWidthChars(language).trim().toLowerCase();
  if (normalized === "diff" || normalized === "patch") return true;
  const hasHunk = lines.some((line) => line.startsWith("@@"));
  const hasFilePair = lines.some((line) => line.startsWith("--- ")) && lines.some((line) => line.startsWith("+++ "));
  const hasGitHeader = lines.some((line) => line.startsWith("diff --git "));
  const hasChangedLine = lines.some((line) => (
    (line.startsWith("+") && !line.startsWith("+++")) || (line.startsWith("-") && !line.startsWith("---"))
  ));
  return hasChangedLine && (hasHunk || hasFilePair || hasGitHeader);
}

function cleanDiffPath(raw: string): string {
  const trimmed = stripControlAndZeroWidthChars(raw).trim().replace(/^["']|["']$/gu, "");
  if (!trimmed || trimmed === "/dev/null" || trimmed === "a/dev/null" || trimmed === "b/dev/null") return "";
  return trimmed.replace(/^(?:a|b)\//u, "");
}

function baseFileName(filePath: string): string {
  const parts = filePath.split("/").filter(Boolean);
  return parts[parts.length - 1] ?? filePath;
}

function extractDiffFiles(lines: readonly string[]): string[] {
  const files: string[] = [];
  const seen = new Set<string>();
  const addFile = (raw: string) => {
    const cleaned = cleanDiffPath(raw);
    if (!cleaned || seen.has(cleaned)) return;
    seen.add(cleaned);
    files.push(cleaned);
  };

  for (const line of lines) {
    if (line.startsWith("diff --git ")) {
      const match = /^diff --git (\S+) (\S+)$/u.exec(line.trim());
      if (match) {
        const target = cleanDiffPath(match[2]);
        addFile(target || match[1]);
      }
      continue;
    }
    if (line.startsWith("+++ ")) {
      addFile(line.slice(4));
      continue;
    }
    if (line.startsWith("--- ") && !lines.some((item) => item.startsWith("+++ "))) {
      addFile(line.slice(4));
    }
  }
  return dedupeByKey(files, (f) => f || null);
}

export function summarizeCodeBlock(
  language: string,
  code: string,
  lineCount: number,
): CodeBlockSummary {
  const safeLineCount = clampNonNegativeInt(lineCount, MAX_CODE_BLOCK_SUMMARY_LINES);
  const rawLines = safeLineCount === 0
    ? []
    : code.length === 0
      ? Array.from({ length: safeLineCount }, () => "")
      : code.split("\n").slice(0, safeLineCount);

  const isDiff = isDiffBlockContent(language, rawLines);
  const label = plainLanguageLabel(language);
  const lineCountLabel = `${safeLineCount} 行`;
  const isLarge = safeLineCount > LARGE_BLOCK_LINE_THRESHOLD;

  if (!isDiff) {
    return {
      isDiff: false,
      label,
      lineCountLabel,
      files: [],
      fileCount: 0,
      addedLines: 0,
      removedLines: 0,
      headerTitle: label,
      statsSummary: lineCountLabel,
      isLarge,
    };
  }

  const files = extractDiffFiles(rawLines);
  let addedLines = 0;
  let removedLines = 0;
  for (const line of rawLines) {
    if (line.startsWith("+") && !line.startsWith("+++")) addedLines += 1;
    else if (line.startsWith("-") && !line.startsWith("---")) removedLines += 1;
  }

  const headerTitle =
    files.length === 1
      ? `改动摘要 · ${baseFileName(files[0])}`
      : files.length > 1
        ? `改动摘要 · ${files.length} 个文件`
        : "改动摘要";

  const parts: string[] = [];
  if (addedLines > 0) parts.push(`新增 ${addedLines} 行`);
  if (removedLines > 0) parts.push(`删除 ${removedLines} 行`);
  if (parts.length === 0) parts.push(lineCountLabel);

  return {
    isDiff: true,
    label: "改动摘要",
    lineCountLabel,
    files,
    fileCount: files.length,
    addedLines,
    removedLines,
    headerTitle,
    statsSummary: parts.join(" · "),
    isLarge,
  };
}
