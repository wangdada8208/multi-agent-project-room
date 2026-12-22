import { randomUUID } from "node:crypto";

/** 对浏览器与本机页面开放的封闭错误码。新增错误必须先进这个枚举。 */
const STRUCTURED_ERROR_CODES = [
  "seat_record_missing",
  "agent_unavailable",
  "engine_config_invalid",
  "helper_not_paired",
  "member_spawn_failed",
  "member_exited",
  "member_restarts_exhausted",
  "member_restart_failed",
  "identity_store_corrupt",
  "cli_exited",
  "cli_output_missing",
  "cli_empty_reply",
] as const;

export type StructuredErrorCode = typeof STRUCTURED_ERROR_CODES[number];

export interface StructuredErrorInfo {
  errorCode: StructuredErrorCode;
  exitCode: number | null;
  occurredAt: string;
  requestId: string;
  /** 固定白话中文摘要；绝不拼接第三方 stdout/stderr、路径、令牌或提示词。 */
  message: string;
}

const SAFE_MESSAGES: Record<StructuredErrorCode, string> = {
  seat_record_missing: "这个席位的本地记录缺失。请重新加入房间。",
  agent_unavailable: "这台电脑上找不到该席位使用的 Agent。请重新安装或选择其他 Agent。",
  engine_config_invalid: "这个席位的 Agent 设置不完整。请检查本机助手设置。",
  helper_not_paired: "本机助手还没有完成配对。请先配对后再启动席位。",
  member_spawn_failed: "成员程序启动失败。请稍后重试。",
  member_exited: "成员程序意外退出。本机助手会尝试自动恢复。",
  member_restarts_exhausted: "成员程序连续多次退出，已停止自动重启。请重启这个席位；若仍失败，请移除后重新加入。",
  member_restart_failed: "成员程序自动恢复失败。请重启这个席位。",
  identity_store_corrupt: "本地加密状态损坏，重试无法修复。请移除这个席位后重新加入；移除只会清理本机副本，不会删除房间。",
  cli_exited: "本机 Agent 命令执行失败。请检查这个 Agent 是否已登录并可正常运行。",
  cli_output_missing: "本机 Agent 没有返回可识别的结果。请检查这个 Agent 的安装。",
  cli_empty_reply: "本机 Agent 没有返回内容。请稍后重试。",
};

export function structuredErrorInfo(
  errorCode: StructuredErrorCode,
  options: { exitCode?: number | null; occurredAt?: Date; requestId?: string } = {}
): StructuredErrorInfo {
  assertKnownErrorCode(errorCode);
  options = options && typeof options === "object" ? options : {};
  return {
    errorCode,
    exitCode: typeof options.exitCode === "number" && Number.isSafeInteger(options.exitCode) ? options.exitCode : null,
    occurredAt: safeOccurredIso(options.occurredAt),
    requestId: safeErrorRequestId(options.requestId),
    message: SAFE_MESSAGES[errorCode],
  };
}

const SAFE_REQUEST_ID_RE = /^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$/;
function safeErrorRequestId(value: unknown): string {
  return typeof value === "string" && SAFE_REQUEST_ID_RE.test(value) ? value : randomUUID();
}

function safeOccurredIso(value: Date | undefined): string {
  return (value instanceof Date && Number.isFinite(value.getTime()) ? value : new Date()).toISOString();
}

function assertKnownErrorCode(code: unknown): asserts code is StructuredErrorCode {
  if (typeof code !== "string" || !Object.hasOwn(SAFE_MESSAGES, code)) {
    throw new Error("unknown_structured_error_code");
  }
}

export class StructuredOperationError extends Error {
  readonly info: StructuredErrorInfo;

  constructor(info: StructuredErrorInfo) {
    super(info.message);
    this.name = "StructuredOperationError";
    this.info = info;
  }
}
