import assert from "node:assert/strict";
import { link, mkdir, readdir, readFile, stat, symlink, writeFile } from "node:fs/promises";
import path from "node:path";
import { PassThrough } from "node:stream";
import test from "node:test";
import * as fc from "fast-check";
import { AccountStore, readAccountCredentials, removeCredentialFile } from "../accounts.ts";
import { buildSafeActivityEvent, HUB_POSTGRES_INTEGER_MAX, isSignedLedgerCheckpoint, signLedgerCheckpoint, verifyLedgerCheckpoint } from "../activity.ts";
import { appendJsonLineBounded } from "../boundedJsonl.ts";
import { parseBridgeArgs, readOutboxTextBounded, runBridge } from "../bot-bridge.ts";
import { freeBusy, loadCalendar } from "../calendar.ts";
import { resendReceipt, type ConsentActionDeps } from "../consentActions.ts";
import { ConsentQueue, MAX_QUEUE_ITEMS, type ConsentStatus, type PendingConsent } from "../consentQueue.ts";
import { decodeEnvelope } from "../envelope.ts";
import { hashPayload, verifyActionResultSignature } from "../grant.ts";
import { OutboxRetryPolicy } from "../outboxRetry.ts";
import { PointerBeaconReducer } from "../pointerBeacon.ts";
import { appendStateFileNoFollow, writeJsonSecure } from "../secureFile.ts";
import {
  flushMicrotasks,
  propertySeed,
  signedActionReceiptOutbox,
  TEST_OWNER_ADDRESS,
  TEST_OWNER_KEY,
  unicodeText,
  withTmp,
} from "./propertyTestUtils.ts";

const SEED = 178000;
const REQUESTER = "0x1111111111111111111111111111111111111111";
const FIXED_CREATED = "2026-12-01T00:00:00.000Z";
const FIXED_EXPIRY = "2026-12-02T00:00:00.000Z";

function consentInput(requestId: string) {
  return {
    request_id: requestId,
    requester: REQUESTER,
    conversation_id: "conversation-178d",
    scope: "calendar.free_busy",
    purpose: "wave178d boundary",
    constraints: { date_from: "2026-12-01", date_to: "2026-12-02" },
    created_at: FIXED_CREATED,
  };
}

function persistedConsent(requestId: string, status: ConsentStatus = "completed"): PendingConsent {
  return {
    ...consentInput(requestId),
    status,
    kind: "data",
    expires_at: FIXED_EXPIRY,
  };
}

async function queueFromRows(dir: string, rows: PendingConsent[]): Promise<ConsentQueue> {
  const file = path.join(dir, "consents.json");
  await writeJsonSecure(file, rows);
  const queue = new ConsentQueue(file);
  await queue.load();
  return queue;
}

async function actionReceiptQueue(dir: string, input: {
  requestId?: string;
  outbox?: string;
  resultStatus?: "executed" | "failed" | "uncertain";
  builtAt?: Date;
  requester?: string;
} = {}): Promise<{ queue: ConsentQueue; item: PendingConsent; outbox: string }> {
  const requestId = input.requestId ?? "req-178d-receipt";
  const builtAt = input.builtAt ?? new Date(FIXED_CREATED);
  const requester = input.requester ?? REQUESTER;
  const params = {};
  const outbox = input.outbox ?? await signedActionReceiptOutbox({
    requestId,
    requester,
    params,
    now: builtAt,
    status: input.resultStatus ?? "executed",
    summary: "wave178d receipt",
  });
  const item: PendingConsent = {
    ...consentInput(requestId),
    requester,
    scope: "gmail.send",
    constraints: { date_from: "", date_to: "" },
    status: "awaiting_receipt",
    kind: "action",
    params,
    params_hash: hashPayload(params),
    expires_at: FIXED_EXPIRY,
    outbox,
    outbox_at: builtAt.toISOString(),
    resend_count: 0,
    result_status: input.resultStatus ?? "executed",
    result_summary: "wave178d receipt",
  };
  const file = path.join(dir, "consents.json");
  await writeJsonSecure(file, [item]);
  const queue = new ConsentQueue(file);
  await queue.load();
  return { queue, item, outbox };
}

function receiptDeps(queue: ConsentQueue, sends: string[], now = "2026-12-01T00:01:00.000Z"): ConsentActionDeps {
  return {
    selfAddress: TEST_OWNER_ADDRESS,
    privateKey: TEST_OWNER_KEY,
    queue,
    send: async (_conversationId, text) => {
      sends.push(text);
    },
    appendLedger: async () => {},
    now: () => new Date(now),
  };
}

async function writeCredential(file: string, token = "wave178d-token"): Promise<void> {
  await mkdir(path.dirname(file), { recursive: true, mode: 0o700 });
  await writeFile(file, JSON.stringify({ access_token: token }), { mode: 0o600 });
}

// 1. A symlinked credential root must fail closed even when its target is a valid private directory.
test("wave178d boundary: account credentials reject a symlinked credential root", async () => {
  await fc.assert(
    fc.asyncProperty(unicodeText(4, 16), async (token) => {
      await withTmp("wave178d-cred-root-", async (dir) => {
        const real = path.join(dir, "real-credentials");
        const linked = path.join(dir, "credentials");
        await writeCredential(path.join(real, "google.json"), token);
        await symlink(real, linked, "dir");
        await assert.rejects(readAccountCredentials(linked, "google.json"), /cred_symlinked_root/);
      });
    }),
    { seed: propertySeed(SEED + 1), numRuns: 6 },
  );
});

// 2. Cleanup must not follow that symlink and delete the target file either.
test("wave178d boundary: credential cleanup never deletes through a symlinked root", async () => {
  await withTmp("wave178d-cred-clean-", async (dir) => {
    const real = path.join(dir, "real-credentials");
    const linked = path.join(dir, "credentials");
    const credential = path.join(real, "gmail.json");
    await writeCredential(credential, "must-survive");
    await symlink(real, linked, "dir");
    await removeCredentialFile(linked, "gmail.json");
    assert.equal(JSON.parse(await readFile(credential, "utf8")).access_token, "must-survive");
  });
});

// 3. Extra keys in accounts.json are scrubbed from memory and atomically removed from disk.
test("wave178d property: account load durably scrubs non-whitelist secret metadata", async () => {
  await fc.assert(
    fc.asyncProperty(unicodeText(8, 32), async (secret) => {
      await withTmp("wave178d-account-scrub-", async (dir) => {
        const file = path.join(dir, "accounts.json");
        const row = {
          id: "work-mail",
          service: "gmail",
          label: "work",
          cred_path: "gmail.json",
          access_token: secret,
        };
        await writeJsonSecure(file, [row]);
        const store = new AccountStore(file);
        await store.load();
        assert.deepEqual(store.list(), [{ id: "work-mail", service: "gmail", label: "work", cred_path: "gmail.json" }]);
        const rewritten = await readFile(file, "utf8");
        assert.equal(rewritten.includes(secret), false);
        assert.equal(rewritten.includes("access_token"), false);
      });
    }),
    { seed: propertySeed(SEED + 3), numRuns: 8 },
  );
});

// 4. The scrub rewrite keeps the metadata file private and preserves every valid row.
test("wave178d boundary: account metadata scrub rewrite stays private and complete", async () => {
  await withTmp("wave178d-account-scrub-mode-", async (dir) => {
    const file = path.join(dir, "accounts.json");
    const rows = [0, 1].map((index) => ({
      id: `acct-${index}`,
      service: index === 0 ? "gmail" : "google_calendar",
      label: `account ${index}`,
      cred_path: `cred-${index}.json`,
      unexpected: `secret-${index}`,
    }));
    await writeJsonSecure(file, rows);
    const store = new AccountStore(file);
    await store.load();
    assert.equal(store.list().length, 2);
    assert.equal((await stat(file)).mode & 0o777, 0o600);
    for (const row of store.list()) assert.deepEqual(Object.keys(row).sort(), ["cred_path", "id", "label", "service"]);
  });
});

// 5. Credential reads stay pinned to one unshared inode.
test("wave178d boundary: account credential hard links stay rejected", async () => {
  await withTmp("wave178d-cred-hardlink-", async (dir) => {
    const credDir = path.join(dir, "credentials");
    const credential = path.join(credDir, "gmail.json");
    await writeCredential(credential);
    await link(credential, path.join(dir, "alias.json"));
    await assert.rejects(readAccountCredentials(credDir, "gmail.json"), /cred_hardlink/);
  });
});

// 6. load() is part of the same serial mutation chain as add(); a slow disk load cannot erase a newer add.
test("wave178d property: consent load cannot overwrite a concurrent serialized add", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 0, max: 20 }), async (offset) => {
      await withTmp("wave178d-consent-load-race-", async (dir) => {
        const queue = await queueFromRows(dir, [persistedConsent("old-row")]);
        const file = path.join(dir, "consents.json");
        const racing = new ConsentQueue(file);
        const loading = racing.load();
        if (offset % 2 === 1) await flushMicrotasks(1);
        const added = racing.add({ ...consentInput(`new-row-${offset}`), kind: "data" });
        assert.equal(await added, "added");
        await loading;
        assert.equal(racing.get(`new-row-${offset}`)?.request_id, `new-row-${offset}`);
        assert.ok(racing.list().some((item) => item.request_id === "old-row"));
      });
    }),
    { seed: propertySeed(SEED + 6), numRuns: 8 },
  );
});

// 7. An invalid clock must not leave claim() half-mutated when persistence never ran.
test("wave178d boundary: invalid claim clock leaves consent state unchanged", async () => {
  await withTmp("wave178d-claim-clock-", async (dir) => {
    const queue = await queueFromRows(dir, [persistedConsent("clock-claim", "pending")]);
    await assert.rejects(queue.claim("clock-claim", "approved", new Date(Number.NaN)));
    assert.equal(queue.get("clock-claim")?.status, "pending");
    assert.equal(queue.get("clock-claim")?.decided_at, undefined);
  });
});

// 8. The same clock guard covers transition() receipt patches.
test("wave178d boundary: invalid transition clock leaves receipt state unchanged", async () => {
  await withTmp("wave178d-transition-clock-", async (dir) => {
    const queue = await queueFromRows(dir, [persistedConsent("clock-transition", "approved")]);
    await assert.rejects(queue.transition("clock-transition", "awaiting_receipt", new Date(Number.NaN), {
      outbox: "MAPR1 fixed",
      outbox_at: FIXED_CREATED,
    }));
    const row = queue.get("clock-transition");
    assert.equal(row?.status, "approved");
    assert.equal(row?.outbox, undefined);
  });
});

// 9. Group revocation sweeps also validate their clock before changing any rows.
test("wave178d boundary: invalid revocation clock leaves pending rows unchanged", async () => {
  await withTmp("wave178d-deny-clock-", async (dir) => {
    const queue = await queueFromRows(dir, [persistedConsent("clock-deny", "pending")]);
    await assert.rejects(queue.denyAllPendingForRequester(REQUESTER, "conversation-178d", new Date(Number.NaN)));
    assert.equal(queue.get("clock-deny")?.status, "pending");
  });
});

// 9b. uncertain receipt patches use the same atomic clock boundary as status transitions.
test("wave178d boundary: invalid uncertain patch clock leaves receipt state unchanged", async () => {
  await withTmp("wave178d-patch-clock-", async (dir) => {
    const queue = await queueFromRows(dir, [persistedConsent("clock-patch", "uncertain")]);
    await assert.rejects(queue.patchUncertainReceipt("clock-patch", { resend_count: 1 }, new Date(Number.NaN)));
    const row = queue.get("clock-patch");
    assert.equal(row?.resend_count, undefined);
    assert.equal(row?.receipt_retry_at, undefined);
  });
});

// 10. Params must be exact JSON data, not merely JSON.stringify-able host objects.
test("wave178d property: consent params reject host objects type confusion and lossy JSON values", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom("function", "date", "nan", "undefined", "hole", "class"),
      async (mutation) => {
        await withTmp("wave178d-params-type-", async (dir) => {
          const queue = await queueFromRows(dir, []);
          const params: Record<string, unknown> = {};
          if (mutation === "function") params.value = () => "host";
          if (mutation === "date") params.value = new Date(FIXED_CREATED);
          if (mutation === "nan") params.value = Number.NaN;
          if (mutation === "undefined") params.value = undefined;
          if (mutation === "hole") {
            const hole: unknown[] = [];
            hole.length = 2;
            params.value = hole;
          }
          if (mutation === "class") params.value = new (class Fixed { x = 1; })();
          await assert.rejects(
            queue.add({ ...consentInput(`bad-${mutation}`), kind: "action", params }),
            /invalid_consent_item/,
          );
          assert.equal(queue.list().length, 0);
        });
      },
    ),
    { seed: propertySeed(SEED + 10), numRuns: 12 },
  );
});

// 11. Rejection happens before terminal eviction, so a bad add cannot silently drop history.
test("wave178d boundary: invalid consent params do not evict terminal history", async () => {
  await withTmp("wave178d-params-evict-", async (dir) => {
    const rows = Array.from({ length: MAX_QUEUE_ITEMS }, (_, index) => persistedConsent(`terminal-${index}`, "completed"));
    const queue = await queueFromRows(dir, rows);
    await assert.rejects(
      queue.add({ ...consentInput("bad-function"), kind: "action", params: { invoke: () => "x" } }),
      /invalid_consent_item/,
    );
    assert.equal(queue.list().length, MAX_QUEUE_ITEMS);
    assert.ok(queue.get("terminal-0"));
  });
});

// 12. Plain JSON params continue to round-trip byte-for-byte through memory and disk.
test("wave178d property: exact JSON consent params survive add and reload", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.record({
        flag: fc.boolean(),
        count: fc.integer({ min: -100, max: 100 }),
        note: unicodeText(0, 24),
        nested: fc.record({ labels: fc.array(unicodeText(0, 8), { maxLength: 3 }) }),
      }),
      async (params) => {
        await withTmp("wave178d-params-roundtrip-", async (dir) => {
          const queue = await queueFromRows(dir, []);
          const expected = JSON.parse(JSON.stringify(params));
          assert.equal(await queue.add({ ...consentInput("json-good"), kind: "action", params }), "added");
          assert.deepEqual(queue.get("json-good")?.params, expected);
          const reloaded = new ConsentQueue(path.join(dir, "consents.json"));
          await reloaded.load();
          assert.deepEqual(reloaded.get("json-good")?.params, expected);
        });
      },
    ),
    { seed: propertySeed(SEED + 12), numRuns: 8 },
  );
});

async function fixedCheckpoint() {
  return signLedgerCheckpoint({
    room_id: "room-178d",
    stream_id: "stream-178d",
    head_seq: 1,
    head_hash: "0".repeat(64),
    entry_count: 1,
    now: new Date(FIXED_CREATED),
  }, TEST_OWNER_KEY);
}

// 13. A checkpoint with even one unmodeled key is not a Hub checkpoint, even if the signed core is valid.
test("wave178d property: signed ledger checkpoints reject extra keys", async () => {
  await fc.assert(
    fc.asyncProperty(unicodeText(1, 12), async (extra) => {
      const checkpoint = await fixedCheckpoint();
      assert.equal(isSignedLedgerCheckpoint({ ...checkpoint, extra }), false);
      assert.deepEqual(await verifyLedgerCheckpoint({ ...checkpoint, extra }, TEST_OWNER_ADDRESS), { ok: false, reason: "malformed" });
    }),
    { seed: propertySeed(SEED + 13), numRuns: 6 },
  );
});

// 14. The exact closed checkpoint shape still verifies for the correct signer.
test("wave178d boundary: exact signed ledger checkpoint verifies", async () => {
  const checkpoint = await fixedCheckpoint();
  assert.equal(isSignedLedgerCheckpoint(checkpoint), true);
  assert.deepEqual(await verifyLedgerCheckpoint(checkpoint, TEST_OWNER_ADDRESS), { ok: true, signer: TEST_OWNER_ADDRESS });
});

// 15. Sequence and count are closed PostgreSQL integers at both edges.
test("wave178d property: checkpoint integers are closed at the PostgreSQL boundary", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom(-1, 0, 1.5, HUB_POSTGRES_INTEGER_MAX, HUB_POSTGRES_INTEGER_MAX + 1),
      async (value) => {
        const checkpoint = await fixedCheckpoint();
        const candidate = { ...checkpoint, head_seq: value, entry_count: value };
        assert.equal(isSignedLedgerCheckpoint(candidate), Number.isInteger(value) && value >= 0 && value <= HUB_POSTGRES_INTEGER_MAX);
      },
    ),
    { seed: propertySeed(SEED + 15), numRuns: 10 },
  );
});

// 16. Hub activity metadata redlines stay closed for body-like keys.
test("wave178d property: activity events reject forbidden payload-bearing keys", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom("payload", "content", "params", "subject", "body", "recipients"), async (key) => {
      assert.throws(() => buildSafeActivityEvent({
        room_id: "room-178d",
        actor_kind: "agent",
        actor_id: "seat-178d",
        kind: "request_sent",
        status: "ok",
        now: new Date(FIXED_CREATED),
        [key]: "redline",
      } as any), /forbidden/);
    }),
    { seed: propertySeed(SEED + 16), numRuns: 12 },
  );
});

// 17. Runtime type confusion at the reducer boundary is invalid input, never a thrown TypeError.
test("wave178d property: pointer reducer rejects host type confusion without throwing", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom("null-input", "null-sender", "null-beacon", "array-beacon", "number-sender"), async (mutation) => {
      const reducer = new PointerBeaconReducer();
      const beacon = { kind: "reaction", message_id: "msg-1", glyph: "👍", conv_seq: 1 };
      let input: any = { sender: TEST_OWNER_ADDRESS, beacon };
      if (mutation === "null-input") input = null;
      if (mutation === "null-sender") input = { sender: null, beacon };
      if (mutation === "null-beacon") input = { sender: TEST_OWNER_ADDRESS, beacon: null };
      if (mutation === "array-beacon") input = { sender: TEST_OWNER_ADDRESS, beacon: [] };
      if (mutation === "number-sender") input = { sender: 7, beacon };
      assert.equal(reducer.apply(input), "invalid");
    }),
    { seed: propertySeed(SEED + 17), numRuns: 10 },
  );
});

// 18. Per-sender conv_seq replay semantics stay exact: duplicate short, conflict dropped, stale dropped.
test("wave178d boundary: pointer conv_seq duplicate conflict and stale outcomes stay exact", async () => {
  const reducer = new PointerBeaconReducer();
  const sender = TEST_OWNER_ADDRESS;
  const first = { kind: "reaction" as const, message_id: "msg-1", glyph: "👍" as const, conv_seq: 7 };
  assert.equal(reducer.apply({ sender, beacon: first }), "applied");
  assert.equal(reducer.apply({ sender, beacon: first }), "duplicate");
  assert.equal(reducer.apply({ sender, beacon: { ...first, glyph: "❤️" } }), "conflict");
  assert.equal(reducer.apply({ sender, beacon: { ...first, conv_seq: 6 } }), "stale");
  assert.equal(reducer.apply({ sender, beacon: { ...first, conv_seq: 8, glyph: "👀" } }), "applied");
});

// 19. Reaction storage remains bounded at the fixed message cap.
test("wave178d property: pointer reaction storage evicts beyond the message cap", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 512, max: 520 }), async (messageCount) => {
      const reducer = new PointerBeaconReducer();
      for (let index = 0; index < messageCount; index += 1) {
        assert.equal(reducer.apply({
          sender: TEST_OWNER_ADDRESS,
          beacon: { kind: "reaction", message_id: `msg-${index}`, glyph: "👍", conv_seq: index + 1 },
        }), "applied");
      }
      assert.equal(reducer.snapshot().reactions.length, 512);
      assert.equal(reducer.reactionsFor("msg-0").length, messageCount > 512 ? 0 : 1);
    }),
    { seed: propertySeed(SEED + 19), numRuns: 4 },
  );
});

// 20. The append fd itself refuses shared-inode state files.
test("wave178d boundary: secure append rejects a hard-linked state file without writing", async () => {
  await withTmp("wave178d-append-hardlink-", async (dir) => {
    const file = path.join(dir, "state.jsonl");
    await writeFile(file, '{"a":1}\n', { mode: 0o600 });
    await link(file, path.join(dir, "state-alias.jsonl"));
    await assert.rejects(appendStateFileNoFollow(file, '{"b":2}\n'), /hardlink/);
    assert.equal(await readFile(file, "utf8"), '{"a":1}\n');
  });
});

// 21. JSONL detects that alias before compaction can silently sever the hard link.
test("wave178d boundary: bounded JSONL rejects hard links before compaction", async () => {
  await withTmp("wave178d-jsonl-hardlink-", async (dir) => {
    const file = path.join(dir, "events.jsonl");
    const first = { a: 1 };
    const firstBytes = Buffer.byteLength(`${JSON.stringify(first)}\n`, "utf8");
    const options = { maxLines: 1, maxBytes: firstBytes };
    await appendJsonLineBounded(file, first, options);
    const alias = path.join(dir, "events-alias.jsonl");
    await link(file, alias);
    await assert.rejects(appendJsonLineBounded(file, { b: 2 }, options), /unsafe_bounded_jsonl_file/);
    assert.equal(await readFile(file, "utf8"), `${JSON.stringify(first)}\n`);
    assert.equal(await readFile(alias, "utf8"), `${JSON.stringify(first)}\n`);
  });
});

// 22. A crash-truncated final line is discarded on the next write while complete rows survive.
test("wave178d property: bounded JSONL recovers a truncated final line on rewrite", async () => {
  await fc.assert(
    fc.asyncProperty(unicodeText(1, 12), async (suffix) => {
      await withTmp("wave178d-jsonl-truncated-", async (dir) => {
        const file = path.join(dir, "events.jsonl");
        await writeFile(file, `{"a":1}\n{"bad":"${suffix}`, { mode: 0o600 });
        await appendJsonLineBounded(file, { b: 2 }, { maxLines: 10, maxBytes: 1024 });
        const lines = (await readFile(file, "utf8")).trim().split("\n").map((line) => JSON.parse(line));
        assert.deepEqual(lines, [{ a: 1 }, { b: 2 }]);
      });
    }),
    { seed: propertySeed(SEED + 22), numRuns: 6 },
  );
});

// 23. Invalid UTF-8 in a complete line is corruption, not a recoverable partial tail.
test("wave178d boundary: bounded JSONL rejects invalid UTF-8 in complete lines", async () => {
  await withTmp("wave178d-jsonl-utf8-", async (dir) => {
    const file = path.join(dir, "events.jsonl");
    await writeFile(file, Buffer.concat([Buffer.from('{"a":1}\n'), Buffer.from([0xff, 0x0a])]), { mode: 0o600 });
    await assert.rejects(appendJsonLineBounded(file, { b: 2 }), /invalid UTF-8/);
  });
});

// 24. Per-path write serialization makes concurrent append invocation order observable on disk.
test("wave178d property: concurrent JSONL appends preserve invocation order", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 4, max: 10 }), async (count) => {
      await withTmp("wave178d-jsonl-order-", async (dir) => {
        const file = path.join(dir, "events.jsonl");
        const values = Array.from({ length: count }, (_, index) => ({ index }));
        await Promise.all(values.map((value) => appendJsonLineBounded(file, value, { maxLines: 100, maxBytes: 4096 })));
        const lines = (await readFile(file, "utf8")).trim().split("\n").map((line) => JSON.parse(line));
        assert.deepEqual(lines, values);
      });
    }),
    { seed: propertySeed(SEED + 24), numRuns: 6 },
  );
});

// 25. A valid fresh signed receipt is resent byte-for-byte and then cleared as delivered.
test("wave178d boundary: valid persisted receipt resends exact bytes once", async () => {
  await withTmp("wave178d-receipt-valid-", async (dir) => {
    const { queue, outbox } = await actionReceiptQueue(dir);
    const sends: string[] = [];
    const result = await resendReceipt("req-178d-receipt", receiptDeps(queue, sends));
    assert.deepEqual(result, { ok: true });
    assert.deepEqual(sends, [outbox]);
    assert.equal(queue.get("req-178d-receipt")?.status, "completed");
    assert.equal(queue.get("req-178d-receipt")?.outbox, undefined);
  });
});

// 26. Malformed persisted outbox text is never placed on the network.
test("wave178d boundary: malformed persisted receipt outbox fails closed before send", async () => {
  await withTmp("wave178d-receipt-malformed-", async (dir) => {
    const { queue } = await actionReceiptQueue(dir, { outbox: "MAPR1 corrupted-local-outbox" });
    const sends: string[] = [];
    await assert.rejects(resendReceipt("req-178d-receipt", receiptDeps(queue, sends)), /receipt_outbox_malformed/);
    assert.deepEqual(sends, []);
  });
});

// 27. A valid receipt copied from another request cannot be rebound to this queue row.
test("wave178d boundary: copied receipt with wrong request binding fails closed", async () => {
  await withTmp("wave178d-receipt-binding-", async (dir) => {
    const foreign = await signedActionReceiptOutbox({
      requestId: "foreign-request",
      requester: REQUESTER,
      params: {},
      now: new Date(FIXED_CREATED),
    });
    const { queue } = await actionReceiptQueue(dir, { outbox: foreign });
    const sends: string[] = [];
    await assert.rejects(resendReceipt("req-178d-receipt", receiptDeps(queue, sends)), /receipt_outbox_binding_mismatch/);
    assert.deepEqual(sends, []);
  });
});

// 28. A forged grant signature is not refreshed or relayed.
test("wave178d boundary: receipt with forged grant signature fails closed", async () => {
  await withTmp("wave178d-receipt-forged-grant-", async (dir) => {
    const { outbox } = await actionReceiptQueue(dir);
    const decoded = decodeEnvelope(outbox) as any;
    const forged = `${JSON.stringify({ ...decoded, signature: `0x${"1".repeat(130)}` })}`;
    const text = `MAPR1 ${forged}`;
    const fixture = await actionReceiptQueue(dir, { outbox: text });
    const sends: string[] = [];
    await assert.rejects(resendReceipt("req-178d-receipt", receiptDeps(fixture.queue, sends)), /receipt_outbox_tampered/);
    assert.deepEqual(sends, []);
  });
});

// 29. Rewriting status without re-signing the result is detected even when queue metadata follows the rewrite.
test("wave178d boundary: tampered action result signature fails closed", async () => {
  await withTmp("wave178d-receipt-result-tampered-", async (dir) => {
    const { outbox } = await actionReceiptQueue(dir);
    const decoded = decodeEnvelope(outbox) as any;
    const tampered = `MAPR1 ${JSON.stringify({ ...decoded, status: "failed" })}`;
    const fixture = await actionReceiptQueue(dir, { outbox: tampered, resultStatus: "failed" });
    const sends: string[] = [];
    await assert.rejects(resendReceipt("req-178d-receipt", receiptDeps(fixture.queue, sends)), /receipt_outbox_tampered/);
    assert.deepEqual(sends, []);
  });
});

// 30. Queue result fields are only usable because they exactly match the signed receipt; mismatch is tampering.
test("wave178d boundary: queue result fields cannot override the signed receipt outcome", async () => {
  await withTmp("wave178d-receipt-queue-mismatch-", async (dir) => {
    const signedExecuted = await signedActionReceiptOutbox({
      requestId: "req-178d-receipt",
      requester: REQUESTER,
      params: {},
      now: new Date(FIXED_CREATED),
      status: "executed",
      summary: "wave178d receipt",
    });
    const { queue } = await actionReceiptQueue(dir, { outbox: signedExecuted, resultStatus: "failed" });
    const sends: string[] = [];
    await assert.rejects(resendReceipt("req-178d-receipt", receiptDeps(queue, sends)), /receipt_outbox_tampered/);
    assert.deepEqual(sends, []);
  });
});

// 31. Expiry refresh rebinds the same signed outcome to a fresh grant instead of re-executing or rewriting it.
test("wave178d boundary: expired receipt refresh re-signs the identical outcome", async () => {
  await withTmp("wave178d-receipt-refresh-", async (dir) => {
    const builtAt = new Date(FIXED_CREATED);
    const { queue, outbox } = await actionReceiptQueue(dir, { builtAt });
    const sends: string[] = [];
    const result = await resendReceipt("req-178d-receipt", receiptDeps(queue, sends, "2026-12-01T00:11:00.000Z"));
    assert.deepEqual(result, { ok: true });
    assert.equal(sends.length, 1);
    assert.notEqual(sends[0], outbox);
    const refreshed = decodeEnvelope(sends[0]) as any;
    assert.equal(refreshed.kind, "action_result");
    assert.equal(refreshed.status, "executed");
    assert.equal(refreshed.summary, "wave178d receipt");
    assert.equal(Date.parse(refreshed.grant.expires_at) > Date.parse("2026-12-01T00:11:00.000Z"), true);
    assert.equal(await verifyActionResultSignature({
      owner: TEST_OWNER_ADDRESS,
      grant_id: refreshed.grant.grant_id,
      request_id: refreshed.request_id,
      params_hash: refreshed.params_hash,
      status: refreshed.status,
      receipt: refreshed.receipt,
      summary: refreshed.summary,
      signature: refreshed.result_signature,
    }), true);
  });
});

// 32. Invalid UTF-8 is a distinct reject outcome, not lossy replacement text.
test("wave178d property: bridge outbox rejects invalid UTF-8 instead of replacement characters", async () => {
  await fc.assert(
    fc.asyncProperty(fc.uint8Array({ minLength: 1, maxLength: 8 }), async (tail) => {
      await withTmp("wave178d-outbox-utf8-", async (dir) => {
        const file = path.join(dir, "reply.txt");
        await writeFile(file, Buffer.concat([Buffer.from("fixed"), Buffer.from(tail), Buffer.from([0xff])]), { mode: 0o600 });
        assert.deepEqual(await readOutboxTextBounded(file, 1024), { status: "invalid_utf8" });
      });
    }),
    { seed: propertySeed(SEED + 32), numRuns: 6 },
  );
});

// 33. The byte cap itself is validated before allocation.
test("wave178d property: bridge outbox rejects invalid byte caps before allocation", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom(0, -1, 1.5, Number.NaN, 64 * 1024 + 1), async (maxBytes) => {
      let closed = false;
      const handle = {
        stat: async () => ({ isFile: () => true }),
        read: async () => ({ bytesRead: 0 }),
        close: async () => {
          closed = true;
        },
      };
      const { readOpenedOutboxTextBounded } = await import("../bot-bridge.ts");
      await assert.rejects(readOpenedOutboxTextBounded(handle, maxBytes), /invalid_outbox_max_bytes/);
      assert.equal(closed, true);
    }),
    { seed: propertySeed(SEED + 33), numRuns: 10 },
  );
});

async function until(predicate: () => boolean | Promise<boolean>): Promise<void> {
  const deadline = Date.now() + 12_000;
  while (!await predicate()) {
    assert.ok(Date.now() < deadline, "timed out waiting for bridge outbox behavior");
    await new Promise((resolve) => setTimeout(resolve, 10));
  }
}

// 34. Quarantine is the filesystem-facing consequence: invalid text leaves the send path and becomes .rejected.
test("wave178d boundary: invalid UTF-8 outbox file is quarantined without sending", async (t) => {
  await withTmp("wave178d-outbox-quarantine-", async (stateDir) => {
    const log: string[] = [];
    const sent: string[] = [];
    const input = new PassThrough();
    const createAgent = async () => ({
      start: async () => {},
      stop: async () => {},
      syncGroup: async () => true,
      onText: () => {},
      sendText: async (text: string) => {
        sent.push(text);
      },
    });
    const options = parseBridgeArgs(["--state-dir", stateDir, "--poll-ms", "20", "--group", "group-1"], {});
    const run = runBridge(options, { stdout: (line) => log.push(line), stderr: (line) => log.push(line) }, {
      createAgent: createAgent as any,
      input,
    });
    void run.catch(() => {});
    let stopped = false;
    const stopBridge = async () => {
      if (!stopped && process.listenerCount("SIGTERM")) {
        stopped = true;
        process.emit("SIGTERM");
      }
      await run.catch(() => {});
      input.destroy();
    };
    t.after(stopBridge);
    await until(() => log.some((line) => line.includes("开始收发")));
    const outboxDir = path.join(stateDir, "mailbox", "outbox");
    await writeFile(path.join(outboxDir, "bad.txt"), Buffer.from([0x41, 0xff, 0x42]), { mode: 0o600 });
    await until(async () => (await readdir(outboxDir)).some((name) => name.endsWith(".rejected")));
    assert.deepEqual(sent, []);
    assert.ok(log.some((line) => line.includes("有效 UTF-8")));
    await stopBridge();
  });
});

// 35. Calendar rows with hostile timestamps or control text cannot affect a free/busy answer.
test("wave178d property: hostile calendar rows stay outside free busy disclosure", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom("12/01/2026", "2026-12-01 09:00:00Z", "2026-02-31T09:00:00.000Z"), unicodeText(1, 8), async (badStart, title) => {
      await withTmp("wave178d-calendar-", async (dir) => {
        const file = path.join(dir, "calendar.json");
        const valid = { start: "2026-12-01T09:00:00.000Z", end: "2026-12-01T10:00:00.000Z", title };
        await writeFile(file, JSON.stringify([valid, { ...valid, start: badStart }, { ...valid, title: `bad\u0007${title}` }]), { mode: 0o600 });
        const rows = await loadCalendar(file);
        assert.deepEqual(rows, [valid]);
        const payload = freeBusy(rows, { date_from: "2026-12-01", date_to: "2026-12-01" });
        assert.equal(payload.busy.length, 1);
        assert.equal(JSON.stringify(payload).includes(title), false);
      });
    }),
    { seed: propertySeed(SEED + 35), numRuns: 8 },
  );
});

// 36. Free/busy output is clamped to the authorized date window and strips event details.
test("wave178d boundary: free busy clips events to the authorized window without details", async () => {
  const payload = freeBusy([
    { start: "2026-11-30T23:00:00.000Z", end: "2026-12-01T01:00:00.000Z", title: "secret title", notes: "secret notes" },
    { start: "2026-12-01T23:30:00.000Z", end: "2026-12-02T02:00:00.000Z", attendees: ["secret@example.com"] },
  ], { date_from: "2026-12-01", date_to: "2026-12-01" });
  assert.deepEqual(payload.busy, [
    { start: "2026-12-01T00:00:00.000Z", end: "2026-12-01T01:00:00.000Z" },
    { start: "2026-12-01T23:30:00.000Z", end: "2026-12-02T00:00:00.000Z" },
  ]);
  const encoded = JSON.stringify(payload);
  for (const secret of ["secret title", "secret notes", "secret@example.com"]) assert.equal(encoded.includes(secret), false);
});

// 37. Clock rollback cannot move the retry gate backwards.
test("wave178d property: outbox retry clock rollback is monotonic", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 0, max: 500 }), async (rollback) => {
      let now = 1_000;
      const policy = new OutboxRetryPolicy({ now: () => now, random: () => 0, baseDelayMs: 100, capDelayMs: 1_000 });
      assert.equal(policy.canRun(), true);
      policy.failure();
      now -= rollback;
      assert.equal(policy.canRun(), false);
    }),
    { seed: propertySeed(SEED + 37), numRuns: 8 },
  );
});

// 38. A success clears the failure backoff while invalid random input cannot fabricate a negative delay.
test("wave178d property: outbox retry success resets backoff and hostile jitter stays bounded", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom(Number.NaN, -1, 2), async (jitter) => {
      const policy = new OutboxRetryPolicy({ now: () => 0, random: () => jitter, baseDelayMs: 100, capDelayMs: 1_000 });
      policy.failure();
      assert.equal(policy.canRun(), false);
      policy.success();
      assert.equal(policy.canRun(), true);
    }),
    { seed: propertySeed(SEED + 38), numRuns: 6 },
  );
});
