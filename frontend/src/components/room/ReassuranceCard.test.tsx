import { renderToStaticMarkup } from "react-dom/server";
import { expect, it } from "vitest";
import { identifierPreview, ReassuranceCard } from "./ReassuranceCard";

it("shows the verified member by name and includes only the truncated room identifier", () => {
  const id = "abcdfull-private-identifierwxyz";
  const html = renderToStaticMarkup(<ReassuranceCard ready
    members={[{ id: "member-1", name: "小满", kind: "human" }]}
    checkedAtLabel="今天" groupIdPreview={identifierPreview(id, "已生成")} />);
  expect(html).toContain("已加密核对通过");
  expect(html).toContain("小满");
  expect(html).toContain("abcd…wxyz");
  expect(html).not.toContain(id);
  expect(html).not.toContain("member-1");
  expect(renderToStaticMarkup(<ReassuranceCard ready={false} members={[]} />)).toContain("还没核对完");
});

it("renders dual-channel verified badge and member count for multiple participants", () => {
  const html = renderToStaticMarkup(
    <ReassuranceCard
      ready
      members={[
        { id: "m1", name: "小满", kind: "human" },
        { id: "m2", name: "阿澈助手", kind: "agent" },
      ]}
    />,
  );
  expect(html).toContain("wb-reassurance--ready");
  expect(html).toContain("本机已核对");
  expect(html).toContain("这间房只有 2 个人/助手能解开。");
});

it("renders pending badge and calm state when not yet verified", () => {
  const html = renderToStaticMarkup(<ReassuranceCard ready={false} members={[{ id: "m1", name: "小满", kind: "human" }]} />);
  expect(html).toContain("wb-reassurance--pending");
  expect(html).toContain("核对中");
  expect(html).toContain("只有 1 个人能解开。");
});

it("truncates short and empty identifiers without leaking raw text", () => {
  expect(identifierPreview("", "尚未生成")).toBe("尚未生成");
  expect(identifierPreview("   ", "尚未生成")).toBe("尚未生成");
  expect(identifierPreview("abcd", "尚未生成")).toBe("已生成，完整值不展示");
  expect(identifierPreview("1234567890abcdef", "尚未生成")).toBe("1234…cdef");
});

it("keeps ReassuranceCard CSS free of raw hex, gradients, and !important overrides", async () => {
  const nodeFsSpecifier = ["node", "fs"].join(":");
  const fs = await import(nodeFsSpecifier);
  const processLike = (globalThis as { process?: { cwd(): string } }).process;
  if (!processLike) throw new Error("missing node process");
  const css: string = fs.readFileSync(`${processLike.cwd()}/src/components/room/ReassuranceCard.css`, "utf8");
  expect(css).not.toMatch(/#[0-9a-fA-F]{3,8}\b/u);
  expect(css).not.toMatch(/linear-gradient|radial-gradient/u);
  expect(css).not.toContain("!important");
  expect(css).toContain("min-height: 44px");
});

it("keeps full identifier hidden outside the advanced details section", () => {
  const secret = "secret-full-room-identifier-9999";
  const html = renderToStaticMarkup(
    <ReassuranceCard
      ready
      members={[]}
      groupIdPreview={identifierPreview(secret, "已生成")}
    />,
  );
  expect(html).not.toContain(secret);
  expect(html).toContain("<details");
  expect(html).toContain("高级：完整标识");
});

it("keeps checked timestamp and advanced text on AA text-2 token", async () => {
  const nodeFsSpecifier = ["node", "fs"].join(":");
  const fs = await import(nodeFsSpecifier);
  const processLike = (globalThis as { process?: { cwd(): string } }).process;
  if (!processLike) throw new Error("missing node process");
  const css: string = fs.readFileSync(`${processLike.cwd()}/src/components/room/ReassuranceCard.css`, "utf8");
  expect(css).toMatch(/\.wb-reassurance__checked\s*\{[^}]*color:\s*var\(--text-2\)/u);
  expect(css).toMatch(/\.wb-reassurance__advanced p\s*\{[^}]*color:\s*var\(--text-2\)/u);
  expect(css).toContain(".wb-reassurance__advanced summary:hover");
});
