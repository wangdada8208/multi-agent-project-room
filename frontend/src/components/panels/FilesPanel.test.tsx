// @vitest-environment jsdom
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { apiFetch } from "../../lib/api";
import { FilesPanel } from "./FilesPanel";

vi.mock("../../lib/api", () => ({ apiFetch: vi.fn() }));

const FILES = [
  { id: "f-md", room_id: "room-1", filename: "方案.md", size: 120, uploaded_by: "小蓝", uploaded_at: "2026-12-11T08:00:00Z" },
  { id: "f-png", room_id: "room-1", filename: "截图.png", size: 2048, uploaded_by: "小绿", uploaded_at: "2026-12-11T09:00:00Z" },
];

let container: HTMLDivElement;
let root: Root;

async function flush(times = 3) {
  for (let i = 0; i < times; i += 1) {
    await act(async () => {
      await Promise.resolve();
      await new Promise((resolve) => window.setTimeout(resolve, 0));
    });
  }
}

beforeEach(() => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  vi.mocked(apiFetch).mockImplementation(async (path) => {
    if (String(path).endsWith("/files")) {
      return { ok: true, json: async () => ({ files: FILES }) } as Response;
    }
    if (String(path).includes("/files/f-md/download")) {
      return {
        ok: true,
        text: async () => "# 方案\n\n<script>alert(1)</script>\n\n正文内容",
        blob: async () => new Blob(["# 方案"], { type: "text/markdown" }),
      } as unknown as Response;
    }
    return { ok: true, blob: async () => new Blob(["x"]) } as unknown as Response;
  });
  container = document.createElement("div");
  document.body.append(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.clearAllMocks();
  vi.unstubAllGlobals();
});

describe("FilesPanel artifacts", () => {
  it("shows a kind badge and a plain source line per file", async () => {
    await act(async () => root.render(<FilesPanel roomId="room-1" />));
    await flush();
    expect(container.textContent).toContain("成果物 · 文字稿");
    expect(container.textContent).toContain("小蓝 · 放入本房");
    expect(container.textContent).toContain("成果物 · 图片");
  });

  it("previews markdown locally through the safe renderer without raw HTML injection", async () => {
    await act(async () => root.render(<FilesPanel roomId="room-1" />));
    await flush();
    const previewButton = [...container.querySelectorAll<HTMLButtonElement>("button")]
      .find((button) => button.textContent?.trim() === "预览");
    expect(previewButton).toBeTruthy();
    await act(async () => previewButton?.click());
    await flush();
    expect(container.querySelector(".file-preview")).not.toBeNull();
    expect(container.textContent).toContain("正文内容");
    expect(container.querySelector("script")).toBeNull();
  });

  it("offers no preview for images, only download", async () => {
    await act(async () => root.render(<FilesPanel roomId="room-1" />));
    await flush();
    const previewButtons = [...container.querySelectorAll<HTMLButtonElement>("button")]
      .filter((button) => button.textContent?.trim() === "预览");
    expect(previewButtons).toHaveLength(1);
    expect(container.querySelector("button[aria-label='下载 截图.png']")).not.toBeNull();
  });
});
