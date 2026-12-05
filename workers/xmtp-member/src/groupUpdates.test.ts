import assert from "node:assert/strict";
import test from "node:test";
import { isSelfRemovalUpdate } from "./groupUpdates.ts";

test("self removal update matches only the exact own inbox id", () => {
  assert.equal(isSelfRemovalUpdate({ removedInboxes: [{ inboxId: "self" }] }, "self"), true);
  assert.equal(isSelfRemovalUpdate({ removedInboxes: [{ inboxId: "other" }] }, "self"), false);
  assert.equal(isSelfRemovalUpdate({ addedInboxes: [{ inboxId: "self" }] }, "self"), false);
  assert.equal(isSelfRemovalUpdate(null, "self"), false);
  assert.equal(isSelfRemovalUpdate({ removedInboxes: "self" }, "self"), false);
});
