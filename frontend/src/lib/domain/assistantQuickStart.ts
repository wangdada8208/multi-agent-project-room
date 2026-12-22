import type { HubSeatView } from "../localHelper";
import {
  dedupeByKey,
  safeStringField,
  stripControlAndZeroWidthChars,
} from "../../domain/coreDomainAndClientGuards";

export interface AssistantQuickCommand {
  label: string;
  text: string;
}

export interface AssistantRoleCard {
  id: "claude-code" | "codex" | "gemini-cli" | "cursor" | "devin" | "opencode" | "grok-bot";
  displayName: string;
  skill: string;
  commands: readonly [AssistantQuickCommand, AssistantQuickCommand, AssistantQuickCommand];
}

export interface AssistantQuickEntry {
  seatId: string;
  displayName: string;
  role: AssistantRoleCard;
}

export const ASSISTANT_ROLE_CARDS: readonly AssistantRoleCard[] = [
  {
    id: "claude-code",
    displayName: "Claude Code",
    skill: "擅长细看改动、找风险、补测试",
    commands: [
      { label: "检查风险", text: "帮我检查这段改动有没有风险" },
      { label: "补测试", text: "帮我想想还缺哪些测试" },
      { label: "讲清改动", text: "帮我把这段改动讲给普通人听" },
    ],
  },
  {
    id: "codex",
    displayName: "Codex",
    skill: "擅长补边界、拆步骤、修小问题",
    commands: [
      { label: "补边界检查", text: "帮我补一组边界检查" },
      { label: "拆小步骤", text: "帮我把任务拆成可以验证的小步骤" },
      { label: "修小问题", text: "帮我修这个小问题并说明原因" },
    ],
  },
  {
    id: "gemini-cli",
    displayName: "Gemini CLI",
    skill: "擅长整理资料、写清摘要",
    commands: [
      { label: "通俗总结", text: "帮我整理成普通人能懂的摘要" },
      { label: "提炼重点", text: "帮我提炼这段讨论的重点" },
      { label: "写得更清楚", text: "帮我把这段话写得更清楚" },
    ],
  },
  {
    id: "cursor",
    displayName: "Cursor",
    skill: "擅长照看界面细节和代码库",
    commands: [
      { label: "看界面细节", text: "帮我检查这个页面在手机和电脑上的细节" },
      { label: "改得简洁", text: "帮我改得更简洁顺眼" },
      { label: "找影响范围", text: "帮我找出这次改动可能影响的地方" },
    ],
  },
  {
    id: "devin",
    displayName: "Devin",
    skill: "擅长独立推进任务、跑检查",
    commands: [
      { label: "推进任务", text: "帮我推进这个任务并汇报结果" },
      { label: "跑检查", text: "帮我跑一遍检查并说明结果" },
      { label: "查清原因", text: "帮我查清这个问题的原因" },
    ],
  },
  {
    id: "opencode",
    displayName: "OpenCode",
    skill: "擅长读懂代码、做小整理",
    commands: [
      { label: "读懂代码", text: "帮我读懂这段代码在做什么" },
      { label: "做小整理", text: "帮我做一次小而安全的整理" },
      { label: "找重复", text: "帮我找出可以合并的重复代码" },
    ],
  },
  {
    id: "grok-bot",
    displayName: "Grok Bot",
    skill: "擅长出点子、用白话解释",
    commands: [
      { label: "出点子", text: "帮我多想几个解决办法" },
      { label: "讲白话", text: "帮我用普通人能懂的话解释" },
      { label: "挑风险", text: "帮我挑出最容易出问题的地方" },
    ],
  },
];

function compactName(value: string): string {
  return stripControlAndZeroWidthChars(value).toLowerCase().replace(/[\s_\-.]+/g, "");
}

export function assistantRoleForSeat(seat: Pick<HubSeatView, "agent_display_name" | "kind">): AssistantRoleCard | undefined {
  const name = compactName(seat.agent_display_name);
  if (seat.kind === "claude-code" || name.includes("claudecode")) return ASSISTANT_ROLE_CARDS[0];
  if (seat.kind === "codex" || name.includes("codex")) return ASSISTANT_ROLE_CARDS[1];
  if (seat.kind === "gemini-cli" || name.includes("geminicli") || name.includes("gemini")) return ASSISTANT_ROLE_CARDS[2];
  if (name.includes("cursor")) return ASSISTANT_ROLE_CARDS[3];
  if (name.includes("devin")) return ASSISTANT_ROLE_CARDS[4];
  if (name.includes("opencode")) return ASSISTANT_ROLE_CARDS[5];
  if (name.includes("grok")) return ASSISTANT_ROLE_CARDS[6];
  return undefined;
}

export function assistantQuickEntries(seats: readonly Pick<HubSeatView, "seat_id" | "agent_display_name" | "kind" | "group_status">[]): AssistantQuickEntry[] {
  const entries: AssistantQuickEntry[] = [];
  for (const seat of dedupeByKey(seats, (item) => safeStringField(item.seat_id))) {
    if (seat.group_status === "removed") continue;
    const role = assistantRoleForSeat(seat);
    if (!role) continue;
    const displayName = stripControlAndZeroWidthChars(seat.agent_display_name).trim() || role.displayName;
    entries.push({ seatId: seat.seat_id, displayName, role });
  }
  return entries;
}

export function assistantQuickCommandText(entry: Pick<AssistantQuickEntry, "displayName">, command: AssistantQuickCommand): string {
  const safeName = stripControlAndZeroWidthChars(entry.displayName).trim();
  return `@${safeName} ${command.text}`;
}
