const ATTACHMENT_FRAME_PREFIX = "MAPRA1|";
const CHUNKED_ATTACHMENT_FRAME_PREFIX = "MAPRA1C|";
const MAX_ATTACHMENT_FRAME_BYTES = 512 * 1024;

export interface RoomTextForProcessing {
  text: string;
  hasAttachment: boolean;
}

/**
 * XMTP 加密附件控制帧把密文与一次性密钥放在同一根字符串里。
 * 成员进程当前不解密附件；这里只允许人类附带文本继续进入正文处理链，
 * 控制帧其余字段不得进入房间收件箱、模型提示词、桥接输出或日志。
 */
export function roomTextForProcessing(content: string): RoomTextForProcessing {
  // MAPRA1C 是 10 MiB 分块附件的密文片。成员端不组装、不缓存、不投递：
  // 无论帧是否完整，都不能把大块密文当成房间正文写入收件箱或模型提示词。
  if (content.startsWith(CHUNKED_ATTACHMENT_FRAME_PREFIX)) return { text: "", hasAttachment: true };
  if (!content.startsWith(ATTACHMENT_FRAME_PREFIX)) return { text: content, hasAttachment: false };
  if (Buffer.byteLength(content, "utf8") > MAX_ATTACHMENT_FRAME_BYTES) return { text: "", hasAttachment: true };
  try {
    const parsed: unknown = JSON.parse(content.slice(ATTACHMENT_FRAME_PREFIX.length));
    if (!parsed || typeof parsed !== "object") return { text: "", hasAttachment: true };
    const frame = parsed as { v?: unknown; kind?: unknown; text?: unknown };
    if (frame.v !== 1 || frame.kind !== "encrypted-attachment") return { text: "", hasAttachment: true };
    return { text: typeof frame.text === "string" ? frame.text : "", hasAttachment: true };
  } catch {
    return { text: "", hasAttachment: true };
  }
}
