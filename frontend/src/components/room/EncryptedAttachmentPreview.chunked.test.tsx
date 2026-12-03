// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  clearChunkedAttachmentTransferState,
  encryptChunkedXmtpAttachment,
  ingestChunkedAttachmentFrames,
  serializeChunkedAttachmentFrame,
} from "../../lib/encryptedAttachmentChunks";
import { EncryptedAttachmentPreview } from "./EncryptedAttachmentPreview";

let host: HTMLDivElement;
let root: Root;

function deterministicBytes(byteSize: number): Uint8Array {
  const bytes = new Uint8Array(byteSize);
  for (let index = 0; index < byteSize; index += 1) bytes[index] = (index * 31 + 7) % 256;
  return bytes;
}

async function prepare() {
  const bytes = deterministicBytes(240 * 1024 + 129);
  const encrypted = await encryptChunkedXmtpAttachment({
    attachmentId: "preview-chunked",
    fileName: "archive.parlorpack",
    mimeType: "application/x-unknown-binary",
    bytes,
  });
  const frames = encrypted.chunks.map((ciphertext, index) => serializeChunkedAttachmentFrame({
    attachmentId: encrypted.manifest.attachmentId,
    index,
    ciphertext,
  }));
  return { bytes, encrypted, frames };
}

function renderPreview(encrypted: Awaited<ReturnType<typeof prepare>>["encrypted"]) {
  act(() => root.render(<EncryptedAttachmentPreview
    open
    onOpenChange={vi.fn()}
    envelope={encrypted.envelope}
    attachmentKey={encrypted.key}
    layout="modal"
  />));
}

async function flushUntil(check: () => boolean, description: string) {
  const started = Date.now();
  while (!check()) {
    if (Date.now() - started > 2500) throw new Error(`Timed out waiting for ${description}`);
    await act(async () => {
      await Promise.resolve();
      await new Promise((resolve) => window.setTimeout(resolve, 0));
    });
  }
}

beforeEach(() => {
  clearChunkedAttachmentTransferState();
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  host = document.createElement("div");
  document.body.append(host);
  root = createRoot(host);
});

afterEach(() => {
  act(() => root.unmount());
  host.remove();
  clearChunkedAttachmentTransferState();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("EncryptedAttachmentPreview chunked transfer", () => {
  it("shows received chunk progress while incomplete and opens automatically after the missing chunk arrives", async () => {
    const { encrypted, frames } = await prepare();
    act(() => {
      ingestChunkedAttachmentFrames([{ id: "first", content: frames[0] }]);
    });
    renderPreview(encrypted);
    await flushUntil(() => document.body.textContent?.includes("已收到 1/2 块") === true, "incomplete chunk progress");
    expect(document.body.textContent).toContain("正在接收加密附件");
    expect(document.body.textContent).not.toContain("保存原文件");

    await act(async () => {
      ingestChunkedAttachmentFrames([{ id: "second", content: frames[1] }]);
    });
    await flushUntil(() => document.body.textContent?.includes("保存原文件") === true, "complete attachment opens");
    expect(document.body.textContent).toContain("archive.parlorpack");
    expect(document.body.textContent).not.toContain("已收到 1/2 块");
  });

  it("saves a reassembled unknown binary byte-for-byte as the original file", async () => {
    const { bytes, encrypted, frames } = await prepare();
    const OriginalBlob = globalThis.Blob;
    const blobParts: readonly unknown[][] = [];
    class CaptureBlob extends OriginalBlob {
      constructor(parts?: BlobPart[], options?: BlobPropertyBag) {
        super(parts, options);
        blobParts.push(parts ?? []);
      }
    }
    vi.stubGlobal("Blob", CaptureBlob);
    Object.defineProperty(URL, "createObjectURL", { configurable: true, value: vi.fn(() => "blob:download") });
    Object.defineProperty(URL, "revokeObjectURL", { configurable: true, value: vi.fn() });
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    act(() => {
      ingestChunkedAttachmentFrames(frames.map((content, index) => ({ id: `frame-${index}`, content })));
    });
    renderPreview(encrypted);
    await flushUntil(() => document.body.textContent?.includes("保存原文件") === true, "save original button");

    const save = [...document.querySelectorAll<HTMLButtonElement>("button")].find((button) => button.textContent === "保存原文件");
    await act(async () => save?.click());
    expect(click).toHaveBeenCalledTimes(1);
    expect(blobParts.length).toBeGreaterThan(0);
    const savedBuffer = blobParts[0]?.[0];
    expect(savedBuffer).toBeInstanceOf(ArrayBuffer);
    expect(new Uint8Array(savedBuffer as ArrayBuffer)).toEqual(bytes);
  });

  it("refuses a damaged transfer with the required plain-language recovery instruction", async () => {
    const { encrypted, frames } = await prepare();
    const damaged = JSON.parse(frames[1].slice("MAPRA1C|".length)) as { ciphertext: string };
    const first = damaged.ciphertext[0] === "A" ? "B" : "A";
    damaged.ciphertext = `${first}${damaged.ciphertext.slice(1)}`;
    act(() => {
      ingestChunkedAttachmentFrames([
        { id: "first", content: frames[0] },
        { id: "damaged", content: `MAPRA1C|${JSON.stringify(damaged)}` },
      ]);
    });
    renderPreview(encrypted);
    await flushUntil(() => document.body.textContent?.includes("文件传输不完整，请让对方重发。") === true, "damaged transfer rejection");
    expect(document.body.textContent).not.toContain("保存原文件");
  });
});
