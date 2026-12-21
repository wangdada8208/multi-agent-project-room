import type { ComponentProps } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { RoomHeader } from "./RoomHeader";

function renderHeader(extraProps: Partial<ComponentProps<typeof RoomHeader>> = {}) {
  return renderToStaticMarkup(<MemoryRouter><RoomHeader
    name="产品讨论"
    avatars={[]}
    pending={0}
    inspector={false}
    notifications={false}
    searchOpen={false}
    onSearch={vi.fn()}
    onNotify={vi.fn()}
    onInvite={vi.fn()}
    onMembers={vi.fn()}
    onInspector={vi.fn()}
    {...extraProps}
  /></MemoryRouter>);
}

async function roomCssSource(fileName: string): Promise<string> {
  const nodeFsSpecifier = ["node", "fs"].join(":");
  const fs = await import(nodeFsSpecifier);
  const processLike = (globalThis as { process?: { cwd(): string } }).process;
  if (!processLike) throw new Error("missing node process");
  const source: unknown = fs.readFileSync(`${processLike.cwd()}/src/components/room/${fileName}`, "utf8");
  if (typeof source !== "string") throw new Error(`could not read ${fileName}`);
  return source;
}

function roomShellSource(): Promise<string> {
  return roomCssSource("RoomShell.css");
}

function cssBlock(source: string, start: string): string {
  const startIndex = source.indexOf(start);
  if (startIndex < 0) throw new Error(`missing CSS block ${start}`);
  const openIndex = source.indexOf("{", startIndex);
  if (openIndex < 0) throw new Error(`missing opening brace for ${start}`);
  let depth = 0;
  for (let index = openIndex; index < source.length; index += 1) {
    if (source[index] === "{") depth += 1;
    if (source[index] === "}") depth -= 1;
    if (depth === 0) return source.slice(openIndex + 1, index);
  }
  throw new Error(`unclosed CSS block ${start}`);
}

describe("RoomHeader pointer ergonomics", () => {
  it("keeps the room actions discoverable with plain accessible names", () => {
    const html = renderHeader();

    for (const label of ["返回房间", "打开成员", "搜索消息", "开启助手回复通知", "邀请成员或助手", "更多房间操作"]) {
      expect(html).toContain(`aria-label="${label}"`);
    }
  });

  it("keeps an empty checklist quiet instead of showing a zero-over-zero count", () => {
    const html = renderHeader({ checklist: { open: false, id: "room-checklist", done: 0, total: 0, onToggle: vi.fn() } });

    expect(html).toContain("清单");
    expect(html).not.toContain("0/0");
  });

  it("keeps desktop header controls at least 40px and mobile controls at least 44px", async () => {
    const source = await roomShellSource();

    expect(source).toMatch(/\.wb-room-head__actions \.ui-icon-button \{[^}]*width:\s*40px/);
    expect(source).toMatch(/\.wb-room-head__actions \.ui-icon-button \{[^}]*min-height:\s*40px/);
    expect(source).toMatch(/\.wb-head-members \{[^}]*min-width:\s*40px/);
    expect(source).toMatch(/\.wb-head-members \{[^}]*height:\s*40px/);

    const mobile = cssBlock(source, "@media (max-width: 767px)");
    expect(mobile).toMatch(/\.wb-room-back \{[^}]*width:\s*44px/);
    expect(mobile).toMatch(/\.wb-room-back \{[^}]*height:\s*44px/);
    expect(mobile).toMatch(/\.wb-room-head__actions \.ui-icon-button \{[^}]*width:\s*44px/);
    expect(mobile).toMatch(/\.wb-room-head__actions \.ui-icon-button \{[^}]*min-height:\s*44px/);
  });

  it("keeps the encryption lock capsule and now pill at 40px desktop and 44px on touch widths", async () => {
    const source = await roomShellSource();

    expect(source).toMatch(/\.wb-encryption__badge \{[^}]*min-height:\s*40px/);
    expect(source).toMatch(/\.wb-inspector-status-pill \{[^}]*min-height:\s*40px/);
    expect(source).toMatch(/\.wb-privacy__lock-action \{[^}]*min-height:\s*40px/);
    const tablet = cssBlock(source, "@media (max-width: 1023px) {\n  .wb-privacy__lock-action");
    expect(tablet).toMatch(/\.wb-encryption__badge \{\s*min-height:\s*44px/);
    expect(tablet).toMatch(/\.wb-privacy__lock-action,\s*\.wb-privacy__tech-toggle\s*\{\s*min-height:\s*44px/);
    expect(source).toMatch(/\.wb-inspector-status-pill \{[^}]*min-height:\s*44px/);
  });

  it("keeps the compact paper-header encryption button at full pointer height without changing its visual footprint", async () => {
    const paper = await roomCssSource("RoomPaper.css");

    expect(paper).toMatch(/\.wb-paper-room \.wb-room-head__title \.wb-encryption__badge \{[^}]*min-width:\s*40px[^}]*min-height:\s*40px[^}]*margin-block:\s*-8px/);
    const touch = cssBlock(paper, "@media (max-width: 1023px) {\n  .wb-paper-room .wb-room-head__title .wb-encryption__badge");
    expect(touch).toMatch(/min-width:\s*44px/);
    expect(touch).toMatch(/min-height:\s*44px/);
    expect(touch).toMatch(/margin-block:\s*-10px/);
  });

  it("exposes search trigger marker only when search is enabled", () => {
    const enabled = renderHeader({ searchEnabled: true });
    const disabled = renderHeader({ searchEnabled: false });

    expect(enabled).toContain('data-room-search-trigger=""');
    expect(disabled).not.toContain("data-room-search-trigger");
  });

  it("shows pending approval dot with plain accessible label when pending > 0", () => {
    const html = renderHeader({ pending: 3 });
    expect(html).toContain('aria-label="3 个待审批"');
    expect(renderHeader({ pending: 0 })).not.toContain("个待审批");
  });

  it("switches search accessible label to local encrypted wording when encryption is present", () => {
    const html = renderHeader({ encryption: { ready: true } });
    expect(html).toContain('aria-label="本机搜索加密消息"');
    expect(html).toContain("只有房间里的人能看到");
  });

  it("renders quiet control with active label when quietUntil is in the future", () => {
    const html = renderHeader({
      quietUntil: Date.now() + 60 * 60 * 1000,
      onQuietUntilChange: vi.fn(),
    });
    expect(html).toContain("房间安静设置（安静 1 小时）");
  });

  it("keeps full title attribute on heading for long room names", () => {
    const name = "发布冲刺 · 登录修复 · 手机端体验精修";
    const html = renderHeader({ name });
    expect(html).toContain(`title="${name}"`);
    expect(html).toContain(`>${name}</h1>`);
  });

  it("renders inspector button with aria-pressed state and keyboard shortcut hint", () => {
    expect(renderHeader({ inspector: true })).toContain('aria-pressed="true"');
    expect(renderHeader({ inspector: false })).toContain('aria-keyshortcuts="Control+. Meta+."');
  });

  it("keeps checklist progress count visible when total > 0", () => {
    const html = renderHeader({ checklist: { open: true, id: "room-checklist", done: 2, total: 5, onToggle: vi.fn() } });
    expect(html).toContain("<span>2/5</span>");
    expect(html).toContain('aria-expanded="true"');
  });
});
