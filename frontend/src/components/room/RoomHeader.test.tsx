import { renderToStaticMarkup } from "react-dom/server";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { RoomHeader } from "./RoomHeader";

function renderHeader() {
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
  /></MemoryRouter>);
}

async function roomShellSource(): Promise<string> {
  const nodeFsSpecifier = ["node", "fs"].join(":");
  const fs = await import(nodeFsSpecifier);
  const source: unknown = fs.readFileSync(new URL("./RoomShell.css", import.meta.url), "utf8");
  if (typeof source !== "string") throw new Error("could not read RoomShell.css");
  return source;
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
});
