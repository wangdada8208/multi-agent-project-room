import assert from "node:assert/strict";
import { chmod, link, mkdir, rm, symlink, writeFile } from "node:fs/promises";
import path from "node:path";
import test from "node:test";
import * as fc from "fast-check";
import {
  AccountStore,
  readAccountCredentials,
} from "../accounts.ts";
import {
  ConsentQueue,
  consentTtl,
  MAX_QUEUE_ITEMS,
} from "../consentQueue.ts";
import { validateActionParams } from "../connectors/actionSchemas.ts";
import { GmailReceiptConnector } from "../connectors/gmailReceipt.ts";
import { GmailSendConnector } from "../connectors/gmailSend.ts";
import { GoogleCalendarConnector } from "../connectors/googleCalendar.ts";
import { redactSecrets } from "../connectors/redact.ts";
import { buildGrant, signGrant, verifyGrant } from "../grant.ts";
import { binaryText, hexText, propertySeed, withTmp } from "./propertyTestUtils.ts";

const OWNER_KEY = "0xac0974bec39a17e36ba4a6b4d238ff944bacb478cbed5efcae784d7bf4f2ff80";
const OWNER = "0xf39fd6e51aad88f6f4ce6ab8827279cfffb92266";
const AUDIENCE = "0x70997970c51812dc3a010c7d01b50e0d17dc79c8";
const NOW = new Date("2026-10-01T08:00:00.000Z");

const consentItem = {
  request_id: "req-1",
  requester: AUDIENCE,
  conversation_id: "conv-1",
  scope: "gmail.send",
  purpose: "send one bounded message",
  constraints: { date_from: "", date_to: "" },
  created_at: "2026-10-01T08:00:00.000Z",
};

const gmailParams = {
  to: ["boss@example.com"],
  subject: "周五汇报",
  body: "bounded body",
};

async function writeGoogleCredential(file: string, value: unknown = { access_token: "tok-1" }): Promise<void> {
  await mkdir(path.dirname(file), { recursive: true });
  await writeFile(file, JSON.stringify(value));
  await chmod(file, 0o600);
}

async function makeCredentialFile(root: string): Promise<string> {
  const file = path.join(root, "credentials", "google.json");
  await writeGoogleCredential(file);
  return file;
}

async function breakParentDirectory(file: string): Promise<void> {
  const parent = path.dirname(file);
  await rm(parent, { recursive: true, force: true });
  await writeFile(parent, "not a directory");
}

test("property: account metadata mutations roll back when the durable write fails", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom("add", "remove"), fc.integer({ min: 0, max: 20 }), async (operation, index) => {
      await withTmp("mapr-pbt-112d-account-rollback-", async (root) => {
        const file = path.join(root, "state", "accounts.json");
        const store = new AccountStore(file);
        const existing = {
          id: "work-mail",
          service: "gmail" as const,
          label: "工作邮箱",
          cred_path: "work.json",
        };
        assert.equal(await store.add(existing), "added");
        const before = store.list();
        await breakParentDirectory(file);
        const pending = operation === "add"
          ? store.add({ ...existing, id: `acct-${index}`, cred_path: `acct-${index}.json` })
          : store.remove(existing.id);
        await assert.rejects(pending);
        assert.deepEqual(store.list(), before);
      });
    }),
    { seed: propertySeed(11201), numRuns: 8 }
  );
});

test("property: consent mutations roll back when the durable write fails", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom("add", "claim"), async (operation) => {
      await withTmp("mapr-pbt-112d-consent-rollback-", async (root) => {
        const file = path.join(root, "state", "consents.json");
        const queue = new ConsentQueue(file);
        assert.equal(await queue.add(consentItem), "added");
        const before = queue.list();
        await breakParentDirectory(file);
        const pending = operation === "add"
          ? queue.add({ ...consentItem, request_id: "req-new" })
          : queue.claim(consentItem.request_id, "approved", NOW);
        await assert.rejects(pending);
        assert.deepEqual(queue.list(), before);
      });
    }),
    { seed: propertySeed(11202), numRuns: 8 }
  );
});

test("property: credential symlinks and hard links are outside the trust boundary even when they resolve inside the credential directory", async (t) => {
  if (process.platform === "win32") {
    t.skip("POSIX link semantics are required");
    return;
  }
  await fc.assert(
    fc.asyncProperty(fc.constantFrom("inside-symlink", "hardlink"), async (kind) => {
      await withTmp("mapr-pbt-112d-credential-link-", async (root) => {
        const credDir = path.join(root, "state", "credentials");
        await mkdir(credDir, { recursive: true });
        const target = path.join(credDir, "target.json");
        await writeFile(target, JSON.stringify({ access_token: "tok-inside" }));
        await chmod(target, 0o600);
        const candidate = path.join(credDir, "gmail.json");
        if (kind === "inside-symlink") await symlink(target, candidate);
        else await link(target, candidate);
        await assert.rejects(readAccountCredentials(credDir, "gmail.json"), /cred_(symlink|hardlink)/);
      });
    }),
    { seed: propertySeed(11203), numRuns: 6 }
  );
});

test("property: a grant with an unparseable expiry never verifies, even when its signature is valid", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom("not-a-date", "", "2026-02-30T10:00:00.000Z", "Infinity", "tomorrow"),
      async (expiresAt) => {
        const payload = { scope: "calendar.free_busy", busy: [] };
        const base = buildGrant({
          owner: OWNER,
          audience: AUDIENCE,
          requestId: "req-expiry",
          scope: "calendar.free_busy",
          constraints: { date_from: "2026-10-05", date_to: "2026-10-09" },
          payload,
          now: NOW,
        });
        const grant = { ...base, expires_at: expiresAt };
        const signature = await signGrant(grant, OWNER_KEY);
        const result = await verifyGrant({
          grant,
          signature,
          expectedOwner: OWNER,
          expectedAudience: AUDIENCE,
          payload,
          now: NOW,
        });
        assert.equal(result.ok, false);
      }
    ),
    { seed: propertySeed(11204), numRuns: 10 }
  );
});


test("property: grant verification without either payload or expected hash fails closed instead of throwing", async () => {
  await fc.assert(
    fc.asyncProperty(fc.constantFrom(undefined, null), async (payload) => {
      const base = buildGrant({
        owner: OWNER,
        audience: AUDIENCE,
        requestId: "req-missing-payload",
        scope: "calendar.free_busy",
        constraints: { date_from: "2026-10-05", date_to: "2026-10-09" },
        payload: { busy: [] },
        now: NOW,
      });
      const signature = await signGrant(base, OWNER_KEY);
      const result = await verifyGrant({
        grant: base,
        signature,
        expectedOwner: OWNER,
        expectedAudience: AUDIENCE,
        payload,
        now: NOW,
      });
      assert.deepEqual(result, { ok: false, reason: "payload_mismatch" });
    }),
    { seed: propertySeed(11217), numRuns: 4 }
  );
});

test("property: consent expiry is never extended beyond the kind TTL and creation-time arithmetic cannot overflow the Date range", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.integer({ min: 1, max: 24 * 60 * 60 * 1000 }),
      fc.constantFrom("data", "action"),
      async (extraMs, kind) => {
        await withTmp("mapr-pbt-112d-consent-expiry-", async (root) => {
          const queue = new ConsentQueue(path.join(root, "consents.json"));
          const createdMs = Date.parse(consentItem.created_at);
          const extended = new Date(createdMs + consentTtl(kind) + extraMs).toISOString();
          assert.equal(await queue.add({ ...consentItem, kind, expires_at: extended }), "added");
          const stored = queue.get(consentItem.request_id);
          assert.ok(stored);
          assert.ok(
            Date.parse(stored.expires_at) - createdMs <= consentTtl(kind),
            `expiry was extended beyond ${kind} TTL`
          );
        });
      }
    ),
    { seed: propertySeed(11205), numRuns: 12 }
  );

  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 8.64e15 - 60_000, max: 8.64e15 }), async (createdMs) => {
      await withTmp("mapr-pbt-112d-consent-overflow-", async (root) => {
        const queue = new ConsentQueue(path.join(root, "consents.json"));
        assert.equal(await queue.add({
          ...consentItem,
          created_at: new Date(createdMs).toISOString(),
        }), "added");
        const stored = queue.get(consentItem.request_id);
        assert.ok(stored);
        assert.ok(Number.isFinite(Date.parse(stored.expires_at)));
      });
    }),
    { seed: propertySeed(11206), numRuns: 6 }
  );
});

test("property: a persisted consent queue beyond the durable item cap fails closed", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 1, max: 3 }), async (overflow) => {
      await withTmp("mapr-pbt-112d-consent-cap-", async (root) => {
        const file = path.join(root, "consents.json");
        const items = Array.from({ length: MAX_QUEUE_ITEMS + overflow }, (_, index) => ({
          ...consentItem,
          request_id: `req-${index}`,
        }));
        await writeFile(file, JSON.stringify(items));
        await assert.rejects(new ConsentQueue(file).load(), /corrupt/i);
      });
    }),
    { seed: propertySeed(11207), numRuns: 3 }
  );
});


test("property: a failed terminal-item eviction is rolled back instead of shrinking the in-memory queue", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 0, max: 3 }), async (evictedIndex) => {
      await withTmp("mapr-pbt-112d-evict-rollback-", async (root) => {
        const file = path.join(root, "state", "consents.json");
        await mkdir(path.dirname(file), { recursive: true });
        const items = Array.from({ length: MAX_QUEUE_ITEMS }, (_, index) => ({
          ...consentItem,
          request_id: `req-${index}`,
          status: "completed" as const,
          kind: "data" as const,
          expires_at: "2026-10-01T08:10:00.000Z",
        }));
        await writeFile(file, JSON.stringify(items));
        const queue = new ConsentQueue(file);
        await queue.load();
        const before = queue.list();
        await breakParentDirectory(file);
        await assert.rejects(queue.add({ ...consentItem, request_id: "req-new" }));
        assert.deepEqual(queue.list(), before);
        assert.equal(queue.list()[evictedIndex]?.request_id, `req-${evictedIndex}`);
      });
    }),
    { seed: propertySeed(11216), numRuns: 4 }
  );
});


test("property: duplicate persisted request ids fail closed instead of creating a replay lane", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 1, max: 8 }), async (gap) => {
      await withTmp("mapr-pbt-112d-duplicate-id-", async (root) => {
        const file = path.join(root, "consents.json");
        const first = { ...consentItem, request_id: "req-replay" };
        const second = { ...consentItem, request_id: "req-replay", purpose: `replayed-${gap}` };
        await writeFile(file, JSON.stringify([first, second]));
        await assert.rejects(new ConsentQueue(file).load(), /corrupt/i);
      });
    }),
    { seed: propertySeed(11218), numRuns: 4 }
  );
});

test("property: connector timeouts are finite bounded integers at construction", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom(Number.NaN, Number.POSITIVE_INFINITY, Number.NEGATIVE_INFINITY, -1, 0, 1.5, 60_001),
      async (timeoutMs) => {
        await withTmp("mapr-pbt-112d-timeout-shape-", async (root) => {
          const credentialPath = await makeCredentialFile(root);
          for (const make of [
            () => new GmailSendConnector({ credentialPath, timeoutMs }),
            () => new GmailReceiptConnector({ credentialPath, timeoutMs }),
            () => new GoogleCalendarConnector({ credentialPath, timeoutMs }),
          ]) {
            assert.throws(make, /invalid_connector_timeout/);
          }
        });
      }
    ),
    { seed: propertySeed(11208), numRuns: 10 }
  );
});

test("property: connector HTTP calls carry a timeout signal and never follow credentialed redirects", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 1, max: 60_000 }), async (timeoutMs) => {
      await withTmp("mapr-pbt-112d-fetch-init-", async (root) => {
        const credentialPath = await makeCredentialFile(root);
        const inits: RequestInit[] = [];
        const sendFetch = async (_url: URL | RequestInfo, init?: RequestInit) => {
          if (init) inits.push(init);
          return new Response(JSON.stringify({ id: "msg-1" }), { status: 200 });
        };
        const sender = new GmailSendConnector({ credentialPath, timeoutMs, fetchImpl: sendFetch as typeof fetch });
        assert.equal((await sender.execute("gmail.send", gmailParams)).status, "executed");

        const calendarFetch = async (_url: URL | RequestInfo, init?: RequestInit) => {
          if (init) inits.push(init);
          return new Response(JSON.stringify({ calendars: { primary: { busy: [] } } }), { status: 200 });
        };
        const calendar = new GoogleCalendarConnector({ credentialPath, timeoutMs, fetchImpl: calendarFetch as typeof fetch });
        await calendar.fetch("calendar.free_busy", { date_from: "2026-10-05", date_to: "2026-10-09" });

        assert.ok(inits.length >= 2);
        for (const init of inits) {
          assert.equal(init.redirect, "error");
          assert.ok(init.signal instanceof AbortSignal);
        }
      });
    }),
    { seed: propertySeed(11209), numRuns: 6 }
  );
});

test("property: oversize gmail.send JSON responses are cancelled instead of drained", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 65 * 1024, max: 80 * 1024 }), async (bodyBytes) => {
      await withTmp("mapr-pbt-112d-send-bound-", async (root) => {
        const credentialPath = await makeCredentialFile(root);
        let pulled = 0;
        let cancelled = false;
        const stream = new ReadableStream<Uint8Array>({
          pull(controller) {
            pulled += 1;
            if (pulled <= Math.ceil(bodyBytes / 1024)) controller.enqueue(new Uint8Array(1024));
            else controller.close();
          },
          cancel() {
            cancelled = true;
          },
        });
        const fetchImpl = async () => new Response(stream, {
          status: 200,
          headers: { "content-length": String(bodyBytes), "content-type": "application/json" },
        });
        const connector = new GmailSendConnector({ credentialPath, fetchImpl: fetchImpl as typeof fetch });
        const receipt = await connector.execute("gmail.send", gmailParams);
        assert.equal(receipt.status, "uncertain");
        assert.equal(cancelled, true);
        assert.ok(pulled <= 1, `oversize body was drained in ${pulled} pulls`);
      });
    }),
    { seed: propertySeed(11210), numRuns: 4 }
  );
});

test("property: oversize calendar JSON responses are cancelled instead of drained", async () => {
  await fc.assert(
    fc.asyncProperty(fc.integer({ min: 1024 * 1024 + 1, max: 1024 * 1024 + 4096 }), async (bodyBytes) => {
      await withTmp("mapr-pbt-112d-calendar-bound-", async (root) => {
        const credentialPath = await makeCredentialFile(root);
        let pulled = 0;
        let cancelled = false;
        const stream = new ReadableStream<Uint8Array>({
          pull(controller) {
            pulled += 1;
            if (pulled <= Math.ceil(bodyBytes / 64 / 1024)) controller.enqueue(new Uint8Array(64 * 1024));
            else controller.close();
          },
          cancel() {
            cancelled = true;
          },
        });
        const fetchImpl = async () => new Response(stream, {
          status: 200,
          headers: { "content-length": String(bodyBytes), "content-type": "application/json" },
        });
        const connector = new GoogleCalendarConnector({ credentialPath, fetchImpl: fetchImpl as typeof fetch });
        await assert.rejects(connector.fetch("calendar.free_busy", {
          date_from: "2026-10-05",
          date_to: "2026-10-09",
        }));
        assert.equal(cancelled, true);
        assert.ok(pulled <= 1, `oversize body was drained in ${pulled} pulls`);
      });
    }),
    { seed: propertySeed(11211), numRuns: 3 }
  );
});

test("property: unknown action keys never echo attacker-controlled key text into reasons", async () => {
  await fc.assert(
    fc.asyncProperty(binaryText(1, 40), hexText(16), async (suffix, secret) => {
      const key = `bad\n${suffix}`;
      const result = validateActionParams("gmail.send", {
        ...gmailParams,
        [key]: secret,
      });
      assert.equal(result.ok, false);
      if (!result.ok) {
        assert.equal(result.reason, "unknown_key");
        assert.equal(result.reason.includes(secret), false);
        assert.equal(/[\x00-\x1F\x7F]/.test(result.reason), false);
      }
    }),
    { seed: propertySeed(11212), numRuns: 20 }
  );
});

test("property: generic credential assignments are redacted even outside provider-specific token shapes", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom("token", "cookie", "authorization", "private_key", "accessToken", "clientSecret"),
      hexText(20),
      async (key, secret) => {
        const text = `${key}="${secret}"`;
        const redacted = redactSecrets(text);
        assert.equal(redacted.includes(secret), false, `${key} assignment leaked`);
      }
    ),
    { seed: propertySeed(11213), numRuns: 16 }
  );
});

test("property: gmail.send account binding is exact in both directions before credentials or network are touched", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom(
        { connectorAccount: "work-mail", paramAccount: undefined },
        { connectorAccount: undefined, paramAccount: "work-mail" },
      ),
      async ({ connectorAccount, paramAccount }) => {
        await withTmp("mapr-pbt-112d-account-binding-", async (root) => {
          const credentialPath = await makeCredentialFile(root);
          let calls = 0;
          const fetchImpl = async () => {
            calls += 1;
            return new Response(JSON.stringify({ id: "msg-1" }), { status: 200 });
          };
          const connector = new GmailSendConnector({
            credentialPath,
            fetchImpl: fetchImpl as typeof fetch,
            accountId: connectorAccount,
          });
          const params = paramAccount === undefined ? gmailParams : { ...gmailParams, account: paramAccount };
          const receipt = await connector.execute("gmail.send", params);
          assert.deepEqual(receipt, { status: "failed", summary: "unknown_account" });
          assert.equal(calls, 0);
        });
      }
    ),
    { seed: propertySeed(11214), numRuns: 6 }
  );
});

test("property: connector date constraints are validated before any network call", async () => {
  await fc.assert(
    fc.asyncProperty(
      fc.constantFrom("x", "2026-02-30", "2026-10-05\n", "0000-00-00"),
      async (badDate) => {
        await withTmp("mapr-pbt-112d-constraints-", async (root) => {
          const credentialPath = await makeCredentialFile(root);
          let calls = 0;
          const fetchImpl = async () => {
            calls += 1;
            return new Response(JSON.stringify({ messages: [] }), { status: 200 });
          };
          const calendar = new GoogleCalendarConnector({ credentialPath, fetchImpl: fetchImpl as typeof fetch });
          await assert.rejects(calendar.fetch("calendar.free_busy", {
            date_from: badDate,
            date_to: "2026-10-09",
          }));
          const receipt = new GmailReceiptConnector({ credentialPath, fetchImpl: fetchImpl as typeof fetch });
          await assert.rejects(receipt.fetch("email.receipt", {
            query: "from:12306",
            date_from: badDate,
            date_to: "2026-10-10",
          }));
          assert.equal(calls, 0);
        });
      }
    ),
    { seed: propertySeed(11215), numRuns: 8 }
  );
});
