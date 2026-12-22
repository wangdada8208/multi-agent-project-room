import { isPrototypeKey, normalizePlainSystemNotice } from "../../domain/onboardingOverlaysAndHooksGuards";

const SYSTEM_MESSAGE_ZH: Readonly<Record<string, string>> = {
  "A participant joined the room.": "有新成员加入了房间。可以发消息欢迎他。",
  "A participant left the room.": "有成员离开了房间。",
  "Connection error": "连接出现异常，请稍后重试。",
};

/** 房间系统事件可能来自旧版服务端英文原文；只在显示边界替换精确句子，不改写其他外部输入。 */
export function localizeSystemMessageText(content: string): string {
  if (typeof content !== "string" || isPrototypeKey(content.trim())) return content;
  return SYSTEM_MESSAGE_ZH[content.trim()] ?? content;
}

export function localizeSystemMessageSafe(content: unknown): string {
  return normalizePlainSystemNotice(content, SYSTEM_MESSAGE_ZH);
}
