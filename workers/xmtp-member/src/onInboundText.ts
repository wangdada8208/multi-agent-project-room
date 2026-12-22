import { hasInvisibleUnicodeControlText } from "./textBoundary.ts";
import { composeReply } from "./composeReply.ts";
import { ingest, type LocalLoopState } from "./localLoop.ts";
import { filterOutbound } from "./outboundFilter.ts";
import { buildOwnerNote, type OwnerNote, type OwnerNoteAction } from "./ownerNote.ts";
import { teamConfigPromptBlock } from "./rulesEngine.ts";
import { boundedUtf8, trustFrame, type MessageSource } from "./trustFrame.ts";
import type { SeatWorkStateEmit } from "./workState.ts";

export interface OnInboundTextInput {
  state: LocalLoopState;
  text: string;
  source?: MessageSource;
  verifiedOwner?: string;
  /** 发送者是不是房里的另一个席位 Agent（连环护栏依据；未知按人类处理）。 */
  senderIsAgent?: boolean;
  peerNames?: string[];
  guardLimit?: number;
  sendText: (body: string) => Promise<void>;
  saveState: (state: LocalLoopState) => Promise<void>;
  complete?: (prompt: string) => Promise<string>;
  /** 房间 team_config_markdown：注入提示词时包裹为非授权参考，绝不扩权。 */
  teamConfigMarkdown?: string;
  approvedDays?: string[];
  sensitiveKeywords?: string[];
  recordOwner?: (note: OwnerNote) => Promise<void>;
  /** 本地状态事件出口；只接收四态枚举与白名单工作流事件，不接收消息、路径或错误文本。 */
  onWorkState?: SeatWorkStateEmit;
}

export const MAX_INBOUND_TEXT_BYTES = 16 * 1024;

export async function onInboundText(rawInput: OnInboundTextInput): Promise<LocalLoopState> {
  if (!rawInput || typeof rawInput !== "object" || typeof rawInput.text !== "string") {
    return rawInput?.state;
  }
  const input = { ...rawInput, text: boundedUtf8(rawInput.text, MAX_INBOUND_TEXT_BYTES) };
  if (hasInvisibleUnicodeControlText(input.text, { allowJoiners: true })) return input.state;
  const result = ingest(input.state, input.text, {
    senderIsAgent: input.senderIsAgent,
    peerNames: input.peerNames,
    guardLimit: input.guardLimit,
  });
  await input.saveState(result.state);

  let action: OwnerNoteAction = "silent";
  let blockReason: string | null = null;

  if (result.reason === "loop_guard") {
    action = "guard";
    input.onWorkState?.("blocked", "loop_guard_paused");
    if (result.outbound !== null) {
      // 护栏通告原样发出，不送引擎改写。
      await input.sendText(result.outbound);
      action = "sent";
    }
  } else if (result.outbound !== null) {
    input.onWorkState?.("working", "instruction_received");
    const teamBlock = teamConfigPromptBlock(input.teamConfigMarkdown);
    const complete =
      input.complete && teamBlock
        ? (prompt: string) => input.complete!(`${teamBlock}\n\n${prompt}`)
        : input.complete;
    const rawReply = await composeReply({
      shouldReply: true,
      selfName: input.state.selfName,
      inbound: trustFrame(input.text, input.source ?? {
        sender: "", role: "unknown", roomId: "", sentAt: "",
      }, input.verifiedOwner),
      complete,
    });

    if (rawReply !== null) {
      const filtered = filterOutbound({
        content: rawReply,
        approvedDays: input.approvedDays,
        sensitiveKeywords: input.sensitiveKeywords,
      });

      if (!filtered.blocked && filtered.text !== null) {
        await input.sendText(filtered.text);
        action = "sent";
        input.onWorkState?.("needs_review", "assistant_finished");
      } else {
        action = "blocked";
        blockReason = "unapproved_day";
        input.onWorkState?.("blocked", "reply_blocked");
      }
    } else {
      input.onWorkState?.("idle", "idle");
    }
  }

  if (input.recordOwner) {
    const note = buildOwnerNote({
      selfName: result.state.selfName,
      turnsSeen: result.state.turnsSeen,
      action,
      blockReason,
    });
    await input.recordOwner(note);
  }

  return result.state;
}
