// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import fc from "fast-check";
import { encryptXmtpAttachment, parseXmtpAttachmentEnvelope, parseXmtpAttachmentKey } from "../../lib/xmtpAttachments";
import {
  clearEncryptedAttachmentMessages,
  prepareIncomingXmtpMessage,
  serializeEncryptedAttachmentMessage,
} from "../../lib/xmtp/attachmentMessages";
import type { DisplayMessage } from "../../lib/domain/displayMessages";
import { useRoomChecklist, type RoomChecklistController } from "../../hooks/room/useRoomChecklist";
import { Composer } from "./Composer";
import { ROOM_ATTACHMENT_FOCUS_EVENT } from "./roomAttachmentFocus";
import { MessageItem } from "./MessageItem";
import { EncryptedFilesPanel } from "../panels/EncryptedFilesPanel";
import { EncryptedAttachmentMessage } from "./EncryptedAttachmentMessage";
import { RoomChecklistCard, useRoomChecklistEditorState } from "./RoomChecklistCard";

const identityAddress = "0xabc00000000000000000000000000000000000aa";
const keyMaterial = "attachment-checklist-key-material";

let host: HTMLDivElement;
let root: Root;

async function flush(times = 4) {
  for (let index = 0; index < times; index += 1) {
    await act(async () => {
      await Promise.resolve();
      await new Promise((resolve) => window.setTimeout(resolve, 0));
    });
  }
}

async function flushUntil(check: () => boolean, description: string) {
  const started = Date.now();
  while (!check()) {
    if (Date.now() - started > 3000) throw new Error(`Timed out waiting for ${description}`);
    await flush(1);
  }
}

function message(content: string): DisplayMessage {
  return {
    id: "message-with-attachment",
    room_id: "room-attachment",
    sender_id: "sender-1",
    sender_type: "agent",
    sender_name: "助手",
    content,
    msg_type: "text",
    created_at: "2026-12-01T00:00:00.000Z",
    actor: "local",
    sourceSubtitle: "电脑端助手",
  };
}

function fixedAttachmentContent(fileName: string): string {
  const envelope = parseXmtpAttachmentEnvelope({
    version: 1,
    ciphertextSizeBucket: 4096,
    ciphertextSha256: "a".repeat(64),
    encryptedMetadata: {
      iv: "A".repeat(16),
      ciphertext: "A".repeat(5462),
    },
  });
  const key = parseXmtpAttachmentKey("A".repeat(43));
  return serializeEncryptedAttachmentMessage({
    text: "",
    attachment: {
      id: `attachment-${fileName.length}`,
      fileName,
      mimeType: "application/pdf",
      byteSize: 128,
      createdAt: "2026-12-01T00:00:00.000Z",
      envelope,
      key,
    },
  });
}

async function attachmentCssSource(): Promise<string> {
  const nodeFsSpecifier = ["node", "fs"].join(":");
  const fs = await import(nodeFsSpecifier);
  const processLike = (globalThis as { process?: { cwd(): string } }).process;
  if (!processLike) throw new Error("missing node process");
  const source: unknown = fs.readFileSync(`${processLike.cwd()}/src/components/room/EncryptedAttachmentMessage.css`, "utf8");
  if (typeof source !== "string") throw new Error("could not read attachment css");
  return source;
}

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  localStorage.clear();
  clearEncryptedAttachmentMessages();
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
});

afterEach(() => {
  act(() => root.unmount());
  host.remove();
  localStorage.clear();
  clearEncryptedAttachmentMessages();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

describe("EncryptedAttachmentMessage", () => {
  it("shows long encrypted file names safely in plain language without leaking content", async () => {
    const fileName = `需求评审-${"非常长的文件名".repeat(18)}.pdf`;
    const encoded = fixedAttachmentContent(fileName);
    act(() => root.render(<EncryptedAttachmentMessage message={message(encoded)} senderLabel="助手" />));

    const card = host.querySelector<HTMLButtonElement>(".encrypted-attachment-message__card");
    expect(card).not.toBeNull();
    expect(card?.title).toBe(fileName);
    expect(card?.textContent).toContain("已加密 · 仅本房间成员可见 · 点按打开");
    expect(card?.textContent).not.toMatch(/XMTP|SHA256|blob|AES|payload|stack|http/iu);
    expect(card?.textContent).not.toContain("MAPRA1|");
    expect(card?.textContent).not.toContain("aaaa");
    expect(host.querySelector(".encrypted-attachment-message__secure svg")).not.toBeNull();

    const css = await attachmentCssSource();
    expect(css).toMatch(/\.encrypted-attachment-message__copy strong,[\s\S]*?\{[^}]*overflow-wrap:\s*anywhere/u);
    expect(css).toContain("border: 1px solid var(--border-2)");
  });

  it("keeps fixed-seed long file names inside one plain-language card", () => {
    fc.assert(fc.property(
      fc.integer({ min: 24, max: 120 }),
      (length) => {
        const fileName = `${"验收材料".repeat(Math.ceil(length / 4)).slice(0, length)}.pdf`;
        act(() => root.render(<EncryptedAttachmentMessage message={message(fixedAttachmentContent(fileName))} senderLabel="助手" />));
        const card = host.querySelector<HTMLButtonElement>(".encrypted-attachment-message__card");
        expect(card).not.toBeNull();
        expect(card?.getAttribute("aria-label")).toBe(`打开附件 ${fileName}`);
        expect(card?.textContent).toContain("已加密");
        expect(card?.textContent).not.toMatch(/XMTP|SHA256|blob|AES|payload|stack|http/iu);
      },
    ), { seed: 175_302, numRuns: 10 });
  });

  it("decrypts a patch locally, writes the real checklist once, reopens it, and drafts rejection text", async () => {
    const patch = "--- a/a.ts\n+++ b/a.ts\n@@ -1 +1 @@\n-old secret\n+new secret\n";
    const bytes = new TextEncoder().encode(patch);
    const byteBuffer = new ArrayBuffer(bytes.byteLength);
    new Uint8Array(byteBuffer).set(bytes);
    const encrypted = await encryptXmtpAttachment({
      fileName: "change.diff",
      mimeType: "text/plain",
      bytes: byteBuffer,
    });
    const encoded = serializeEncryptedAttachmentMessage({
      text: "",
      attachment: {
        id: "attachment-1",
        fileName: "change.diff",
        mimeType: "text/plain",
        byteSize: bytes.byteLength,
        createdAt: "2026-12-01T00:00:00.000Z",
        envelope: encrypted.envelope,
        key: encrypted.key,
      },
    });
    const visibleText = prepareIncomingXmtpMessage("message-with-attachment", encoded);
    expect(visibleText).toBe("");

    let checklist: RoomChecklistController | undefined;
    function Probe() {
      checklist = useRoomChecklist({ roomId: "room-attachment", identityAddress, keyMaterial });
      const editor = useRoomChecklistEditorState("room-attachment");
      return <>
        <RoomChecklistCard roomId="room-attachment" checklist={checklist} currentUserLabel="我" editor={editor} />
        <MessageItem message={message(visibleText)} />
        <Composer disabled={false} onlineAgents={[]} onSend={() => true} encrypted roomId="room-attachment" identityAddress={identityAddress} draftKeyMaterial={keyMaterial} />
      </>;
    }
    act(() => root.render(<Probe />));
    await flushUntil(() => checklist?.state === "ready", "room checklist ready");

    const card = host.querySelector<HTMLElement>('[aria-label="打开附件 change.diff"]');
    expect(card).toBeTruthy();
    expect(card?.textContent).toContain("代码变更");
    expect(card?.textContent).toContain("仅本房间成员可见");
    act(() => window.dispatchEvent(new CustomEvent(ROOM_ATTACHMENT_FOCUS_EVENT, {
      detail: { roomId: "room-attachment", attachmentId: "attachment-1" },
    })));
    await flushUntil(() => document.body.textContent?.includes("这份代码变更涉及 1 个文件") === true, "direct attachment review focus");
    expect(document.body.textContent).toContain("old secret");
    expect(document.body.textContent).toContain("new secret");

    const add = [...document.querySelectorAll<HTMLButtonElement>("button")]
      .find((button) => button.textContent === "加入核对清单");
    expect(add).toBeTruthy();
    await act(async () => add?.click());
    await flushUntil(() => document.body.textContent?.includes("已加入核对清单。") === true, "checklist added feedback");
    expect(checklist?.items).toHaveLength(1);
    expect(checklist?.items[0]?.title).toBe("验收代码变更：change.diff");
    expect(host.textContent).toContain("验收代码变更：change.diff");

    await act(async () => add?.click());
    await flushUntil(() => document.body.textContent?.includes("已在核对清单中。") === true, "duplicate checklist feedback");
    expect(checklist?.items).toHaveLength(1);

    const openList = [...document.querySelectorAll<HTMLButtonElement>("button")]
      .find((button) => button.textContent === "查看清单");
    expect(openList).toBeTruthy();
    await act(async () => openList?.click());
    await flush();
    const item = host.querySelector<HTMLElement>(`[data-checklist-item-id="${checklist?.items[0]?.id}"]`);
    expect(item?.className).toContain("wb-checklist-item--highlighted");

    await act(async () => card?.click());
    await flushUntil(() => document.body.textContent?.includes("这份代码变更涉及 1 个文件") === true, "reopened decrypted code review");
    const reject = [...document.querySelectorAll<HTMLButtonElement>("button")]
      .find((button) => button.textContent === "打回修改");
    await act(async () => reject?.click());
    await flushUntil(() => {
      const textarea = host.querySelector<HTMLTextAreaElement>("textarea");
      return textarea?.value.includes("请修改这份代码变更：change.diff") === true;
    }, "request changes composer draft");
  });
});

it("lists only received attachments belonging to the current encrypted room", () => {
  fc.assert(fc.property(fc.integer({ min: 1, max: 48 }), (length) => {
    const fileName = `${"档".repeat(length)}.pdf`;
    const current = message(fixedAttachmentContent(fileName));
    const other = { ...message(fixedAttachmentContent("别的房间.pdf")), id: "other", room_id: "another-room" };
    const chat = { ...message("聊天正文"), id: "text" };
    act(() => root.render(<EncryptedFilesPanel roomId={current.room_id} messages={[other, chat, current]} />));
    expect([...host.querySelectorAll("li button")].map((button) => button.getAttribute("aria-label")))
      .toEqual([`打开附件 ${fileName}`]);
    expect(host.textContent).not.toContain("聊天正文");
    expect(host.textContent).not.toContain("别的房间");
  }), { seed: 179_301, numRuns: 16 });
});

it("shows the encrypted empty state with only ordinary chat messages", () => {
  const chat = message("聊天正文");
  act(() => root.render(<EncryptedFilesPanel roomId={chat.room_id} messages={[chat]} />));
  expect(host.textContent).toContain("还没有收到附件");
  expect(host.querySelector("button")).toBeNull();
});

it("shows chunked transfer reassurance hint for attachments at or above 2 MiB", () => {
  const envelope = parseXmtpAttachmentEnvelope({
    version: 1,
    ciphertextSizeBucket: 4096,
    ciphertextSha256: "b".repeat(64),
    encryptedMetadata: { iv: "A".repeat(16), ciphertext: "A".repeat(5462) },
  });
  const key = parseXmtpAttachmentKey("A".repeat(43));
  const encoded = serializeEncryptedAttachmentMessage({
    text: "",
    attachment: {
      id: "large-att",
      fileName: "design-pack.zip",
      mimeType: "application/zip",
      byteSize: 3 * 1024 * 1024,
      createdAt: "2026-12-01T00:00:00.000Z",
      envelope,
      key,
    },
  });
  act(() => root.render(<EncryptedAttachmentMessage message={message(encoded)} senderLabel="助手" />));
  expect(host.textContent).toContain("3 MB");
  expect(host.textContent).toContain("大文件自动分块加密");
  expect(host.querySelector(".encrypted-attachment-message__icon--file")).not.toBeNull();
});

it("applies semantic icon well classes for patch, image, and pdf attachments", () => {
  const envelope = parseXmtpAttachmentEnvelope({
    version: 1,
    ciphertextSizeBucket: 4096,
    ciphertextSha256: "c".repeat(64),
    encryptedMetadata: { iv: "A".repeat(16), ciphertext: "A".repeat(5462) },
  });
  const key = parseXmtpAttachmentKey("A".repeat(43));
  const cases = [
    ["patch.diff", "text/plain", "encrypted-attachment-message__icon--code_patch", "代码变更"],
    ["photo.png", "image/png", "encrypted-attachment-message__icon--image", "图片"],
    ["doc.pdf", "application/pdf", "encrypted-attachment-message__icon--pdf", "PDF 文档"],
  ] as const;
  for (const [fileName, mimeType, iconClass, label] of cases) {
    const encoded = serializeEncryptedAttachmentMessage({
      text: "",
      attachment: {
        id: `att-${fileName}`,
        fileName,
        mimeType,
        byteSize: 2048,
        createdAt: "2026-12-01T00:00:00.000Z",
        envelope,
        key,
      },
    });
    act(() => root.render(<EncryptedAttachmentMessage message={message(encoded)} senderLabel="助手" />));
    expect(host.querySelector(`.${iconClass}`)).not.toBeNull();
    expect(host.textContent).toContain(label);
  }
});

it("omits chunked transfer hint for small attachments", () => {
  act(() => root.render(<EncryptedAttachmentMessage message={message(fixedAttachmentContent("small.pdf"))} senderLabel="助手" />));
  expect(host.querySelector(".encrypted-attachment-message__chunk-hint")).toBeNull();
  expect(host.textContent).toContain("128 B");
});

it("keeps EncryptedAttachmentMessage CSS free of raw hex and gradients", async () => {
  const css = await attachmentCssSource();
  expect(css).not.toMatch(/#[0-9a-fA-F]{3,8}\b/u);
  expect(css).not.toMatch(/linear-gradient|radial-gradient/u);
  expect(css).toContain("var(--jade-bg)");
  expect(css).toContain("var(--jade-border)");
});

it("renders nothing when a message contains no attachment payload", () => {
  act(() => root.render(<EncryptedAttachmentMessage message={message("普通聊天消息")} senderLabel="助手" />));
  expect(host.querySelector(".encrypted-attachment-message")).toBeNull();
});

it("keeps EncryptedAttachmentMessage copy hints on AA text-2 and clean padding-box clipping", async () => {
  const css = await attachmentCssSource();
  expect(css).toContain("background-clip: padding-box;");
  expect(css).toMatch(/\.encrypted-attachment-message__chunk-hint\s*\{[^}]*color:\s*var\(--text-2\)/u);
  expect(css).toMatch(/\.encrypted-attachment-message__copy small\s*\{[^}]*color:\s*var\(--text-2\)/u);
});
