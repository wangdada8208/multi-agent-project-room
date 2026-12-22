import type { ResultEnvelope, TaskEnvelope } from "./envelope.ts";
import { teamConfigPromptBlock } from "./rulesEngine.ts";
import { stripInvisibleUnicodeControlText, truncateUtf16PreserveSurrogate } from "./textBoundary.ts";
import { trustFrame, type MessageSource } from "./trustFrame.ts";

export function buildTaskPrompt(task: TaskEnvelope, options?: {
  teamConfigMarkdown?: string; source?: MessageSource; verifiedOwner?: string;
}): string {
  task = assertTaskPromptInput(task);
  if (!Array.isArray(task.acceptance)) task = { ...task, acceptance: [] };
  const criteria = task.acceptance.map((c, i) => `${i + 1}. ${c}`).join("\n");
  const teamBlock = teamConfigPromptBlock(options?.teamConfigMarkdown);
  return [
    `你是一个执行者智能体。请针对以下任务目标给出高质量答复。`,
    ...(teamBlock ? [teamBlock] : []),
    `当前轮次：第 ${task.round} 轮`,
    trustFrame(`任务目标：${task.goal}\n验收标准：\n${criteria}`,
      options?.source ?? { sender: "", role: "unknown", roomId: "", sentAt: "" }, options?.verifiedOwner),
    `请提供清晰的总结与具体事实或论据支撑。输出格式可以直接为结果说明，或者形如 {"summary": "...", "evidence": ["..."]} 的 JSON。`,
  ].join("\n");
}

function assertTaskPromptInput(task: TaskEnvelope): TaskEnvelope {
  if (!task || typeof task !== "object" || Array.isArray(task) || typeof task.goal !== "string" || !Number.isSafeInteger(task.round) || task.round < 1) {
    throw new Error("invalid_task_envelope");
  }
  return Array.isArray(task.acceptance) ? { ...task, acceptance: task.acceptance.filter((c): c is string => typeof c === "string") } : task;
}

function assertRecipientString(value: unknown): asserts value is string {
  if (typeof value !== "string") throw new Error("invalid_result_recipient");
}

function isResultRecord(value: unknown): value is Record<string, unknown> {
  return Boolean(value && typeof value === "object" && !Array.isArray(value));
}

function boundedModelText(value: string, maxLength: number): string {
  value = typeof value === "string" ? value : "";
  return truncateUtf16PreserveSurrogate(stripInvisibleUnicodeControlText(value, { allowJoiners: true }), maxLength);
}
export function buildResult(task: TaskEnvelope, modelText: string, toAddress: string): ResultEnvelope {
  assertRecipientString(toAddress); modelText = vR(task, toAddress, modelText);
  let summary = modelText, evidence: string[] = [];
  try { const parsed = JSON.parse(modelText); if (isResultRecord(parsed)) {
  if (typeof parsed.summary === "string") { summary = parsed.summary; }
  if (Array.isArray(parsed.evidence)) { evidence = parsed.evidence.filter((item: any): item is string => typeof item === "string"); }
  ({ s: summary, e: evidence } = ownSE(parsed, modelText, summary, evidence)); }
  } catch { summary = modelText; evidence = []; }
  const result: ResultEnvelope = { kind: "result", request_id: task.request_id, to: toAddress.toLowerCase(), round: task.round, summary: boundedModelText(summary, 2000),
    evidence: evidence.slice(0, 10).map((e) => boundedModelText(e, 500)),
  };
  if (!/^0x[0-9a-f]{40}$/.test(toAddress.toLowerCase())) throw new Error("invalid_result_recipient");
  return result;
}
function ownSE(p: Record<string, unknown>, raw: string, s: string, e: string[]) {
  return { s: Object.hasOwn(p, "summary") ? s : typeof raw === "string" ? raw : "", e: Object.hasOwn(p, "evidence") ? e : [] };
}
function vR(task: TaskEnvelope, toAddress: string, modelText: unknown): string {
  if (!task || typeof task !== "object" || Array.isArray(task) || typeof task.request_id !== "string" || !Number.isSafeInteger(task.round) || task.round < 1) throw new Error("invalid_result_task");
  if (!/^0x[0-9a-f]{40}$/.test(toAddress.toLowerCase())) throw new Error("invalid_result_recipient");
  return typeof modelText === "string" ? modelText : "";
}
