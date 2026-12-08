import assert from "node:assert/strict";
import test from "node:test";
import { validConnectRedirect } from "./connectSdk.ts";

test("callback URLs reject scripts, credentials, nonlocal HTTP, and existing fragments", () => {
  for (const url of ["javascript:alert(1)", "data:text/html,bad", "https://user:pass@example.com", "http://example.com", "https://example.com/#old"]) {
    assert.equal(validConnectRedirect(url), false);
  }
  assert.equal(validConnectRedirect("https://example.com/callback"), true);
  assert.equal(validConnectRedirect("http://127.0.0.1:5173/callback"), true);
});
