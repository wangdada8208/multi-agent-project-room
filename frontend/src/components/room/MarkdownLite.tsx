import { Fragment, useId, useState, type ReactNode } from "react";
import { Check, ChevronDown, ChevronUp, Copy } from "lucide-react";
import type { MentionCandidate } from "../../lib/domain/mentions";
import { describeEnvelope } from "../../lib/envelopeView";
import { useCopyFeedback } from "./useCopyFeedback";
import { splitTextMatches } from "../../lib/textHighlight";

type InlineNode =
  | { kind: "text"; text: string }
  | { kind: "code"; text: string }
  | { kind: "mention"; name: string }
  | { kind: "strong"; children: InlineNode[] }
  | { kind: "em"; children: InlineNode[] }
  | { kind: "link"; href: string; external: boolean; children: InlineNode[] };

type TableAlign = "left" | "center" | "right";

type BlockNode =
  | { kind: "paragraph"; text: string }
  | { kind: "code"; language: string; code: string; lineCount: number }
  | { kind: "list"; ordered: boolean; items: string[] }
  | { kind: "heading"; level: 1 | 2 | 3; text: string }
  | { kind: "quote"; children: BlockNode[] }
  | { kind: "table"; header: string[]; align: TableAlign[]; rows: string[][] };

type ParseResult = {
  nodes: InlineNode[];
  next: number;
  closed: boolean;
};

const MAX_INLINE_DEPTH = 8;
const MAX_QUOTE_DEPTH = 8;
const ASCII_WORD = /[A-Za-z0-9_]/u;
const WHITESPACE = /\s/u;
const CONTROL_CHARACTER = /[\u0000-\u001f\u007f]/u;
const URL_SCHEME = /^[A-Za-z][A-Za-z0-9+.-]*:/u;

type SafeLink = { href: string; external: boolean };

function safeLinkUrl(raw: string): SafeLink | null {
  const href = raw.trim();
  if (!href || WHITESPACE.test(href) || CONTROL_CHARACTER.test(href) || href.includes("\\")) return null;
  if (/^https?:\/\//iu.test(href)) {
    try {
      const url = new URL(href);
      return (url.protocol === "http:" || url.protocol === "https:") && url.hostname
        ? { href, external: true }
        : null;
    } catch {
      return null;
    }
  }
  if (URL_SCHEME.test(href) || href.startsWith("//")) return null;
  try {
    const url = new URL(href, "https://parlor.local");
    return url.protocol === "https:" ? { href, external: false } : null;
  } catch {
    return null;
  }
}

function canOpenDelimiter(text: string, index: number, delimiter: "*" | "**", boundaryBefore: string) {
  const before = index === 0 ? boundaryBefore : text[index - 1] ?? "";
  const after = text[index + delimiter.length] ?? "";
  if (!after || WHITESPACE.test(after)) return false;
  if (delimiter === "*" && before === "*") return false;
  return !(before && ASCII_WORD.test(before) && ASCII_WORD.test(after));
}

function canCloseDelimiter(text: string, index: number) {
  const before = text[index - 1] ?? "";
  return Boolean(before && !WHITESPACE.test(before) && before !== "*");
}

function readInlineCode(chunk: string) {
  if (!chunk.startsWith("`")) return null;
  const end = chunk.indexOf("`", 1);
  if (end <= 1) return null;
  const text = chunk.slice(1, end);
  if (text.includes("\n")) return null;
  return { text, length: end + 1 };
}

function readMention(chunk: string, mentionNames: readonly string[]) {
  if (!chunk.startsWith("@")) return null;
  const rest = chunk.slice(1);
  for (const name of mentionNames) {
    if (rest.startsWith(name)) return { name, length: name.length + 1 };
  }
  const generic = /^[\p{L}\p{N}_.-]+/u.exec(rest);
  if (!generic) return null;
  return { name: generic[0], length: generic[0].length + 1 };
}

function readAutolink(chunk: string) {
  const match = /^https?:\/\/[^\s<>"'`\[\]]+/iu.exec(chunk);
  if (!match) return null;
  const raw = match[0];
  const trailingMatch = /^(.*?)([.,;:!?，。；：！？、)\]}'"”’]+)$/u.exec(raw);
  const url = trailingMatch && trailingMatch[1].length > "https://".length ? trailingMatch[1] : raw;
  const trailing = url.length < raw.length ? raw.slice(url.length) : "";
  const link = safeLinkUrl(url);
  return link?.external ? { href: link.href, trailing, length: raw.length } : null;
}

function readMarkdownLink(chunk: string, mentionNames: readonly string[], depth: number) {
  if (!chunk.startsWith("[")) return null;
  const labelEnd = chunk.indexOf("]", 1);
  if (labelEnd <= 1 || chunk[labelEnd + 1] !== "(") return null;
  const hrefEnd = chunk.indexOf(")", labelEnd + 2);
  if (hrefEnd <= labelEnd + 2) return null;
  const link = safeLinkUrl(chunk.slice(labelEnd + 2, hrefEnd));
  if (!link) return null;
  const label = chunk.slice(1, labelEnd);
  const children = depth + 1 >= MAX_INLINE_DEPTH
    ? [{ kind: "text", text: label } satisfies InlineNode]
    : parseInline(label, mentionNames, undefined, depth + 1).nodes;
  return { href: link.href, external: link.external, children, length: hrefEnd + 1 };
}

function parseInline(
  text: string,
  mentionNames: readonly string[],
  endDelimiter?: "*" | "**",
  depth = 0,
  boundaryBefore = "",
): ParseResult {
  const nodes: InlineNode[] = [];
  let buffer = "";
  let index = 0;
  const flush = () => {
    if (!buffer) return;
    nodes.push({ kind: "text", text: buffer });
    buffer = "";
  };

  while (index < text.length) {
    if (endDelimiter && text.startsWith(endDelimiter, index) && canCloseDelimiter(text, index)) {
      flush();
      return { nodes, next: index + endDelimiter.length, closed: true };
    }

    const chunk = text.slice(index);
    const code = readInlineCode(chunk);
    if (code) {
      flush();
      nodes.push({ kind: "code", text: code.text });
      index += code.length;
      continue;
    }

    const markdownLink = readMarkdownLink(chunk, mentionNames, depth);
    if (markdownLink) {
      flush();
      nodes.push({ kind: "link", href: markdownLink.href, external: markdownLink.external, children: markdownLink.children });
      index += markdownLink.length;
      continue;
    }

    if (depth < MAX_INLINE_DEPTH && chunk.startsWith("**") && canOpenDelimiter(text, index, "**", boundaryBefore)) {
      const inner = parseInline(text.slice(index + 2), mentionNames, "**", depth + 1, "*");
      if (inner.closed) {
        flush();
        nodes.push({ kind: "strong", children: inner.nodes });
        index += 2 + inner.next;
        continue;
      }
    }

    if (
      depth < MAX_INLINE_DEPTH &&
      chunk.startsWith("*") &&
      !chunk.startsWith("**") &&
      canOpenDelimiter(text, index, "*", boundaryBefore)
    ) {
      const inner = parseInline(text.slice(index + 1), mentionNames, "*", depth + 1, "*");
      if (inner.closed) {
        flush();
        nodes.push({ kind: "em", children: inner.nodes });
        index += 1 + inner.next;
        continue;
      }
    }

    const mention = readMention(chunk, mentionNames);
    if (mention) {
      flush();
      nodes.push({ kind: "mention", name: mention.name });
      index += mention.length;
      continue;
    }

    const autolink = readAutolink(chunk);
    if (autolink) {
      flush();
      nodes.push({
        kind: "link",
        href: autolink.href,
        external: true,
        children: [{ kind: "text", text: autolink.href }],
      });
      if (autolink.trailing) nodes.push({ kind: "text", text: autolink.trailing });
      index += autolink.length;
      continue;
    }

    buffer += text[index];
    index += 1;
  }

  flush();
  return { nodes, next: index, closed: false };
}

function HighlightedInlineText({ text, query }: { text: string; query?: string }) {
  if (!query?.trim()) return <>{text}</>;
  return <>{splitTextMatches(text, query).map((part, index) => part.match
    ? <mark key={index} className="wb-search-mark">{part.text}</mark>
    : <Fragment key={index}>{part.text}</Fragment>)}</>;
}

function renderInline(nodes: readonly InlineNode[], mentions: ReadonlyMap<string, MentionCandidate["actor"]>, highlightQuery?: string): ReactNode[] {
  return nodes.map((node, index) => {
    switch (node.kind) {
      case "text":
        return <Fragment key={index}><HighlightedInlineText text={node.text} query={highlightQuery} /></Fragment>;
      case "code":
        return <code key={index} className="wb-inline-code">{node.text}</code>;
      case "mention":
        return <mark key={index} data-actor={mentions.get(node.name)}>@{node.name}</mark>;
      case "strong":
        return <strong key={index}>{renderInline(node.children, mentions, highlightQuery)}</strong>;
      case "em":
        return <em key={index}>{renderInline(node.children, mentions, highlightQuery)}</em>;
      case "link":
        return (
          <a key={index} href={node.href} target={node.external ? "_blank" : undefined} rel={node.external ? "noopener noreferrer" : undefined}>
            {renderInline(node.children, mentions, highlightQuery)}
          </a>
        );
      default: {
        const exhaustive: never = node;
        return exhaustive;
      }
    }
  });
}

const QUOTE_PREFIX = /^[ \t]{0,3}>[ \t]?/u;
const LIST_ITEM = /^(?:[-*]|\d+\.) /u;
const ORDERED_LIST_ITEM = /^\d+\. /u;
const UNORDERED_LIST_ITEM = /^[-*] /u;
const HEADING = /^(#{1,3}) /u;

function splitTableCells(line: string): string[] {
  const trimmed = line.trim();
  const cells: string[] = [];
  let cell = "";
  let inCode = false;
  let escaped = false;

  for (const char of trimmed) {
    if (escaped) {
      if (char !== "|" && char !== "\\") cell += "\\";
      cell += char;
      escaped = false;
      continue;
    }
    if (char === "\\") {
      escaped = true;
      continue;
    }
    if (char === "`") {
      inCode = !inCode;
      cell += char;
      continue;
    }
    if (char === "|" && !inCode) {
      cells.push(cell.trim());
      cell = "";
      continue;
    }
    cell += char;
  }
  if (escaped) cell += "\\";
  cells.push(cell.trim());
  if (cells[0] === "" && trimmed.startsWith("|")) cells.shift();
  if (cells[cells.length - 1] === "" && trimmed.endsWith("|")) cells.pop();
  return cells;
}

function tableAlignments(line: string): TableAlign[] | null {
  const cells = splitTableCells(line);
  if (cells.length === 0) return null;
  const align: TableAlign[] = [];
  for (const cell of cells) {
    if (!/^:?-+:?$/.test(cell)) return null;
    const centered = cell.startsWith(":") && cell.endsWith(":");
    align.push(centered ? "center" : cell.endsWith(":") ? "right" : "left");
  }
  return align;
}

function tableStart(lines: readonly string[], index: number): { header: string[]; align: TableAlign[] } | null {
  const line = lines[index];
  if (!line?.includes("|") || index + 1 >= lines.length) return null;
  const header = splitTableCells(line);
  const align = tableAlignments(lines[index + 1]);
  return header.length > 0 && align?.length === header.length ? { header, align } : null;
}

function isBlockStart(lines: readonly string[], index: number, quoteDepth: number): boolean {
  const line = lines[index];
  return line.startsWith("```")
    || LIST_ITEM.test(line)
    || HEADING.test(line)
    || (quoteDepth < MAX_QUOTE_DEPTH && QUOTE_PREFIX.test(line))
    || tableStart(lines, index) !== null;
}

function parseBlocks(lines: readonly string[], quoteDepth = 0): BlockNode[] {
  const blocks: BlockNode[] = [];
  let index = 0;

  while (index < lines.length) {
    const line = lines[index];
    if (!line.trim()) {
      index += 1;
      continue;
    }

    if (line.startsWith("```")) {
      index += 1;
      const body: string[] = [];
      while (index < lines.length && !lines[index].startsWith("```")) {
        body.push(lines[index]);
        index += 1;
      }
      if (index < lines.length) index += 1;
      blocks.push({ kind: "code", language: line.slice(3).trim(), code: body.join("\n"), lineCount: body.length });
      continue;
    }

    if (quoteDepth < MAX_QUOTE_DEPTH && QUOTE_PREFIX.test(line)) {
      const quoted: string[] = [];
      while (index < lines.length) {
        const match = QUOTE_PREFIX.exec(lines[index]);
        if (!match) break;
        quoted.push(lines[index].slice(match[0].length));
        index += 1;
      }
      blocks.push({ kind: "quote", children: parseBlocks(quoted, quoteDepth + 1) });
      continue;
    }

    if (LIST_ITEM.test(line)) {
      const ordered = ORDERED_LIST_ITEM.test(line);
      const pattern = ordered ? ORDERED_LIST_ITEM : UNORDERED_LIST_ITEM;
      const items: string[] = [];
      while (index < lines.length && pattern.test(lines[index])) {
        items.push(lines[index].replace(pattern, ""));
        index += 1;
      }
      blocks.push({ kind: "list", ordered, items });
      continue;
    }

    const heading = HEADING.exec(line);
    if (heading) {
      const level = heading[1].length === 1 ? 1 : heading[1].length === 2 ? 2 : 3;
      blocks.push({ kind: "heading", level, text: line.replace(HEADING, "") });
      index += 1;
      continue;
    }

    const table = tableStart(lines, index);
    if (table) {
      index += 2;
      const rows: string[][] = [];
      while (
        index < lines.length
        && lines[index].trim()
        && lines[index].includes("|")
        && !lines[index].startsWith("```")
        && !LIST_ITEM.test(lines[index])
        && !HEADING.test(lines[index])
        && !QUOTE_PREFIX.test(lines[index])
      ) {
        const cells = splitTableCells(lines[index]);
        rows.push(table.header.map((_, cellIndex) => cells[cellIndex] ?? ""));
        index += 1;
      }
      blocks.push({ kind: "table", header: table.header, align: table.align, rows });
      continue;
    }

    const paragraph = [line];
    index += 1;
    while (index < lines.length && lines[index].trim() && !isBlockStart(lines, index, quoteDepth)) {
      paragraph.push(lines[index]);
      index += 1;
    }
    blocks.push({ kind: "paragraph", text: paragraph.join("\n") });
  }

  return blocks;
}

function tableAlignClass(align: TableAlign): string | undefined {
  return align === "left" ? undefined : `wb-table-align-${align}`;
}

function renderBlocks(
  blocks: readonly BlockNode[],
  format: (value: string) => ReactNode[],
  checklist: boolean,
): ReactNode[] {
  return blocks.map((block, index) => {
    switch (block.kind) {
      case "paragraph":
        return <p key={index}>{format(block.text)}</p>;
      case "code":
        return <CodeBlock key={index} language={block.language} code={block.code} lineCount={block.lineCount} />;
      case "list": {
        const List = block.ordered ? "ol" : "ul";
        return <List key={index} className={checklist ? "wb-checklist" : undefined}>{block.items.map((item, itemIndex) => <li key={itemIndex}>{checklist && <Check size={14} />}<span>{format(item)}</span></li>)}</List>;
      }
      case "heading": {
        const className = `wb-markdown__heading wb-markdown__heading--${block.level}`;
        const children = format(block.text);
        if (block.level === 1) return <h2 key={index} className={className}>{children}</h2>;
        if (block.level === 2) return <h3 key={index} className={className}>{children}</h3>;
        return <h4 key={index} className={className}>{children}</h4>;
      }
      case "quote":
        return <blockquote key={index}>{renderBlocks(block.children, format, checklist)}</blockquote>;
      case "table":
        return <div className="wb-table-scroll" key={index}>
          <table>
            <thead><tr>{block.header.map((cell, cellIndex) => {
              const align = tableAlignClass(block.align[cellIndex] ?? "left");
              return <th key={cellIndex} scope="col" className={align}>{format(cell)}</th>;
            })}</tr></thead>
            <tbody>{block.rows.map((row, rowIndex) => <tr key={rowIndex}>{row.map((cell, cellIndex) => {
              const align = tableAlignClass(block.align[cellIndex] ?? "left");
              return <td key={cellIndex} className={align}>{format(cell)}</td>;
            })}</tr>)}</tbody>
          </table>
        </div>;
      default: {
        const exhaustive: never = block;
        return exhaustive;
      }
    }
  });
}

const COLLAPSED_CODE_LINE_COUNT = 14;

const LANGUAGE_LABELS: Record<string, string> = {
  bash: "终端命令",
  c: "C",
  cpp: "C++",
  css: "CSS 样式",
  diff: "差异对比",
  go: "Go",
  html: "HTML 页面",
  java: "Java",
  javascript: "JavaScript",
  js: "JavaScript",
  json: "JSON 数据",
  jsx: "React JSX",
  markdown: "Markdown 文本",
  md: "Markdown 文本",
  patch: "差异补丁",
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

function languageLabel(language: string) {
  const trimmed = language.trim();
  if (!trimmed) return "代码";
  return LANGUAGE_LABELS[trimmed.toLowerCase()] ?? trimmed;
}

function splitCodeLines(code: string, lineCount: number) {
  if (lineCount === 0) return [];
  if (code.length === 0) return Array.from({ length: lineCount }, () => "");
  const lines = code.split("\n");
  return lines.length === lineCount ? lines : lines.slice(0, lineCount);
}

function isDiffLikeBlock(language: string, lines: readonly string[]) {
  const normalized = language.trim().toLowerCase();
  if (normalized === "diff" || normalized === "patch") return true;
  const hasHunk = lines.some((line) => line.startsWith("@@"));
  const hasFilePair = lines.some((line) => line.startsWith("--- ")) && lines.some((line) => line.startsWith("+++ "));
  const hasGitHeader = lines.some((line) => line.startsWith("diff --git "));
  const hasChangedLine = lines.some((line) => (
    (line.startsWith("+") && !line.startsWith("+++")) || (line.startsWith("-") && !line.startsWith("---"))
  ));
  return hasChangedLine && (hasHunk || hasFilePair || hasGitHeader);
}

function diffLineKind(line: string) {
  if (line.startsWith("@@")) return "hunk";
  if (
    line.startsWith("+++")
    || line.startsWith("---")
    || line.startsWith("diff --git ")
    || line.startsWith("index ")
    || line.startsWith("new file ")
    || line.startsWith("deleted file ")
    || line.startsWith("similarity ")
    || line.startsWith("rename ")
  ) return "meta";
  if (line.startsWith("+")) return "add";
  if (line.startsWith("-")) return "del";
  return "context";
}

function DiffCodeLines({ lines }: { lines: readonly string[] }) {
  return <>{lines.map((line, index) => {
    const kind = diffLineKind(line);
    return <span key={index} className={`wb-code-line wb-code-line--${kind}`} data-diff-kind={kind}>{line || "\u00a0"}</span>;
  })}</>;
}

function CodeCopyButton({ text }: { text: string }) {
  const { feedback, copy } = useCopyFeedback(text, 2000);
  const copied = feedback === "copied";

  return (
    <>
      <button type="button" className={`wb-code-copy${copied ? " wb-code-copy--copied" : ""}`}
        aria-label={copied ? "已复制代码" : feedback === "failed" ? "重试复制代码" : "复制代码"} onClick={() => void copy()}>
        {copied ? <Check size={13} strokeWidth={2.2} aria-hidden="true" /> : <Copy size={13} strokeWidth={1.9} aria-hidden="true" />}
        <span>{copied ? "已复制 ✓" : feedback === "failed" ? "重试复制" : "复制代码"}</span>
      </button>
      <span className="sr-only" role="status">{copied ? "代码已复制" : feedback === "failed" ? "没能复制，请重试" : ""}</span>
    </>
  );
}

function CodeBlock({ language, code, lineCount }: { language: string; code: string; lineCount: number }) {
  const [expanded, setExpanded] = useState(false);
  const lines = splitCodeLines(code, lineCount);
  const diff = isDiffLikeBlock(language, lines);
  const collapsible = lineCount > COLLAPSED_CODE_LINE_COUNT;
  const collapsed = collapsible && !expanded;
  const bodyId = useId();

  return (
    <div className={`wb-code${diff ? " wb-code--diff" : ""}`} data-line-count={lineCount} data-collapsible={collapsible ? "true" : "false"} data-collapsed={collapsed ? "true" : "false"} data-diff={diff ? "true" : "false"}>
      <header>
        <span className="wb-code__lang">{languageLabel(language)}</span>
        <span className="wb-code__actions">
          {collapsible && (
            <button type="button" className="wb-code-toggle" aria-expanded={!collapsed} aria-controls={bodyId}
              onClick={() => setExpanded((current) => !current)}>
              {collapsed ? <ChevronDown size={13} strokeWidth={2} aria-hidden="true" /> : <ChevronUp size={13} strokeWidth={2} aria-hidden="true" />}
              <span>{collapsed ? `展开全部 ${lineCount} 行` : "收起"}</span>
            </button>
          )}
          <CodeCopyButton text={code} />
        </span>
      </header>
      <div id={bodyId} className={`wb-code__body${collapsed ? " wb-code__body--collapsed" : ""}`}>
        <pre tabIndex={0}><code>{diff ? <DiffCodeLines lines={lines} /> : code}</code></pre>
      </div>
    </div>
  );
}

export function MarkdownLite({ text, candidates = [], checklist = false, highlightQuery }: {
  text: string;
  candidates?: readonly MentionCandidate[];
  checklist?: boolean;
  highlightQuery?: string;
}) {
  const envelope = describeEnvelope(text);
  if (envelope) return <p>{envelope}</p>;

  const mentions = new Map(candidates.map(({ name, actor }) => [name, actor]));
  const mentionNames = [...mentions.keys()].filter(Boolean).sort((left, right) => right.length - left.length);
  const format = (value: string) => renderInline(parseInline(value, mentionNames).nodes, mentions, highlightQuery);
  const blocks = parseBlocks(text.split(/\r?\n/u));
  return <div className="wb-markdown">{renderBlocks(blocks, format, checklist)}</div>;
}

export { CodeBlock, safeLinkUrl };
