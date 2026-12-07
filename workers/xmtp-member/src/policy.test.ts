import assert from "node:assert/strict";
import test from "node:test";
import { mkdtemp, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { checkScopeConstraints, loadPolicy, normalizePolicy } from "./policy.ts";

const PEER = "0x70997970c51812dc3a010c7d01b50e0d17dc79c8";
const policy = normalizePolicy({
  allow: { [PEER.toUpperCase().replace("0X", "0x")]: ["calendar.free_busy"] },
  max_range_days: 7,
});
const week = { date_from: "2026-10-05", date_to: "2026-10-09" };

test("a known scope inside the limit passes", () => {
  assert.deepEqual(checkScopeConstraints(policy, { scope: "calendar.free_busy", constraints: week }), { ok: true });
});

test("a follow-up for attendees is out of scope", () => {
  assert.deepEqual(
    checkScopeConstraints(policy, { scope: "calendar.attendees", constraints: week }),
    { ok: false, reason: "out_of_scope" }
  );
});

test("a range longer than max_range_days or reversed is out of scope", () => {
  assert.equal(
    checkScopeConstraints(policy, { scope: "calendar.free_busy", constraints: { date_from: "2026-10-01", date_to: "2026-10-30" } }).ok,
    false
  );
  assert.equal(
    checkScopeConstraints(policy, { scope: "calendar.free_busy", constraints: { date_from: "2026-10-09", date_to: "2026-10-05" } }).ok,
    false
  );
});

test("missing policy file means nobody may ask anything", async () => {
  const dir = await mkdtemp(path.join(os.tmpdir(), "policy-"));
  const loaded = await loadPolicy(path.join(dir, "policy.json"));
  assert.deepEqual(loaded.allow, {});
  const file = path.join(dir, "policy2.json");
  await writeFile(file, JSON.stringify({ allow: { [PEER]: ["calendar.free_busy"] }, max_range_days: 99 }));
  const loaded2 = await loadPolicy(file);
  assert.equal(loaded2.max_range_days, 14);
  assert.deepEqual(loaded2.allow[PEER], ["calendar.free_busy"]);
});

test("task.run scope skips date constraints check", () => {
  const taskPolicy = normalizePolicy({});
  // task.run 不读日期 constraints
  assert.deepEqual(checkScopeConstraints(taskPolicy, { scope: "task.run" } as any), { ok: true });
});

test("email.receipt validates query length and date span", () => {
  const emailPolicy = normalizePolicy({ max_range_days: 7 });

  // 合法请求通过
  assert.deepEqual(
    checkScopeConstraints(emailPolicy, {
      scope: "email.receipt",
      constraints: { query: "from:12306", date_from: "2026-10-05", date_to: "2026-10-09" } as any,
    }),
    { ok: true }
  );

  // query 超过 200 字符失败
  assert.equal(
    checkScopeConstraints(emailPolicy, {
      scope: "email.receipt",
      constraints: { query: "a".repeat(201), date_from: "2026-10-05", date_to: "2026-10-09" } as any,
    }).ok,
    false
  );

  // 跨度超过 max_range_days 失败
  assert.equal(
    checkScopeConstraints(emailPolicy, {
      scope: "email.receipt",
      constraints: { query: "from:12306", date_from: "2026-10-01", date_to: "2026-10-30" } as any,
    }).ok,
    false
  );
});

test("non-existent calendar dates fail closed instead of being normalized by Date.parse", () => {
  assert.equal(
    checkScopeConstraints(policy, {
      scope: "calendar.free_busy",
      constraints: { date_from: "2026-02-30", date_to: "2026-03-02" },
    }).ok,
    false,
  );
});
