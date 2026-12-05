import assert from "node:assert/strict";
import { mkdir, mkdtemp, readdir, rm, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { writeJsonSecure } from "./secureFile.ts";

test("failed atomic replace removes the temporary file", async (t) => {
  const dir = await mkdtemp(path.join(os.tmpdir(), "secure-file-"));
  t.after(() => rm(dir, { recursive: true, force: true }));
  const target = path.join(dir, "state.json");
  await mkdir(target);
  await writeFile(path.join(target, "occupied"), "x");
  await assert.rejects(writeJsonSecure(target, { ok: true }));
  assert.deepEqual((await readdir(dir)).filter((name) => name.includes(".tmp-")), []);
});
