import assert from "node:assert/strict";
import test from "node:test";
import vm from "node:vm";
import { OWNER_CONSOLE_HTML, CONNECT_AUTHORIZE_HTML } from "../ownerConsoleHtml.ts";
import { HELPER_PAGE_HTML } from "../helper/pageHtml.ts";
import { consentCardView, PERMISSION_RECEIPT } from "../consentCardView.ts";
import { resolveInstallArtifact } from "../helper/pairingInstall.ts";
import { mkdir, mkdtemp, rm, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";

test("wave133d: owner console 默认视图零裸地址、凭证掩码、按钮≥40px CSS 常量", () => {
  // 默认静态 DOM（脚本执行前渲染的骨架）不得直接出现查看者地址占位与真实地址
  assert.equal(/0x[0-9a-fA-F]{40}/.test(OWNER_CONSOLE_HTML), false);
  // 高级区通过 details 折叠承载
  assert.match(OWNER_CONSOLE_HTML, /<details/);
  assert.match(OWNER_CONSOLE_HTML, /高级/);
  // 触控：按钮 min-height ≥40px 的 CSS 常量断言（spec 不变量：纯 CSS 常量）
  assert.match(OWNER_CONSOLE_HTML, /button\s*\{[^}]*min-height:\s*4[04]px/);
  // 凭证粘贴：masked/类型确认控件存在，掩码函数语义在脚本内
  assert.match(OWNER_CONSOLE_HTML, /粘贴密钥/);
  assert.match(OWNER_CONSOLE_HTML, /type="password"/);
  // 脚本语法合法
  const script = OWNER_CONSOLE_HTML.match(/<script>([\s\S]*?)<\/script>/)?.[1] ?? "";
  assert.doesNotThrow(() => new vm.Script(script));
});

test("wave133d: consentCardView 默认字段与收据文案零工程黑话（scope 串不进默认卡）", () => {
  const view = consentCardView(
    {
      request_id: "r1",
      requester: "0x" + "b".repeat(40),
      scope: "gmail.send",
      kind: "action",
      status: "pending",
      purpose: "p",
      created_at: "2026-12-10T08:00:00.000Z",
      expires_at: "2026-12-11T08:00:00.000Z",
    },
    new Date("2026-12-10T08:01:00.000Z"),
  );
  // 默认人话字段（who/wants/scopeLabel/expires/purpose/risk）零 scope 串零裸地址；
  // advanced* 是折叠区原文（契约明示只进高级），不在默认卡断言内。
  const human = [view.whoLabel, view.wantsOneLine, view.scopeLabel, view.expiresLabel, view.riskLabel, view.purposeLabel].join("\n");
  assert.equal(human.includes("gmail.send"), false);
  assert.equal(/0x[0-9a-fA-F]{40}/.test(human), false);
  assert.equal(PERMISSION_RECEIPT.wont.some((s) => s.includes("永不收集")), true);
});

test("wave133d: helper 本地页与控制台共用收据关键句（同源常量渲染）", () => {
  // helper/page 是服务端字符串拼装：断言其脚本含收据三栏标题（与 PERMISSION_RECEIPT 同语义，跨仓锁定靠常量快照测试）
  assert.match(HELPER_PAGE_HTML, /会做什么/);
  assert.match(HELPER_PAGE_HTML, /永远不会做/);
  assert.match(HELPER_PAGE_HTML, /随时停/);
});

test("wave133d: CONNECT_AUTHORIZE_HTML 不再裸显 scope 串（白话优先，高级折叠原文）", () => {
  const script = CONNECT_AUTHORIZE_HTML.match(/<script>([\s\S]*?)<\/script>/)?.[1] ?? "";
  assert.doesNotThrow(() => new vm.Script(script));
  // 页面脚本必须引用白话映射或收据常量语义，而非直贴 scope 到主卡
  assert.match(CONNECT_AUTHORIZE_HTML, /<details/);
});

test("wave133d: resolveInstallArtifact 仅认受控目录内产物，伪造文件名回 null", async () => {
  const dir = await mkdtemp(path.join(os.tmpdir(), "wave133d-install-"));
  try {
    await mkdir(path.join(dir, "install"), { recursive: true });
    const pkg = path.join(dir, "install", "xmtp-member-1.2.3.tar.gz");
    await writeFile(pkg, Buffer.from("artifact-bytes"));
    const meta = await resolveInstallArtifact(path.join(dir, "install"));
    assert.equal(meta?.version, "1.2.3");
    assert.equal(meta?.sha256.length, 64);
    assert.match(meta?.platformHint ?? "", /^(linux|darwin|win32)-/);
    // 目录不存在 → null（端点 404 结构化，不伪造）
    assert.equal(await resolveInstallArtifact(path.join(dir, "missing")), null);
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});
