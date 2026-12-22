// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ComposerAttachmentDock, type PreparedEncryptedAttachment } from "./ComposerAttachmentDock";
import { MAX_INLINE_ATTACHMENT_SOURCE_BYTES } from "../../lib/xmtp/attachmentMessages";
import { MAX_ENCRYPTED_ATTACHMENT_BYTES } from "../../lib/xmtpAttachments";

let host: HTMLDivElement;
let root: Root;

function renderDock(onReady = vi.fn()) {
  act(() => root.render(<ComposerAttachmentDock onReady={onReady} />));
  const input = host.querySelector<HTMLInputElement>('input[type="file"]');
  if (!input) throw new Error("Missing file input");
  return { input, onReady };
}


function textFile(name: string, text: string, type = "text/plain") {
  const file = new File([text], name, { type });
  const bytes = new TextEncoder().encode(text);
  Object.defineProperty(file, "arrayBuffer", {
    configurable: true,
    value: async () => {
      const copy = new ArrayBuffer(bytes.byteLength);
      new Uint8Array(copy).set(bytes);
      return copy;
    },
  });
  return file;
}


function binaryFile(name: string, byteSize: number, type = "application/octet-stream") {
  const bytes = new Uint8Array(byteSize);
  for (let index = 0; index < byteSize; index += 1) bytes[index] = index % 251;
  const file = new File([bytes], name, { type });
  Object.defineProperty(file, "arrayBuffer", {
    configurable: true,
    value: async () => {
      const copy = new ArrayBuffer(bytes.byteLength);
      new Uint8Array(copy).set(bytes);
      return copy;
    },
  });
  return file;
}

function chooseFile(input: HTMLInputElement, file: File) {
  act(() => {
    Object.defineProperty(input, "files", { configurable: true, value: [file] });
    input.dispatchEvent(new Event("change", { bubbles: true }));
  });
}

async function flushUntil(check: () => boolean, description: string) {
  const started = Date.now();
  while (!check()) {
    if (Date.now() - started > 2000) throw new Error(`Timed out waiting for ${description}`);
    await act(async () => {
      await Promise.resolve();
      await new Promise((resolve) => window.setTimeout(resolve, 0));
    });
  }
}

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
});

afterEach(() => {
  act(() => root.unmount());
  host.remove();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("ComposerAttachmentDock", () => {
  it("discloses the 10 MB end-to-end attachment budget before the picker opens", () => {
    renderDock();
    expect(host.textContent).toContain("最大 10 MB");
    expect(host.textContent).toContain("端到端加密直传");
    expect(host.querySelector("button")?.getAttribute("aria-label")).toContain("支持图片与常见文件");
    expect(host.querySelector("button")?.getAttribute("aria-label")).toContain("单个文件最大 10 MB");
  });

  it("encrypts a chosen patch locally and reports only ciphertext plus the local key handle", async () => {
    const readyAttachments: PreparedEncryptedAttachment[] = [];
    const { input, onReady } = renderDock(vi.fn((attachment: PreparedEncryptedAttachment) => {
      readyAttachments.push(attachment);
    }));
    const secretPatch = "--- a/a.ts\n+++ b/a.ts\n@@ -1 +1 @@\n-old secret\n+new secret\n";
    chooseFile(input, textFile("price.patch", secretPatch));

    await flushUntil(() => readyAttachments.length === 1, "encrypted attachment");
    const attachment = readyAttachments[0];
    if (!attachment) throw new Error("Missing ready attachment");
    expect(attachment.fileName).toBe("price.patch");
    expect(attachment.envelope.ciphertextSizeBucket).toBeGreaterThan(0);
    expect(attachment.key).toBeTruthy();
    const serialized = JSON.stringify(attachment.envelope);
    expect(serialized).not.toContain("price.patch");
    expect(serialized).not.toContain("old secret");
    expect(serialized).not.toContain("new secret");
    expect(host.textContent).not.toContain("正在本机加密附件");
  });

  it("shows progress with a cancel button and cancellation prevents a ready attachment", async () => {
    const { input, onReady } = renderDock();
    const originalEncrypt = crypto.subtle.encrypt.bind(crypto.subtle);
    let release: () => void = () => {};
    const hold = new Promise<void>((resolve) => { release = resolve; });
    vi.spyOn(crypto.subtle, "encrypt").mockImplementation(async (algorithm, key, data) => {
      await hold;
      return originalEncrypt(algorithm, key, data);
    });

    chooseFile(input, textFile("notes.txt", "附件内容".repeat(2000)));
    await flushUntil(() => document.body.textContent?.includes("正在本机加密附件") === true, "progress card");
    expect(document.body.querySelector(".composer-attachment-dock__card")?.parentElement).toBe(document.body);
    expect(document.body.textContent).toContain("取消");
    const cancel = [...document.body.querySelectorAll<HTMLButtonElement>("button")].find((button) => button.textContent === "取消");
    await act(async () => cancel?.click());
    expect(document.body.textContent).not.toContain("正在本机加密附件");
    release();
    await flushUntil(() => true, "release");
    expect(onReady).not.toHaveBeenCalled();
  });

  it("returns focus to the attachment trigger after encryption is cancelled", async () => {
    const triggerRef = { current: null as HTMLButtonElement | null };
    const { input } = (() => {
      act(() => root.render(<ComposerAttachmentDock onReady={vi.fn()} triggerRef={triggerRef} />));
      const fileInput = host.querySelector<HTMLInputElement>('input[type="file"]');
      if (!fileInput) throw new Error("Missing file input");
      return { input: fileInput };
    })();
    const originalEncrypt = crypto.subtle.encrypt.bind(crypto.subtle);
    let release: () => void = () => {};
    const hold = new Promise<void>((resolve) => { release = resolve; });
    vi.spyOn(crypto.subtle, "encrypt").mockImplementation(async (algorithm, key, data) => {
      await hold;
      return originalEncrypt(algorithm, key, data);
    });
    chooseFile(input, textFile("notes.txt", "附件内容".repeat(2000)));
    await flushUntil(() => document.body.textContent?.includes("正在本机加密附件") === true, "progress card");
    const cancel = [...document.body.querySelectorAll<HTMLButtonElement>("button")].find((button) => button.textContent === "取消");
    await act(async () => cancel?.click());
    await act(async () => new Promise<void>((resolve) => window.requestAnimationFrame(() => resolve())));
    expect(document.activeElement).toBe(triggerRef.current);
    release();
  });

  it("returns focus to the attachment trigger when an error notice is dismissed", async () => {
    const triggerRef = { current: null as HTMLButtonElement | null };
    act(() => root.render(<ComposerAttachmentDock onReady={vi.fn()} triggerRef={triggerRef} />));
    const input = host.querySelector<HTMLInputElement>('input[type="file"]');
    if (!input) throw new Error("Missing file input");
    const file = new File(["x"], "too-big.bin", { type: "application/octet-stream" });
    Object.defineProperty(file, "size", { configurable: true, value: MAX_ENCRYPTED_ATTACHMENT_BYTES + 1 });
    chooseFile(input, file);
    const dismiss = document.body.querySelector<HTMLButtonElement>(".composer-attachment-dock__dismiss");
    await act(async () => dismiss?.click());
    await act(async () => new Promise<void>((resolve) => window.requestAnimationFrame(() => resolve())));
    expect(document.activeElement).toBe(triggerRef.current);
  });

  it.each([
    ["240 KiB - 1", MAX_INLINE_ATTACHMENT_SOURCE_BYTES - 1, undefined],
    ["240 KiB", MAX_INLINE_ATTACHMENT_SOURCE_BYTES, undefined],
    ["240 KiB + 1", MAX_INLINE_ATTACHMENT_SOURCE_BYTES + 1, 2],
  ])("keeps the single-package boundary and starts chunking only after it: %s", async (_label, byteSize, chunkCount) => {
    const ready: PreparedEncryptedAttachment[] = [];
    const { input } = renderDock(vi.fn((attachment: PreparedEncryptedAttachment) => ready.push(attachment)));
    chooseFile(input, binaryFile("boundary.bin", byteSize));
    await flushUntil(() => ready.length === 1, `${byteSize} boundary encryption`);
    expect(ready[0]?.chunkCount).toBe(chunkCount);
    expect(host.textContent).not.toContain("超过 10 MB 上限");
  });

  it("keeps a failed file available for in-place encryption retry", async () => {
    const ready: PreparedEncryptedAttachment[] = [];
    const { input } = renderDock(vi.fn((attachment: PreparedEncryptedAttachment) => ready.push(attachment)));
    const originalEncrypt = crypto.subtle.encrypt.bind(crypto.subtle);
    const spy = vi.spyOn(crypto.subtle, "encrypt");
    spy.mockImplementationOnce(async () => { throw new Error("temporary crypto failure"); });
    spy.mockImplementation(async (algorithm, key, data) => originalEncrypt(algorithm, key, data));

    chooseFile(input, textFile("retry.txt", "加密失败后仍然保留这个文件"));
    await flushUntil(() => document.body.textContent?.includes("重试加密") === true, "encryption failure notice");
    expect(document.body.textContent).toContain("原文件没有发出");
    expect(ready).toHaveLength(0);

    const retry = [...document.body.querySelectorAll<HTMLButtonElement>("button")].find((button) => button.textContent === "重试加密");
    await act(async () => retry?.click());
    await flushUntil(() => ready.length === 1, "retried encrypted attachment");
    expect(ready[0]?.fileName).toBe("retry.txt");
    expect(document.body.textContent).not.toContain("重试加密");
  });

  it("uses a plain 10 MB size limit warning without starting encryption", () => {
    const { input, onReady } = renderDock();
    const file = new File(["x"], "too-big.bin", { type: "application/octet-stream" });
    Object.defineProperty(file, "size", { configurable: true, value: MAX_ENCRYPTED_ATTACHMENT_BYTES + 1 });
    chooseFile(input, file);
    expect(document.body.textContent).toContain("超过 10 MB 上限");
    expect(document.body.textContent).toContain("请压缩后再试，或分成几个小文件");
    expect(onReady).not.toHaveBeenCalled();
  });

  it("falls back to a plain unnamed label when a selected file has an empty name", async () => {
    const ready: PreparedEncryptedAttachment[] = [];
    const { input } = renderDock(vi.fn((attachment: PreparedEncryptedAttachment) => ready.push(attachment)));
    chooseFile(input, textFile("", "hello world"));
    await flushUntil(() => ready.length === 1, "unnamed encrypted attachment");
    expect(ready[0]?.fileName).toBe("未命名附件");
  });

  it("keeps oversize warnings free of engineering jargon", () => {
    const { input } = renderDock();
    const file = new File(["x"], "huge.bin", { type: "application/octet-stream" });
    Object.defineProperty(file, "size", { configurable: true, value: MAX_ENCRYPTED_ATTACHMENT_BYTES + 2048 });
    chooseFile(input, file);
    expect(document.body.textContent).not.toMatch(/\b(?:AES|XMTP|vault|blob|payload|MIME|ciphertext)\b/iu);
  });

  it("disables the trigger button and ignores file selections while disabled", () => {
    const onReady = vi.fn();
    act(() => root.render(<ComposerAttachmentDock disabled onReady={onReady} />));
    const trigger = host.querySelector<HTMLButtonElement>(".composer-attachment-dock__trigger");
    const input = host.querySelector<HTMLInputElement>('input[type="file"]');
    expect(trigger?.disabled).toBe(true);
    expect(input?.disabled).toBe(true);
    if (input) chooseFile(input, textFile("ignored.txt", "should not encrypt"));
    expect(onReady).not.toHaveBeenCalled();
  });

  it("aborts an older encryption run when a newer file is chosen", async () => {
    const ready: PreparedEncryptedAttachment[] = [];
    const { input } = renderDock(vi.fn((attachment: PreparedEncryptedAttachment) => ready.push(attachment)));
    const originalEncrypt = crypto.subtle.encrypt.bind(crypto.subtle);
    let releaseFirst: () => void = () => {};
    let callCount = 0;
    vi.spyOn(crypto.subtle, "encrypt").mockImplementation(async (algorithm, key, data) => {
      callCount += 1;
      if (callCount === 1) {
        await new Promise<void>((resolve) => { releaseFirst = resolve; });
      }
      return originalEncrypt(algorithm, key, data);
    });
    chooseFile(input, textFile("first.txt", "first"));
    await flushUntil(() => callCount === 1, "first encryption started");
    chooseFile(input, textFile("second.txt", "second"));
    await flushUntil(() => ready.length === 1, "second encryption ready");
    releaseFirst();
    await flushUntil(() => true, "release first");
    expect(ready.map((item) => item.fileName)).toEqual(["second.txt"]);
  });
});
