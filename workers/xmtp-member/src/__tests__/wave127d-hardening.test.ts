import assert from "node:assert/strict";
import { createHash } from "node:crypto";
import { chmod, mkdir, symlink, lstat, stat } from "node:fs/promises";
import net from "node:net";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import { appendJsonLineBounded } from "../boundedJsonl.ts";
import { isSelfRemovalUpdate } from "../groupUpdates.ts";
import { roomTextForProcessing } from "../roomText.ts";
import { GroupMemberCache } from "../senderPolicy.ts";
import { propertySeed, unicodeText, withTmp } from "../__properties__/propertyTestUtils.ts";

const WAVE127D_SEED = 12700;
const INLINE_FRAME_PREFIX = "MAPRA1|";
const ATTACHMENT_BUCKET_BYTES = 4 * 1024;

function inlineAttachmentFrame(input: {
  ciphertext: Buffer;
  iv: Buffer;
  key: Buffer;
  text: string;
  ciphertextSha256?: string;
}): string {
  return `${INLINE_FRAME_PREFIX}${JSON.stringify({
    v: 1,
    kind: "encrypted-attachment",
    text: input.text,
    attachment: {
      id: "wave127d-attachment",
      fileName: "receipt.pdf",
      mimeType: "application/pdf",
      byteSize: 128,
      envelope: {
        version: 1,
        ciphertextSizeBucket: ATTACHMENT_BUCKET_BYTES,
        ciphertextSha256: input.ciphertextSha256 ?? createHash("sha256").update(input.ciphertext).digest("hex"),
        encryptedMetadata: {
          iv: input.iv.toString("base64url"),
          ciphertext: input.ciphertext.toString("base64url"),
        },
      },
      key: input.key.toString("base64url"),
    },
  })}`;
}

test("固定种子属性：附件密文被改动但摘要沿用原值时，控制帧文本不得进入处理链", () => {
  const inputArb = fc.record({
    ciphertext: fc.uint8Array({ minLength: ATTACHMENT_BUCKET_BYTES, maxLength: ATTACHMENT_BUCKET_BYTES }),
    iv: fc.uint8Array({ minLength: 12, maxLength: 12 }),
    key: fc.uint8Array({ minLength: 32, maxLength: 32 }),
    text: unicodeText(1, 24),
    tamperIndex: fc.integer({ min: 0, max: ATTACHMENT_BUCKET_BYTES - 1 }),
    tamperMask: fc.integer({ min: 1, max: 255 }),
  });

  fc.assert(
    fc.property(inputArb, (input) => {
      const ciphertext = Buffer.from(input.ciphertext);
      const iv = Buffer.from(input.iv);
      const key = Buffer.from(input.key);
      const validFrame = inlineAttachmentFrame({ ciphertext, iv, key, text: input.text });
      const valid = roomTextForProcessing(validFrame);
      assert.deepEqual(valid, { text: input.text, hasAttachment: true });

      const originalDigest = createHash("sha256").update(ciphertext).digest("hex");
      const tampered = Buffer.from(ciphertext);
      tampered[input.tamperIndex] ^= input.tamperMask;
      const damaged = roomTextForProcessing(inlineAttachmentFrame({
        ciphertext: tampered,
        iv,
        key,
        text: input.text,
        ciphertextSha256: originalDigest,
      }));
      assert.deepEqual(damaged, { text: "", hasAttachment: true });
    }),
    { seed: propertySeed(WAVE127D_SEED), numRuns: 20 },
  );
});

type GroupMembershipCacheUpdateHandler = (
  ctx: { conversation: { id: string }; message: { content: unknown } },
  deps: {
    activeGroupId: () => string | null;
    invalidateGroupMembers: (groupId: string) => void;
  },
) => void;

test("固定种子属性：群成员变动事件让当前群成员缓存失效且自移除识别保持精确", async () => {
  const inputArb = fc.record({
    kind: fc.constantFrom("add", "remove", "mixed", "self-remove"),
    wrongGroup: fc.boolean(),
  });

  await fc.assert(
    fc.asyncProperty(inputArb, async (input) => {
      const member = `0x${"1".repeat(40)}`;
      const groupId = "wave127d-group";
      const selfInboxId = "wave127d-self-inbox";
      let roster = [member];
      const group = {
        id: groupId,
        members: async () => roster.map((identifier) => ({ accountIdentifiers: [{ identifier }] })),
      };
      const cache = new GroupMemberCache();
      assert.equal(await cache.allows(member, group), true, "先建立仍含该成员的陈旧缓存");

      roster = [];
      const content = {
        ...(input.kind !== "remove" ? { addedInboxes: [{ inboxId: "wave127d-added-peer" }] } : {}),
        ...(input.kind !== "add" ? { removedInboxes: [{ inboxId: input.kind === "self-remove" ? selfInboxId : "wave127d-removed-peer" }] } : {}),
      };
      const groupUpdates = await import("../groupUpdates.ts") as Record<string, unknown>;
      const handler = groupUpdates.invalidateGroupMembershipCacheUpdate;
      if (typeof handler !== "function") assert.fail("missing group membership cache update handler");

      (handler as GroupMembershipCacheUpdateHandler)(
        { conversation: { id: input.wrongGroup ? "wave127d-other-group" : groupId }, message: { content } },
        {
          activeGroupId: () => groupId,
          invalidateGroupMembers: (id) => cache.invalidate(id),
        },
      );

      assert.equal(await cache.allows(member, group), input.wrongGroup, "当前群变动必须迫使其成员缓存重读；其他群事件不得误清");
      assert.equal(isSelfRemovalUpdate(content, selfInboxId), input.kind === "self-remove");
    }),
    { seed: propertySeed(WAVE127D_SEED + 1), numRuns: 8 },
  );
});

test("固定种子属性：有界 JSONL 拒绝符号链接状态目录，不能写到目录外", async () => {
  if (process.platform === "win32") return;
  await fc.assert(
    fc.asyncProperty(fc.constant(null), async () => {
      await withTmp("mapr-wave127d-jsonl-symlink-", async (dir) => {
        const outside = path.join(dir, "outside-state");
        const linked = path.join(dir, "linked-state");
        await mkdir(outside, { recursive: true, mode: 0o700 });
        await symlink(outside, linked, "dir");
        const stateFile = path.join(outside, "events.jsonl");
        const socketServer = net.createServer();
        await new Promise<void>((resolve, reject) => {
          socketServer.once("error", reject);
          socketServer.listen(stateFile, () => resolve());
        });

        try {
          await assert.rejects(
            appendJsonLineBounded(path.join(linked, "events.jsonl"), { wave: "127d" }),
            /unsafe_bounded_jsonl_directory/,
          );
          assert.equal((await lstat(stateFile)).isSocket(), true, "拒绝前不得读取或替换目录外状态文件");
        } finally {
          await new Promise<void>((resolve) => socketServer.close(() => resolve()));
        }
      });
    }),
    { seed: propertySeed(WAVE127D_SEED + 2), numRuns: 2 },
  );
});

test("固定种子属性：有界 JSONL 对普通状态目录自愈为过私有权限", async () => {
  if (process.platform === "win32") return;
  await fc.assert(
    fc.asyncProperty(fc.constant(null), async () => {
      await withTmp("mapr-wave127d-jsonl-mode-", async (dir) => {
        const stateDir = path.join(dir, "state");
        await mkdir(stateDir, { recursive: true, mode: 0o755 });
        await chmod(stateDir, 0o755);

        await appendJsonLineBounded(path.join(stateDir, "events.jsonl"), { wave: "127d" });
        assert.equal((await stat(stateDir)).mode & 0o777, 0o700);
      });
    }),
    { seed: propertySeed(WAVE127D_SEED + 3), numRuns: 2 },
  );
});

test("固定种子属性：移除事件使进行中的成员刷新不能复活已移除成员", async () => {
  const inputArb = fc.record({
    staleIncludesNew: fc.boolean(),
    finalIncludesNew: fc.boolean(),
  });

  await fc.assert(
    fc.asyncProperty(inputArb, async (input) => {
      const removedMember = `0x${"4".repeat(40)}`;
      const newMember = `0x${"5".repeat(40)}`;
      const groupId = "wave127d-race-group";
      let roster = [removedMember];
      let memberReads = 0;
      let releaseInflight!: () => void;
      const inflightGate = new Promise<void>((resolve) => { releaseInflight = resolve; });
      const group = {
        id: groupId,
        members: async () => {
          memberReads += 1;
          if (memberReads === 2) await inflightGate;
          return roster.map((identifier) => ({ accountIdentifiers: [{ identifier }] }));
        },
      };
      const cache = new GroupMemberCache();
      assert.equal(await cache.allows(removedMember, group), true, "先建立移除前的授权缓存");

      const staleRead = cache.allows(newMember, group);
      await new Promise<void>((resolve) => setImmediate(resolve));
      assert.equal(memberReads, 2, "第二次读取必须在成员移除事件前已经开始");

      roster = input.staleIncludesNew ? [removedMember, newMember] : [removedMember];
      const groupUpdates = await import("../groupUpdates.ts") as Record<string, unknown>;
      const handler = groupUpdates.invalidateGroupMembershipCacheUpdate;
      if (typeof handler !== "function") assert.fail("missing group membership cache update handler");
      (handler as GroupMembershipCacheUpdateHandler)(
        { conversation: { id: groupId }, message: { content: { removedInboxes: [{ inboxId: "removed-inbox" }] } } },
        {
          activeGroupId: () => groupId,
          invalidateGroupMembers: (id) => cache.invalidate(id),
        },
      );

      releaseInflight();
      assert.equal(await staleRead, false, "失效前开始的陈旧名单读取不得落成授权结果");
      roster = input.finalIncludesNew ? [newMember] : [];
      assert.equal(await cache.allows(removedMember, group), false, "陈旧快照不得复活已移除成员");
      assert.equal(await cache.allows(newMember, group), input.finalIncludesNew, "失效后的新名单仍可正常生效");
    }),
    { seed: propertySeed(WAVE127D_SEED + 4), numRuns: 4 },
  );
});
