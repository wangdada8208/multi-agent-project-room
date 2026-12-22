import { scrubEngineeringJargon } from "./decisionStream";
import {
  capInputLength,
  clampSafeInt,
  MAX_ACTION_CARD_INPUT_CHARS,
  stripControlAndZeroWidthChars,
} from "../../domain/coreDomainAndClientGuards";

export type ActionStepStatus = "pending" | "running" | "done" | "attention";

export interface ActionCardStep {
  id: string;
  label: string;
  status: ActionStepStatus;
  detail?: string;
}

export interface ActionCardData {
  title: string;
  summary: string;
  status: ActionStepStatus;
  steps: ActionCardStep[];
  rawDetail?: string;
}

export interface ActionCardMeta {
  statusLabel: string;
  countLabel: string;
  compactSummary: string;
}

export interface ExtractedActionCard {
  card: ActionCardData;
  remainderText: string;
}

export const ACTION_CARD_DEFAULT_DETAIL_LINES = 8;
const MAX_SUMMARY_CHARS = 72;

function clipSummaryText(value: string, maxChars = MAX_SUMMARY_CHARS): string {
  const clean = scrubEngineeringJargon(stripControlAndZeroWidthChars(value).replace(/\s+/gu, " ").trim());
  const chars = [...clean];
  return chars.length > maxChars ? `${chars.slice(0, maxChars).join("")}…` : clean;
}

function parseStepMarker(line: string): { status: ActionStepStatus; label: string } | null {
  const trimmed = line.trim();
  const checkbox = /^(?:[-*+]\s+)\[([ xX~!])\]\s+(.+)$/u.exec(trimmed);
  if (checkbox) {
    const marker = checkbox[1];
    const status: ActionStepStatus =
      marker === "x" || marker === "X"
        ? "done"
        : marker === "~"
          ? "running"
          : marker === "!"
            ? "attention"
            : "pending";
    const label = scrubEngineeringJargon(checkbox[2].trim());
    return label ? { status, label } : null;
  }

  const numbered = /^\d+[.)]\s+(✅|⏳|🔄|⚠️|!|○)\s*(.+)$/u.exec(trimmed);
  if (numbered) {
    const icon = numbered[1];
    const status: ActionStepStatus =
      icon === "✅"
        ? "done"
        : icon === "⏳" || icon === "🔄"
          ? "running"
          : icon === "⚠️" || icon === "!"
            ? "attention"
            : "pending";
    const label = scrubEngineeringJargon(numbered[2].trim());
    return label ? { status, label } : null;
  }
  return null;
}

export function deriveOverallActionStatus(steps: readonly ActionCardStep[]): ActionStepStatus {
  if (steps.length === 0) return "pending";
  if (steps.some((step) => step.status === "attention")) return "attention";
  if (steps.some((step) => step.status === "running")) return "running";
  if (steps.every((step) => step.status === "done")) return "done";
  return "pending";
}

function buildCardFromLines(titleInput: string, bodyLines: readonly string[]): ActionCardData | null {
  const steps: ActionCardStep[] = [];
  const detailLines: string[] = [];

  for (const line of bodyLines) {
    const parsed = parseStepMarker(line);
    if (parsed) {
      steps.push({
        id: `step-${steps.length + 1}`,
        label: parsed.label,
        status: parsed.status,
      });
      continue;
    }
    const trimmed = line.trim();
    if (!trimmed) continue;
    if (steps.length > 0 && (/^\s{2,}/u.test(line) || trimmed.startsWith(">"))) {
      const cleanDetail = scrubEngineeringJargon(trimmed.replace(/^>\s*/u, ""));
      const current = steps[steps.length - 1];
      current.detail = current.detail ? `${current.detail}\n${cleanDetail}` : cleanDetail;
    } else {
      detailLines.push(trimmed);
    }
  }

  if (steps.length < 2) return null;

  const status = deriveOverallActionStatus(steps);
  const title = clipSummaryText(titleInput || "执行步骤", 36) || "执行步骤";
  const focusStep =
    steps.find((step) => step.status === "attention")
    ?? steps.find((step) => step.status === "running")
    ?? steps.find((step) => step.status === "pending")
    ?? steps[steps.length - 1];
  const summary = clipSummaryText(focusStep?.label ?? "");
  const rawDetail = detailLines.length > 0 ? detailLines.join("\n") : undefined;

  return { title, summary, status, steps, ...(rawDetail ? { rawDetail } : {}) };
}

/**
 * Conservatively extract a single structured collapsible action card from an assistant message.
 * Only matches explicit fenced progress/steps/action blocks or a strict Chinese progress header
 * followed by at least two marked step lines. Leaves regular prose and code blocks untouched.
 */
export function extractAssistantActionCard(text: string): ExtractedActionCard | null {
  if (!text || text.trim().length === 0) return null;
  if (capInputLength(text, MAX_ACTION_CARD_INPUT_CHARS).length < text.length) return null;
  text = text.split("\n").map((l) => stripControlAndZeroWidthChars(l)).join("\n");

  // 1) Explicit fenced block: ```progress / ```steps / ```action
  const fenceMatch = /```(?:progress|steps|action)(?:[ \t]+([^\r\n]*))?\r?\n([\s\S]*?)\r?\n```/u.exec(text);
  if (fenceMatch) {
    const title = fenceMatch[1]?.trim() || "处理步骤";
    const lines = fenceMatch[2].split(/\r?\n/u);
    const card = buildCardFromLines(title, lines);
    if (card) {
      const before = text.slice(0, fenceMatch.index).trim();
      const after = text.slice(fenceMatch.index + fenceMatch[0].length).trim();
      const remainderText = [before, after].filter(Boolean).join("\n\n");
      return { card, remainderText };
    }
  }

  // 2) Strict Chinese progress header at start of message followed by 2+ step lines
  const lines = text.split(/\r?\n/u);
  const headerMatch = /^(执行步骤|进度汇报|处理步骤)(?:[：:]\s*(.*))?$/u.exec(lines[0]?.trim() ?? "");
  if (!headerMatch) return null;

  const title = headerMatch[2]?.trim() || headerMatch[1];
  const blockLines: string[] = [];
  let cursor = 1;
  while (cursor < lines.length) {
    const line = lines[cursor];
    const isStep = parseStepMarker(line) !== null;
    const isIndentedDetail = blockLines.length > 0 && (/^\s{2,}/u.test(line) || line.trim().startsWith(">"));
    if (isStep || isIndentedDetail) {
      blockLines.push(line);
      cursor += 1;
      continue;
    }
    if (!line.trim() && blockLines.length > 0) {
      cursor += 1;
      break;
    }
    if (!line.trim()) {
      cursor += 1;
      continue;
    }
    break;
  }

  const card = buildCardFromLines(title, blockLines);
  if (!card) return null;
  const remainderText = lines.slice(cursor).join("\n").trim();
  return { card, remainderText };
}

export function formatActionCardMeta(card: ActionCardData): ActionCardMeta {
  const total = card.steps.length;
  const doneCount = card.steps.filter((step) => step.status === "done").length;
  const attentionCount = card.steps.filter((step) => step.status === "attention").length;
  const runningIndex = card.steps.findIndex((step) => step.status === "running");

  const statusLabel =
    card.status === "done"
      ? "已完成"
      : card.status === "running"
        ? "进行中"
        : card.status === "attention"
          ? "需你留意"
          : "待开始";

  const countLabel =
    card.status === "done"
      ? `${doneCount}/${total} 步`
      : card.status === "attention"
        ? `${attentionCount} 项待确认`
        : card.status === "running" && runningIndex >= 0
          ? `第 ${runningIndex + 1}/${total} 步`
          : `共 ${total} 步`;

  const compactSummary = clipSummaryText(card.summary || card.steps[0]?.label || "");
  return { statusLabel, countLabel, compactSummary };
}

export function clipActionDetail(
  detail: string,
  maxLines = ACTION_CARD_DEFAULT_DETAIL_LINES,
): { visible: string; hiddenLineCount: number; clipped: boolean } {
  if (!Number.isFinite(maxLines) || maxLines < 1) {
    maxLines = clampSafeInt(maxLines, 1, 10_000, ACTION_CARD_DEFAULT_DETAIL_LINES);
  }
  const normalizedLimit = Math.max(1, Math.floor(maxLines));
  const lines = detail.split(/\r?\n/u);
  if (lines.length <= normalizedLimit) {
    return { visible: detail, hiddenLineCount: 0, clipped: false };
  }
  return {
    visible: lines.slice(0, normalizedLimit).join("\n"),
    hiddenLineCount: lines.length - normalizedLimit,
    clipped: true,
  };
}
