import assert from "node:assert/strict";
import { mkdtemp, rm } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { ConsentQueue } from "./consentQueue.ts";
import type { TaskEnvelope } from "./envelope.ts";
import { handleEnvelope, type HandleEnvelopeDeps } from "./handleEnvelope.ts";
import { normalizePolicy } from "./policy.ts";
import { RoomInbox } from "./roomInbox.ts";

const A = "0x1111111111111111111111111111111111111111";
const B = "0x2222222222222222222222222222222222222222";

test("inbound task execution is durable-deduplicated by request_id across restart", async (t) => {
  const dir = await mkdtemp(path.join(os.tmpdir(), "task-dedupe-"));
  t.after(() => rm(dir, { recursive: true, force: true }));
  let inbox = await RoomInbox.open(path.join(dir, "room-inbox.json"));
  let executions = 0;
  const deps: HandleEnvelopeDeps = {
    selfAddress: B,
    policy: normalizePolicy({ allow: { [A]: ["task.run"] } }),
    queue: new ConsentQueue(path.join(dir, "consents.json")),
    completeModel: async () => { executions++; return "done"; },
    send: async () => {},
    appendLedger: async () => {},
    storeDisclosure: async () => true,
    claimInboundTask: (task) => inbox.claim(`inbound-task:${task.request_id}`),
    now: () => new Date("2026-11-22T00:00:00Z"),
  };
  const task: TaskEnvelope = {
    kind: "task", request_id: "task-crash-boundary", to: B,
    goal: "summarize", acceptance: ["one result"], round: 1,
  };
  assert.equal(await handleEnvelope({ envelope: task, sender: A, conversationId: "g1" }, deps), "task_executed");
  inbox = await RoomInbox.open(path.join(dir, "room-inbox.json"));
  assert.equal(await handleEnvelope({ envelope: task, sender: A, conversationId: "g1" }, deps), "duplicate");
  assert.equal(executions, 1);
});
