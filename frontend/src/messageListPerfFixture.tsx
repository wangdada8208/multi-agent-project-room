import { useEffect, useState } from "react";
import { flushSync } from "react-dom";
import { createRoot } from "react-dom/client";
import type { DisplayMessage } from "./lib/domain/displayMessages";
import { MessageList } from "./components/room/MessageList";
import { EncryptedAttachmentPreview } from "./components/room/EncryptedAttachmentPreview";
import { encryptXmtpAttachment, type XmtpAttachmentEnvelope, type XmtpAttachmentKey } from "./lib/xmtpAttachments";
import "glisse/styles.css";
import "./styles.css";
import "./styles/tokens.css";
import "./styles/base.css";
import "./styles/primitives.css";
import "./components/ui/glisse-compat.css";
import "./components/room/RoomShell.css";

function fixtureMessage(index: number): DisplayMessage {
  const code = index % 17 === 0
    ? `\n\n\`\`\`ts\nexport function workload${index}(input: number) {\n  const values = Array.from({ length: 20 }, (_, item) => input + item);\n  return values.reduce((total, item) => total + item, 0);\n}\n\`\`\``
    : "";
  return {
    id: `perf-${index}`,
    room_id: "perf-room",
    sender_id: index % 5 === 0 ? "human-1" : `agent-${index % 4}`,
    sender_type: index % 5 === 0 ? "human" : "agent",
    sender_name: index % 5 === 0 ? "队友" : `助手 ${index % 4}`,
    content: `第 ${index} 条性能夹具消息。这里有一段接近真实协作记录的中文说明，用来形成可变高度。${"边界、验收和上下文 ".repeat(index % 7)}${code}`,
    msg_type: "text",
    created_at: new Date(Date.UTC(2026, 11, 1, 9, 0, 0) + index * 31_000).toISOString(),
    actor: index % 5 === 0 ? "human" : "local",
    sourceSubtitle: "性能夹具",
  };
}

function fixtureMessages(count: number): DisplayMessage[] {
  return Array.from({ length: count }, (_, index) => fixtureMessage(index));
}

declare global {
  interface Window {
    renderMessageListFixture?: (count: number) => { ms: number; rendered: number; height: number };
    resetMessageListFixture?: () => void;
  }
}

document.documentElement.style.height = "100%";
document.body.style.height = "100%";
document.body.style.margin = "0";
const host = document.createElement("div");
host.className = "wb-room";
host.style.height = "100vh";
host.innerHTML = '<div class="wb-room-body" style="height:100%"><div class="wb-chat" id="message-fixture" style="height:100%"></div></div>';
document.body.append(host);
document.documentElement.dataset.theme = "light";
const mount = host.querySelector("#message-fixture");
if (!mount) throw new Error("missing fixture mount");
const root = createRoot(mount);
let currentMessages: DisplayMessage[] = [];

window.renderMessageListFixture = (count: number) => {
  currentMessages = fixtureMessages(count);
  const byId = new Map(currentMessages.map((message) => [message.id, message]));
  const started = performance.now();
  flushSync(() => {
    root.render(<MessageList roomId="room-1" messages={currentMessages} byId={byId} />);
  });
  const ms = performance.now() - started;
  const stream = document.querySelector<HTMLElement>(".wb-stream");
  return {
    ms,
    rendered: document.querySelectorAll(".wb-stream [data-message-id]").length,
    height: stream?.scrollHeight ?? 0,
  };
};

window.resetMessageListFixture = () => {
  flushSync(() => root.render(<div />));
  currentMessages = [];
};

function AttachmentPreviewFixture() {
  const [payload, setPayload] = useState<{ envelope: XmtpAttachmentEnvelope; key: XmtpAttachmentKey } | null>(null);
  useEffect(() => {
    const bytes = new Uint8Array(1024);
    for (let index = 0; index < bytes.length; index += 1) bytes[index] = [0, 159, 146, 150, 255, 17, 91, 203][index % 8];
    void encryptXmtpAttachment({ fileName: "unknown-wave56b.bin", mimeType: "application/octet-stream", bytes }).then(setPayload);
  }, []);
  if (!payload) return <div style={{ padding: 32 }}>正在准备加密附件…</div>;
  return <EncryptedAttachmentPreview open onOpenChange={() => {}} envelope={payload.envelope} attachmentKey={payload.key}
    senderLabel="队友" assigneeLabel="我" layout="modal" />;
}

if (new URLSearchParams(window.location.search).has("attachment")) {
  document.documentElement.dataset.theme = "dark";
  root.render(<AttachmentPreviewFixture />);
}
