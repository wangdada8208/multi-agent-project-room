const ATTACHMENT_FRAME_PREFIX = "MAPRA1|";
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
