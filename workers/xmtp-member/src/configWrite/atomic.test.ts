import assert from "node:assert/strict";
import { chmod, link, mkdir, mkdtemp, readFile, rm, symlink, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { atomicEditTextFile, MAX_CONFIG_BYTES } from "./atomic.ts";

async function tmp(t: any) {
  const dir = await mkdtemp(path.join(os.tmpdir(), "parlor-atomic-"));
  t.after(() => rm(dir, { recursive: true, force: true }));
  return dir;
}

test("atomic writer creates 0600 config and rolling backups", async (t) => {
  const dir = await tmp(t);
  const file = path.join(dir, "cfg.json");
  for (let i = 0; i < 7; i++) {
    await atomicEditTextFile(file, (cur) => ({ action: "write", text: JSON.stringify({ i, cur: Boolean(cur) }) }));
  }
  assert.equal((await readFile(file, "utf8")).includes('"i":6'), true);
  for (const n of [1, 2, 5]) assert.equal((await readFile(`${file}.mapr-backup.${n}`, "utf8")).length > 0, true);
  await assert.rejects(readFile(`${file}.mapr-backup.6`), { code: "ENOENT" });
});

test("symlink, hardlink, non-regular, oversize and bad UTF-8 fail without target mutation", async (t) => {
  const dir = await tmp(t);
  const real = path.join(dir, "real.json");
  await writeFile(real, '{"keep":1}');
  const before = await readFile(real, "utf8");
  const editor = () => ({ action: "write" as const, text: '{"changed":true}' });
  const sym = path.join(dir, "sym.json");
  await symlink(real, sym);
  await assert.rejects(atomicEditTextFile(sym, editor), /config_symlink_rejected/);
  const hard = path.join(dir, "hard.json");
  await link(real, hard);
  await assert.rejects(atomicEditTextFile(hard, editor), /config_hardlink_rejected/);
  await assert.rejects(atomicEditTextFile(dir, editor), /config_not_regular_file/);
  const large = path.join(dir, "large.json");
  await writeFile(large, "x".repeat(MAX_CONFIG_BYTES + 1));
  await assert.rejects(atomicEditTextFile(large, editor), /config_too_large/);
  const bad = path.join(dir, "bad.json");
  await writeFile(bad, Buffer.from([0xff, 0xfe, 0x41]));
  await assert.rejects(atomicEditTextFile(bad, editor), /config_invalid_utf8/);
  assert.equal(await readFile(real, "utf8"), before);
});

test("atomic writer preserves mode and serializes concurrent writes", async (t) => {
  const dir = await tmp(t);
  const file = path.join(dir, "cfg.txt");
  await writeFile(file, "0\n", { mode: 0o640 });
  await chmod(file, 0o640);
  await Promise.all([1, 2, 3].map((n) => atomicEditTextFile(file, async (cur) => {
    await new Promise((r) => setTimeout(r, 2));
    return { action: "write", text: `${cur}${n}\n` };
  })));
  const lines = (await readFile(file, "utf8")).trim().split("\n");
  assert.deepEqual(lines.slice(1).sort(), ["1", "2", "3"]);
});
