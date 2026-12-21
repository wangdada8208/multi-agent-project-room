// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { encryptXmtpAttachment } from "../../lib/xmtpAttachments";
import { EncryptedAttachmentPreview, sanitizeAttachmentDownloadName } from "./EncryptedAttachmentPreview";

const patchText = `--- a/src/price.ts
+++ b/src/price.ts
@@ -1,3 +1,3 @@
 const price = 12;
-const shipping = 8;
+const shipping = 0;
 export { price };
`;

let host: HTMLDivElement;
let root: Root;

async function encrypted(fileName: string, mimeType: string, content: string | Uint8Array) {
  const bytes = typeof content === "string" ? new TextEncoder().encode(content) : content;
  const copy = new ArrayBuffer(bytes.byteLength);
  new Uint8Array(copy).set(bytes);
  return encryptXmtpAttachment({ fileName, mimeType, bytes: copy });
}

function renderPreview(props: Parameters<typeof EncryptedAttachmentPreview>[0]) {
  act(() => root.render(<EncryptedAttachmentPreview {...props} />));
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

describe("EncryptedAttachmentPreview", () => {
  it("sanitizes missing and path-shaped filenames before download", () => {
    expect(sanitizeAttachmentDownloadName("../../secret.bin")).toBe("secret.bin");
    expect(sanitizeAttachmentDownloadName("a/b\\c.bin")).toBe("a-b-c.bin");
    expect(sanitizeAttachmentDownloadName("")).toBe("附件");
  });

  it("decrypts a code change locally in a Glisse modal and renders the review actions", async () => {
    const attachment = await encrypted("price.patch", "text/plain", patchText);
    const onOpenChange = vi.fn();
    const onAddToChecklist = vi.fn(() => true);
    const onRequestChanges = vi.fn(() => true);
    renderPreview({
      open: true,
      onOpenChange,
      envelope: attachment.envelope,
      attachmentKey: attachment.key,
      layout: "modal",
      onAddToChecklist,
      onRequestChanges,
    });

    await flushUntil(() => host.textContent?.includes("这份代码变更涉及 1 个文件") === true, "decrypted code review");
    expect(document.querySelector("dialog.lg-modal")).not.toBeNull();
    expect(host.textContent).toContain("price.patch");
    expect(host.textContent).toContain("const shipping = 8;");
    expect(host.textContent).toContain("const shipping = 0;");
    expect(host.textContent).toContain("只在这台设备上解开查看");
    expect(host.textContent).not.toMatch(/diff|hunk|MIME/iu);

    const add = [...document.querySelectorAll<HTMLButtonElement>("button")].find((button) => button.textContent === "加入核对清单");
    await act(async () => add?.click());
    await flushUntil(() => document.body.textContent?.includes("已加入核对清单。") === true, "checklist feedback");
    expect(onAddToChecklist).toHaveBeenCalledTimes(1);

    const reject = [...document.querySelectorAll<HTMLButtonElement>("button")].find((button) => button.textContent === "打回修改");
    await act(async () => reject?.click());
    await flushUntil(() => onRequestChanges.mock.calls.length === 1, "request changes callback");
  });

  it("shows image bytes through a local object URL only after local decryption", async () => {
    const createUrl = vi.fn(() => "blob:local-preview");
    const revokeUrl = vi.fn();
    Object.defineProperty(URL, "createObjectURL", { configurable: true, value: createUrl });
    Object.defineProperty(URL, "revokeObjectURL", { configurable: true, value: revokeUrl });
    const png = new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 1, 2, 3]);
    const attachment = await encrypted("screen.png", "image/png", png);
    renderPreview({
      open: true,
      onOpenChange: vi.fn(),
      envelope: attachment.envelope,
      attachmentKey: attachment.key,
      layout: "modal",
    });

    await flushUntil(() => document.querySelector('img[alt*="screen.png"]') !== null, "decrypted image preview");
    expect(createUrl).toHaveBeenCalledTimes(1);
    expect(document.querySelector<HTMLImageElement>("img")?.src).toBe("blob:local-preview");
    expect(document.body.textContent).toContain("图片只在这台设备上解开显示");
  });

  it("reports a wrong key in plain language without exposing attachment content", async () => {
    const attachment = await encrypted("price.patch", "text/plain", patchText);
    const wrongKey = `${attachment.key[0] === "A" ? "B" : "A"}${attachment.key.slice(1)}`;
    renderPreview({
      open: true,
      onOpenChange: vi.fn(),
      envelope: attachment.envelope,
      attachmentKey: wrongKey,
      layout: "modal",
    });

    await flushUntil(() => document.body.textContent?.includes("附件没有打开") === true, "wrong key error");
    expect(document.body.textContent).toContain("附件密钥不对，或附件内容已经损坏。");
    expect(document.body.textContent).not.toContain("new secret");
  });

  it("shows PDF bytes in a local viewer instead of treating them as plain text", async () => {
    const createUrl = vi.fn(() => "blob:local-pdf");
    Object.defineProperty(URL, "createObjectURL", { configurable: true, value: createUrl });
    const pdf = new TextEncoder().encode("%PDF-1.4\n1 0 obj\n<<>>\nendobj\n");
    const attachment = await encrypted("plan.pdf", "application/pdf", pdf);
    renderPreview({
      open: true,
      onOpenChange: vi.fn(),
      envelope: attachment.envelope,
      attachmentKey: attachment.key,
      layout: "modal",
    });

    await flushUntil(() => document.querySelector('iframe[title*="plan.pdf"]') !== null, "decrypted PDF preview");
    expect(createUrl).toHaveBeenCalledTimes(1);
    expect(document.querySelector<HTMLIFrameElement>("iframe")?.src).toBe("blob:local-pdf");
    expect(document.body.textContent).toContain("这份 PDF 只在这台设备上解开显示");
    expect(document.body.textContent).not.toContain("endobj");
  });
});


describe("EncryptedAttachmentPreview save original", () => {
  it("offers 保存原文件 for an unknown binary attachment after decryption", async () => {
    const attachment = await encrypted("bundle.parlorpack", "application/x-unknown-binary", new Uint8Array([0, 159, 3, 4]));
    renderPreview({
      open: true,
      onOpenChange: vi.fn(),
      envelope: attachment.envelope,
      attachmentKey: attachment.key,
      layout: "modal",
    });

    await flushUntil(() => document.body.textContent?.includes("保存原文件") === true, "save original button");
    expect(document.body.textContent).toContain("bundle.parlorpack");
  });

  it("offers 保存原文件 for a PDF and for an attachment with no filename", async () => {
    const pdf = await encrypted("plan.pdf", "application/pdf", new TextEncoder().encode("%PDF-1.4\n"));
    renderPreview({ open: true, onOpenChange: vi.fn(), envelope: pdf.envelope, attachmentKey: pdf.key, layout: "modal" });
    await flushUntil(() => document.body.textContent?.includes("保存原文件") === true, "PDF save original");
    act(() => root.unmount());
    host.remove();
    host = document.createElement("div");
    document.body.append(host);
    root = createRoot(host);

    const unnamed = await encrypted("", "application/octet-stream", new Uint8Array([7, 7, 7]));
    renderPreview({ open: true, onOpenChange: vi.fn(), envelope: unnamed.envelope, attachmentKey: unnamed.key, layout: "modal" });
    await flushUntil(() => document.body.textContent?.includes("未命名附件") === true, "unnamed attachment");
    expect(document.body.textContent).toContain("保存原文件");
  });

  it("sanitizes control characters and dot-only names for downloads", () => {
    expect(sanitizeAttachmentDownloadName("report\u0000\u001f.pdf")).toBe("report--.pdf");
    expect(sanitizeAttachmentDownloadName("...")).toBe("附件");
    expect(sanitizeAttachmentDownloadName("  .hidden  ")).toBe("hidden");
  });

  it("renders a plain-text document preview safely with emerald privacy banner", async () => {
    const doc = await encrypted("notes.txt", "text/plain", "第一行验收记录\n第二行补充说明");
    renderPreview({ open: true, onOpenChange: vi.fn(), envelope: doc.envelope, attachmentKey: doc.key, layout: "modal" });
    await flushUntil(() => document.body.textContent?.includes("第一行验收记录") === true, "document preview");
    expect(document.querySelector(".encrypted-attachment-preview__privacy")?.textContent).toContain("只在这台设备上解开查看");
    expect(document.body.textContent).toContain("notes.txt");
  });

  it("keeps EncryptedAttachmentPreview CSS free of raw hex and gradients", async () => {
    const nodeFsSpecifier = ["node", "fs"].join(":");
    const fs = await import(nodeFsSpecifier);
    const processLike = (globalThis as { process?: { cwd(): string } }).process;
    if (!processLike) throw new Error("missing node process");
    const css: string = fs.readFileSync(`${processLike.cwd()}/src/components/room/EncryptedAttachmentPreview.css`, "utf8");
    expect(css).not.toMatch(/#[0-9a-fA-F]{3,8}\b/u);
    expect(css).not.toMatch(/linear-gradient|radial-gradient/u);
    expect(css).toContain("var(--jade-bg)");
    expect(css).toContain("var(--jade-border)");
  });

  it("renders nothing inside dialog when open is false", async () => {
    const doc = await encrypted("hidden.txt", "text/plain", "不应该出现");
    renderPreview({ open: false, onOpenChange: vi.fn(), envelope: doc.envelope, attachmentKey: doc.key, layout: "modal" });
    expect(document.body.textContent).not.toContain("不应该出现");
  });

  it("keeps modal/sheet surfaces edged with Direction C border-2 and AA receiving hints", async () => {
    const nodeFsSpecifier = ["node", "fs"].join(":");
    const fs = await import(nodeFsSpecifier);
    const processLike = (globalThis as { process?: { cwd(): string } }).process;
    if (!processLike) throw new Error("missing node process");
    const css: string = fs.readFileSync(`${processLike.cwd()}/src/components/room/EncryptedAttachmentPreview.css`, "utf8");
    expect(css).toContain("border: 1px solid var(--border-2);");
    expect(css).toContain("background-clip: padding-box;");
    expect(css).toMatch(/\.encrypted-attachment-preview__receiving-hint\s*\{[^}]*color:\s*var\(--text-2\)/u);
  });
});
