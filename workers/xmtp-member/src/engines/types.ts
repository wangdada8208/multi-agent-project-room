/**
 * 回复引擎：成员进程里唯一调用「真正的 Agent」的地方。
 *
 * 成员进程原来只有一个 `complete(prompt) => Promise<string>` 缝隙（见 index.ts），
 * 由 MEMBER_MODEL_URL 驱动。本模块把这条缝隙换成按 Agent 种类分派的引擎。
 * onInboundText 与 handleEnvelope 都只依赖 `complete`，不感知引擎种类。
 */

export type AgentKind =
  | "claude-code"
  | "codex"
  | "gemini-cli"
  | "cli-agent"
  | "openai-compatible"
  | "webhook"
  | "http-model";

export const AGENT_KINDS: readonly AgentKind[] = [
  "claude-code",
  "codex",
  "gemini-cli",
  "cli-agent",
  "openai-compatible",
  "webhook",
  "http-model",
];

export interface ReplyRequest {
  prompt: string;
  /** 取消信号：主人取消或超时时触发，引擎必须终止底层子进程或网络请求。 */
  signal: AbortSignal;
}

export interface ReplyEngine {
  readonly kind: AgentKind;
  reply(req: ReplyRequest): Promise<string>;
}

interface CliEngineBase {
  /** 探测阶段得到的可执行文件绝对路径；不得用 shell 拼接命令。 */
  binaryPath: string;
  /** 空白沙箱目录，作为子进程工作目录，不得指向主人的项目或家目录。 */
  sandboxDir: string;
  timeoutMs: number;
  model?: string;
  /** 环境相关的额外只读挂载（冒号分隔解析自 MEMBER_AGENT_BWRAP_RO）。 */
  bwrapRoDirs?: string[];
  /** 环境相关的额外可写挂载（冒号分隔解析自 MEMBER_AGENT_BWRAP_RW）。 */
  bwrapRwDirs?: string[];
}

export type EngineConfig =
  | ({ kind: "claude-code" } & CliEngineBase)
  | ({ kind: "codex" } & CliEngineBase)
  | ({ kind: "gemini-cli" } & CliEngineBase)
  | ({
      kind: "cli-agent";
      /** cliAgentSpecs.ts 里的规格键（LocalAgent.key），如 "opencode"/"dsh"。 */
      agentKey: string;
    } & CliEngineBase)
  | {
      kind: "openai-compatible";
      /** 例如 xAI Grok：https://api.x.ai/v1 */
      baseUrl: string;
      apiKey: string;
      model: string;
      timeoutMs: number;
    }
  | {
      kind: "webhook";
      /** 同步问答：POST {prompt} → 200 {text}。异步唤醒型 Bot 不适用。 */
      url: string;
      secret: string;
      timeoutMs: number;
    }
  | {
      kind: "http-model";
      /** 旧通道：MEMBER_MODEL_URL + MEMBER_MODEL_API_KEY，保持现有行为。 */
      url: string;
      apiKey: string;
      timeoutMs: number;
    };

/** 引擎单次输出的上限，超出部分截断，防止子进程刷屏撑爆内存。 */
export const MAX_REPLY_BYTES = 64 * 1024;

export function truncateUtf8Bytes(text: string, maxBytes = MAX_REPLY_BYTES): string {
  // 界限归一化：非有限/负上限此前分别放行整串（Infinity）或静默清零（NaN），统一收敛到默认上限；
  // 显式 0 仍表示「不留任何字节」。
  maxBytes = Number.isFinite(maxBytes) && maxBytes > 0 ? Math.max(1, Math.floor(maxBytes)) : maxBytes === 0 ? 0 : MAX_REPLY_BYTES;
  const bytes = Buffer.from(text, "utf8");
  if (bytes.byteLength <= maxBytes) return text;
  if (maxBytes <= 0) return "";

  let end = maxBytes;
  let sequenceStart = end - 1;
  while (sequenceStart >= 0 && (bytes[sequenceStart] & 0xc0) === 0x80 && end - sequenceStart <= 3) {
    sequenceStart -= 1;
  }
  if (sequenceStart >= 0) {
    const lead = bytes[sequenceStart];
    const sequenceLength =
      lead < 0x80 ? 1 :
        (lead & 0xe0) === 0xc0 ? 2 :
          (lead & 0xf0) === 0xe0 ? 3 : 4;
    if (sequenceStart + sequenceLength > maxBytes) end = sequenceStart;
  }
  return bytes.subarray(0, end).toString("utf8");
}
