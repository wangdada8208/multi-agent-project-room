import assert from "node:assert/strict";
import test from "node:test";
import {
  consentCardView,
  maskSecretValue,
  PERMISSION_RECEIPT,
  receiptView,
  type ConsentLikeRecord,
} from "./consentCardView.ts";

const ADDR = "0x70997970c51812dc3a010c7d01b50e0d17dc79c8";

function record(over: Partial<ConsentLikeRecord> = {}): ConsentLikeRecord {
  return {
    request_id: "req-1",
    requester: ADDR,
    scope: "gmail.send",
    kind: "action",
    status: "pending",
    purpose: "代发周报",
    created_at: "2026-12-10T08:00:00.000Z",
    expires_at: "2026-12-11T08:00:00.000Z",
    ...over,
  };
}

test("consentCardView：已知 scope 翻译成人话，默认字段不含 scope 串与裸地址", () => {
  const view = consentCardView(record(), new Date("2026-12-10T08:05:00.000Z"));
  assert.equal(view.wantsOneLine, "想代你发出一封邮件");
  assert.equal(view.scopeLabel, "只发这一封邮件，内容以请示卡为准");
  assert.match(view.whoLabel, /一位助手/);
  assert.doesNotMatch(view.whoLabel, /0x[0-9a-fA-F]{40}/);
  assert.equal(view.wantsOneLine.includes("gmail.send"), false);
  assert.equal(view.scopeLabel.includes("gmail"), false);
  assert.equal(view.canRevoke, false);
  assert.equal(view.advancedScope, "gmail.send");
});

test("consentCardView：calendar.free_busy 与 task.run 的白话映射", () => {
  const cal = consentCardView(
    record({ scope: "calendar.free_busy", kind: "data" }),
    new Date("2026-12-10T08:05:00.000Z"),
  );
  assert.equal(cal.wantsOneLine, "想看看你哪段时间有空（只看忙/闲，不看内容）");
  assert.equal(cal.scopeLabel, "只看忙闲，不看日程标题和备注");
  const task = consentCardView(
    record({ scope: "task.run", kind: "data" }),
    new Date("2026-12-10T08:05:00.000Z"),
  );
  assert.equal(task.wantsOneLine, "想领一个房间里交办的任务来做");
});

test("consentCardView：未知 scope 诚实降级，原文只进高级字段", () => {
  const view = consentCardView(
    record({ scope: "bank.transfer", purpose: "unknown-scope-purpose" }),
    new Date("2026-12-10T08:05:00.000Z"),
  );
  assert.equal(view.wantsOneLine, "想做几件你还没见过的事，需要你先看清再决定");
  assert.equal(view.scopeLabel, "以及几件你还没见过的事，细节在「高级」里");
  assert.equal(view.advancedScope, "bank.transfer");
  assert.equal(JSON.stringify({ ...view, advancedScope: undefined }).includes("bank.transfer"), false);
});

test("consentCardView：到期人话化（只用这一次 / 分钟 / 小时 / 已过期）", () => {
  const now = new Date("2026-12-10T08:00:00.000Z");
  assert.equal(consentCardView(record({ expires_at: "2026-12-10T08:00:30.000Z" }), now).expiresLabel, "只用这一次");
  assert.match(consentCardView(record({ expires_at: "2026-12-10T08:05:00.000Z" }), now).expiresLabel, /5 分钟内/);
  assert.match(consentCardView(record({ expires_at: "2026-12-10T10:00:00.000Z" }), now).expiresLabel, /2 小时内/);
  assert.equal(consentCardView(record({ expires_at: "2026-12-09T08:00:00.000Z" }), now).expiresLabel, "已经过期了");
});

test("consentCardView：已批准未执行可收回；终态与执行中不可收回", () => {
  const now = new Date("2026-12-10T08:05:00.000Z");
  assert.equal(consentCardView(record({ status: "approved" }), now).canRevoke, true);
  assert.equal(consentCardView(record({ status: "executing" }), now).canRevoke, false);
  assert.equal(consentCardView(record({ status: "completed" }), now).canRevoke, false);
  assert.equal(consentCardView(record({ status: "denied" }), now).canRevoke, false);
});

test("consentCardView：风险三档同源词表，高风险卡无批量允许入口标记", () => {
  const now = new Date("2026-12-10T08:05:00.000Z");
  const low = consentCardView(record({ scope: "calendar.free_busy", kind: "data" }), now);
  assert.equal(low.riskLevel, "low");
  assert.equal(low.riskLabel, "只看不改，风险低");
  const mid = consentCardView(record({ scope: "task.run", kind: "data" }), now);
  assert.equal(mid.riskLevel, "medium");
  const high = consentCardView(record(), now);
  assert.equal(high.riskLevel, "high");
  assert.equal(high.riskLabel, "会对外发出内容，需要你逐条确认");
  assert.equal(high.allowBulk, false);
});

test("consentCardView：触发器来源在 whoLabel 里说人话且不泄露触发器 id", () => {
  const view = consentCardView(
    record({ source: "trigger", rule_hit: "house:gmail.send=ask" }),
    new Date("2026-12-10T08:05:00.000Z"),
  );
  assert.match(view.whoLabel, /你设的自动提醒/);
  assert.equal(view.whoLabel.includes("house:"), false);
  assert.equal(view.whoLabel.includes("gmail.send"), false);
});

test("receiptView：三栏只写代码可验证项，「永远不会做」每条有实现绑定常量", () => {
  const view = receiptView();
  assert.deepEqual(view, PERMISSION_RECEIPT);
  assert.equal(view.will.length >= 3, true);
  assert.equal(view.wont.length >= 3, true);
  assert.equal(view.stop.length >= 2, true);
  for (const line of view.will) assert.equal(view.implementationBindings.includes(line), true, line);
  // 无界承诺黑名单：一句「永不收集」只能出现在「永远不会做」栏（与实现项绑定），不能在其它栏裸奔。
  const elsewhere = [...view.will, ...view.stop].join("\n");
  assert.equal(elsewhere.includes("永不收集"), false);
  assert.equal(view.wont.some((line) => line.includes("永不收集")), true);
});

test("PERMISSION_RECEIPT：快照锁定关键句（跨仓双测锚点）", () => {
  assert.deepEqual(PERMISSION_RECEIPT.will, [
    "只在你这台电脑上运行，不把你的内容发到别处中转",
    "只连接你批准过的房间",
    "每次对外动手前都会先问你一句",
  ]);
  assert.deepEqual(PERMISSION_RECEIPT.wont, [
    "永远不会把消息正文交出去——加密在本机完成，服务器收不到正文",
    "永不收集你的账号密码之外的东西；需要凭据时只存在你这台电脑上",
    "不会在你没点头时自己发邮件或办事",
  ]);
  assert.deepEqual(PERMISSION_RECEIPT.stop, [
    "随时收回已批准、还没执行的事",
    "一键暂停全部助手，暂停期间一个都不跑",
  ]);
});

test("maskSecretValue：掩码后不含原文", () => {
  const secret = "access-token-value-123456";
  const masked = maskSecretValue(secret);
  assert.equal(masked.includes(secret), false);
  assert.equal(masked.includes("123456"), false);
});
