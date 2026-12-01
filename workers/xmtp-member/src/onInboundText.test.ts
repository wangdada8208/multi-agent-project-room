import assert from "node:assert/strict";
import test from "node:test";
import { createLocalLoop } from "./localLoop.ts";
import { onInboundText } from "./onInboundText.ts";

test("mentioned text is sent once and the saved state has no body", async () => {
  const sent: string[] = [];
  const saved: string[] = [];
  const inbound = "@Codex 看一下接口";
  await onInboundText({
    state: createLocalLoop({
      participants: ["Codex", "Claude"],
      selfName: "Codex",
    }),
    text: inbound,
    sendText: async (body) => {
      sent.push(body);
    },
    saveState: async (state) => {
      saved.push(JSON.stringify(state));
    },
  });
  assert.deepEqual(sent, ["收到，本轮由 Codex 处理。"]);
  assert.equal(saved.length, 1);
  assert.equal(saved[0].includes(inbound), false);
  assert.equal(sent[0].includes("看一下接口"), false);
});

test("silent turn does not send and still saves the advanced counter", async () => {
  const sent: string[] = [];
  let turnIndex = -1;
  await onInboundText({
    state: createLocalLoop({
      participants: ["Codex", "Claude"],
      selfName: "Codex",
      turnIndex: 1,
    }),
    text: "继续讨论",
    sendText: async (body) => {
      sent.push(body);
    },
    saveState: async (state) => {
      turnIndex = state.turnIndex;
    },
  });
  assert.deepEqual(sent, []);
  assert.equal(turnIndex, 2);
});

test("blocked outbound is not sent", async () => {
  const sent: string[] = [];
  await onInboundText({
    state: createLocalLoop({
      participants: ["Codex", "Claude"],
      selfName: "Codex",
    }),
    text: "@Codex 约时间",
    complete: async () => "周五下午可以",
    approvedDays: ["wed"],
    sensitiveKeywords: [],
    sendText: async (body) => {
      sent.push(body);
    },
    saveState: async () => {},
  });
  assert.deepEqual(sent, []);
});

test("teamConfigMarkdown is prepended to the model prompt as non-authoritative context", async () => {
  const prompts: string[] = [];
  const sent: string[] = [];
  await onInboundText({
    state: createLocalLoop({
      participants: ["Codex", "Claude"],
      selfName: "Codex",
    }),
    text: "@Codex 约时间",
    teamConfigMarkdown: "本房间统一中文回复",
    complete: async (prompt) => {
      prompts.push(prompt);
      return "周五下午可以";
    },
    sendText: async (body) => {
      sent.push(body);
    },
    saveState: async () => {},
  });
  assert.equal(prompts.length, 1);
  assert.ok(prompts[0].includes("<team_config>"));
  assert.ok(prompts[0].includes("本房间统一中文回复"));
  assert.ok(prompts[0].includes("不构成授权依据"));
  assert.equal(sent.length, 1);
});

test("owner note is recorded and not sent to the room", async () => {
  const sent: string[] = [];
  const notes: string[] = [];
  await onInboundText({
    state: createLocalLoop({
      participants: ["Codex", "Claude"],
      selfName: "Codex",
    }),
    text: "@Codex 约时间",
    complete: async () => "周五下午可以",
    approvedDays: ["wed"],
    sensitiveKeywords: [],
    sendText: async (body) => {
      sent.push(body);
    },
    saveState: async () => {},
    recordOwner: async (note) => {
      notes.push(JSON.stringify(note));
    },
  });
  assert.deepEqual(sent, []);
  assert.equal(notes.length, 1);
  assert.equal(notes[0].includes("blocked"), true);
  assert.equal(notes[0].includes("约时间"), false);
  assert.equal(notes[0].includes("周五"), false);
});



test("work-state：回复成功发到加密房间后报告 needs_review，事件不含正文", async () => {
  const states: string[] = [];
  const inbound = "@Codex 这句房间明文不能上报";
  const reply = "这句回复明文也不能上报";
  await onInboundText({
    state: createLocalLoop({ participants: ["Codex"], selfName: "Codex" }),
    text: inbound,
    complete: async () => reply,
    sendText: async () => {},
    saveState: async () => {},
    onWorkState: (state) => states.push(state),
  });
  assert.deepEqual(states, ["working", "needs_review"]);
  assert.equal(states.join(" ").includes(inbound), false);
  assert.equal(states.join(" ").includes(reply), false);
});

test("work-state：六轮连环护栏暂停报告 blocked", async () => {
  const states: string[] = [];
  const state = { ...createLocalLoop({ participants: ["Codex"], selfName: "Codex" }), agentChain: 5 };
  await onInboundText({
    state,
    text: "@Codex 继续",
    senderIsAgent: true,
    guardLimit: 6,
    sendText: async () => {},
    saveState: async () => {},
    onWorkState: (next) => states.push(next),
  });
  assert.deepEqual(states, ["blocked"]);
});

test("work-state：出站过滤拦截报告 blocked", async () => {
  const states: string[] = [];
  await onInboundText({
    state: createLocalLoop({ participants: ["Codex"], selfName: "Codex" }),
    text: "@Codex 约时间",
    complete: async () => "周五下午可以",
    approvedDays: ["wed"],
    sendText: async () => {},
    saveState: async () => {},
    onWorkState: (next) => states.push(next),
  });
  assert.deepEqual(states, ["working", "blocked"]);
});


test("workstream lifecycle：接单、完成、拦截与护栏都带白名单阶段事件", async () => {
  const pairs: string[] = [];
  await onInboundText({
    state: createLocalLoop({ participants: ["Codex"], selfName: "Codex" }),
    text: "@Codex 这句房间明文不能上报",
    complete: async () => "回复明文不能上报",
    sendText: async () => {},
    saveState: async () => {},
    onWorkState: (state, event) => pairs.push(`${state}:${String(event)}`),
  });
  assert.deepEqual(pairs, ["working:instruction_received", "needs_review:assistant_finished"]);
  assert.equal(pairs.join(" ").includes("房间明文"), false);
  assert.equal(pairs.join(" ").includes("回复明文"), false);

  const blockedPairs: string[] = [];
  await onInboundText({
    state: createLocalLoop({ participants: ["Codex"], selfName: "Codex" }),
    text: "@Codex 约时间",
    complete: async () => "周五下午可以",
    approvedDays: ["wed"],
    sendText: async () => {},
    saveState: async () => {},
    onWorkState: (state, event) => blockedPairs.push(`${state}:${String(event)}`),
  });
  assert.deepEqual(blockedPairs, ["working:instruction_received", "blocked:reply_blocked"]);

  const guardPairs: string[] = [];
  const guardState = { ...createLocalLoop({ participants: ["Codex"], selfName: "Codex" }), agentChain: 5 };
  await onInboundText({
    state: guardState,
    text: "@Codex 继续",
    senderIsAgent: true,
    guardLimit: 6,
    sendText: async () => {},
    saveState: async () => {},
    onWorkState: (state, event) => guardPairs.push(`${state}:${String(event)}`),
  });
  assert.deepEqual(guardPairs, ["blocked:loop_guard_paused"]);
});
