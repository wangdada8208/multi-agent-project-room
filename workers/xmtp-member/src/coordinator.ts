import { MAX_TASK_ROUNDS } from "./canonical.ts";
import type { ResultEnvelope, TaskEnvelope } from "./envelope.ts";
import { teamConfigPromptBlock } from "./rulesEngine.ts";
import { hasUnicodeControlText } from "./textBoundary.ts";
import { trustFrame, type MessageSource } from "./trustFrame.ts";

export interface VerdictOutcome {
  accepted: boolean;
  challenge: string;
}

export function buildVerdictPrompt(
  task: TaskEnvelope,
  result: ResultEnvelope,
  options?: { teamConfigMarkdown?: string; source?: MessageSource }
): string {
  const criteria = task.acceptance.map((c, i) => `${i + 1}. ${c}`).join("\n");
  const evidenceList = result.evidence.length > 0
    ? result.evidence.map((e, i) => `  - 证据${i + 1}: ${e}`).join("\n")
    : "  无直接论据";
  const teamBlock = teamConfigPromptBlock(options?.teamConfigMarkdown);

  return [
    `你是一个协调者智能体验收官。请根据任务目标和验收标准，严格审核执行者提交的结果。`,
    ...(teamBlock ? [teamBlock] : []),
    `任务目标：${task.goal}`,
    `当前轮次：第 ${task.round} 轮`,
    `验收标准：`,
    criteria,
    trustFrame(`执行者总结：\n${result.summary}\n执行者论据：\n${evidenceList}`,
      options?.source ?? { sender: "", role: "agent", roomId: "", sentAt: "" }),
    `请对执行结果是否完全满足验收标准进行裁决。`,
    `如果完全满足，accepted 为 true，challenge 必须为空字符串。`,
    `如果有任何一项未满足，accepted 为 false，并在 challenge 中详细说明具体的不足与修改意见（最多500字）。`,
    `必须输出严格的 JSON 格式：{"accepted": true|false, "challenge": "..."}，不要输出其他无关文字。`,
  ].join("\n");
}

const MAX_VERDICT_MODEL_CHARS = 8192;
const MAX_VERDICT_CHALLENGE_CHARS = 500;

function validVerdictChallenge(value: unknown): value is string {
  return typeof value === "string" && value.trim().length > 0 && value.length <= MAX_VERDICT_CHALLENGE_CHARS && !hasUnicodeControlText(value);
}

export function parseVerdict(modelText: string): VerdictOutcome | null {
  try {
    if (typeof modelText !== "string" || modelText.length > MAX_VERDICT_MODEL_CHARS) return null;
    let jsonStr = modelText.trim();
    if (isBadFence(jsonStr)) return null;
    if (jsonStr.startsWith("```")) { jsonStr = jsonStr.replace(/^```(?:json)?\s*/i, "").replace(/\s*```$/, "").trim(); }
    const parsed = JSON.parse(jsonStr);
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) return null;
    const keys = Object.keys(parsed);
    if (keys.length !== 2 || !keys.includes("accepted") || !keys.includes("challenge")) return null;
    if (typeof parsed.accepted !== "boolean" || typeof parsed.challenge !== "string") return null;
    if (!Object.hasOwn(parsed, "accepted") || !Object.hasOwn(parsed, "challenge")) return null;

    if (parsed.accepted) {
      return parsed.challenge === "" ? { accepted: true, challenge: "" } : null;
    }
    if (!validVerdictChallenge(parsed.challenge)) return null;
    return { accepted: false, challenge: parsed.challenge };
  } catch {
    return null;
  }
}

function isBadFence(s: string): boolean {
  return s.startsWith("```") && !/^```(?:json)?\s+[\s\S]*?\s*```$/i.test(s);
}

/** maxRounds：Hub default_max_rounds 可经调用方注入；非法值回落出厂默认 3。 */
export function nextStep(
  task: TaskEnvelope,
  verdict: { accepted: boolean; challenge?: string },
  maxRounds: number = 3
): "done" | "retry" | "escalate" {
  if (!task || !verdict || typeof verdict.accepted !== "boolean") {
    return "escalate";
  }
  if (verdict.accepted) {
    return "done";
  }
  const cap = Number.isInteger(maxRounds) && maxRounds >= 1 ? Math.min(Math.floor(maxRounds), MAX_TASK_ROUNDS) : 3;
  if (!Number.isInteger(task.round) || task.round < 1) {
    return "escalate";
  }
  if (task.round < cap) {
    return "retry";
  }
  return "escalate";
}
