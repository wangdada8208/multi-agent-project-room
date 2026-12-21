import {
  clampSafeInt,
  MAX_PALETTE_QUERY_CHARS,
  normalizeBoundedQuery,
  stripControlAndZeroWidthChars,
} from "../../domain/coreDomainAndClientGuards";

export type ComposerIntent = "chat" | "handoff";

export interface RecipientRef {
  key: string;
  label: string;
  kind: "human" | "assistant";
}

export type ComposerCommand =
  | { type: "send"; text: string; intent: ComposerIntent; recipients: RecipientRef[] }
  | { type: "checklist.add"; title: string; assignee?: string }
  | { type: "room.search"; query?: string }
  | { type: "room.invite" }
  | { type: "room.lock" }
  | { type: "intent.handoff" };

export interface ComposerSubmission {
  text: string;
  intent: ComposerIntent;
  recipients: RecipientRef[];
}

export interface ComposerCommandMatch {
  command: Exclude<ComposerCommand, { type: "send" }>;
  start: number;
  end: number;
}

export interface ComposerCommandAction {
  id: "checklist" | "search" | "invite" | "lock" | "handoff";
  label: string;
  hint: string;
  insertText: string;
  keywords: readonly string[];
}

export const COMPOSER_COMMAND_ACTIONS: readonly ComposerCommandAction[] = [
  {
    id: "checklist",
    label: "记为待办",
    hint: "把这件事放进验收清单",
    insertText: "/待办 ",
    keywords: ["待办", "清单", "记住", "todo"],
  },
  {
    id: "search",
    label: "搜索聊天",
    hint: "在这个房间里找一句话",
    insertText: "/搜索 ",
    keywords: ["搜索", "查找", "聊天", "search"],
  },
  {
    id: "invite",
    label: "邀请成员或助手",
    hint: "打开邀请面板",
    insertText: "/邀请",
    keywords: ["邀请", "成员", "助手", "invite"],
  },
  {
    id: "lock",
    label: "立即锁定",
    hint: "清空这台设备上的聊天内容",
    insertText: "/锁定",
    keywords: ["锁定", "上锁", "lock"],
  },
  {
    id: "handoff",
    label: "切换交办模式",
    hint: "把下一条消息说成要完成的样子",
    insertText: "/交办",
    keywords: ["交办", "交给", "handoff"],
  },
];

function lineParts(input: string): Array<{ start: number; contentEnd: number; text: string }> {
  const parts: Array<{ start: number; contentEnd: number; text: string }> = [];
  let start = 0;
  for (const rawLine of input.split("\n")) {
    const contentEnd = start + rawLine.length - (rawLine.endsWith("\r") ? 1 : 0);
    parts.push({ start, contentEnd, text: input.slice(start, contentEnd) });
    start += rawLine.length + 1;
  }
  return parts;
}

function commandRest(line: string, token: string): string | null {
  if (!line.startsWith(token)) return null;
  const rest = line.slice(token.length);
  if (rest && !/^\s/u.test(rest)) return null;
  return rest;
}

function todoParts(rest: string): { title: string; assignee?: string } {
  const trimmed = rest.trim();
  const mention = /^@([^\s@，。,.:：]+)(?:\s+|$)/u.exec(trimmed);
  if (!mention) return { title: trimmed };
  const title = trimmed.slice(mention[0].length).trim();
  return { title, assignee: mention[1] };
}

function parseLineCommand(line: string): ComposerCommandMatch["command"] | null {
  const todo = commandRest(line, "/待办");
  if (todo !== null) {
    const parts = todoParts(todo);
    return parts.assignee
      ? { type: "checklist.add", title: parts.title, assignee: parts.assignee }
      : { type: "checklist.add", title: parts.title };
  }
  const search = commandRest(line, "/搜索");
  if (search !== null) {
    const query = search.trim();
    return query ? { type: "room.search", query } : { type: "room.search" };
  }
  for (const [token, command] of [
    ["/邀请", { type: "room.invite" } ],
    ["/锁定", { type: "room.lock" } ],
    ["/交办", { type: "intent.handoff" } ],
  ] as const) {
    const rest = commandRest(line, token);
    if (rest !== null && !rest.trim()) return command;
  }
  return null;
}

/**
 * 找出第一条位于行首的已知动作。返回值带位置，调用方可以只移除这一行，
 * 因此同一份草稿里的其他文字不会被动作吞掉。
 */
export function extractComposerCommand(input: string): ComposerCommandMatch | null {
  for (const line of lineParts(input)) {
    if (!line.text.startsWith("/")) continue;
    const command = parseLineCommand(line.text);
    if (command) return { command, start: line.start, end: line.contentEnd };
  }
  return null;
}

export function isStandaloneComposerCommand(input: string, match: ComposerCommandMatch): boolean {
  return !input.slice(0, match.start).trim() && !input.slice(match.end).trim();
}

export function removeComposerCommandLine(input: string, match: ComposerCommandMatch): string {
  let start = match.start;
  let end = match.end;
  if (input[end] === "\r" && input[end + 1] === "\n") end += 2;
  else if (input[end] === "\n") end += 1;
  else if (start > 0 && input[start - 1] === "\n") {
    start -= 1;
    if (start > 0 && input[start - 1] === "\r") start -= 1;
  }
  return input.slice(0, start) + input.slice(end);
}


export interface ComposerActionQuery {
  query: string;
  start: number;
  end: number;
}

export function parseComposerActionQuery(text: string, cursor = text.length): ComposerActionQuery | null {
  cursor = clampSafeInt(cursor, 0, text.length, text.length);
  const match = /(?:^|\n)\/([^\s/]*)$/u.exec(text.slice(0, cursor));
  if (!match) return null;
  return { query: match[1], start: cursor - match[1].length - 1, end: cursor };
}

export function filterComposerCommandActions(query: string): ComposerCommandAction[] {
  const needle = normalizeBoundedQuery(query, MAX_PALETTE_QUERY_CHARS);
  if (!needle) return [...COMPOSER_COMMAND_ACTIONS];
  return COMPOSER_COMMAND_ACTIONS.filter((action) => (
    action.label.toLocaleLowerCase().includes(needle)
    || action.hint.toLocaleLowerCase().includes(needle)
    || action.keywords.some((keyword) => keyword.toLocaleLowerCase().includes(needle))
  ));
}

function handoffText(text: string): string {
  const body = text.trim();
  const sentence = /[。！？!?]$/u.test(body) ? body : `${body}。`;
  return `【交办】${sentence}\n完成后请告诉我：做成了什么、还需要我决定什么、下一步是什么。`;
}

export function serializeComposerSubmission(submission: ComposerSubmission): string {
  const seen = new Set<string>();
  const prefix = submission.recipients
    .filter((recipient) => {
      if (!recipient.label.trim() || seen.has(recipient.key)) return false;
      seen.add(recipient.key);
      return true;
    })
    .map((recipient) => `@${stripControlAndZeroWidthChars(recipient.label)} `)
    .join("");
  const body = submission.intent === "handoff" ? handoffText(submission.text) : submission.text;
  return `${prefix}${body}`;
}
