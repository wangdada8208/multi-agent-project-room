import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { mkdtemp, readFile, rm, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { pathToFileURL } from "node:url";
import test from "node:test";

async function fileExists(file: string): Promise<boolean> {
  try {
    await readFile(file, "utf8");
    return true;
  } catch {
    return false;
  }
}

test("member child shuts down when the helper parent IPC disconnects", { timeout: 6_000 }, async () => {
  const root = await mkdtemp(path.join(os.tmpdir(), "mapr-parent-disconnect-"));
  try {
    const processModule = pathToFileURL(path.resolve("src/runtime/process.ts")).href;
    const child = path.join(root, "child.mjs");
    const parent = path.join(root, "parent.mjs");
    await writeFile(child, `
import { writeFileSync } from "node:fs";
import { installParentDisconnectShutdown } from ${JSON.stringify(processModule)};
installParentDisconnectShutdown(async () => {
  writeFileSync(process.env.OUT + "/shutdown-marker", "yes");
});
setInterval(() => {}, 1000);
`, "utf8");
    await writeFile(parent, `
import { spawn } from "node:child_process";
import { writeFileSync } from "node:fs";
const child = spawn(process.execPath, ["--experimental-strip-types", process.env.CHILD], {
  stdio: ["ignore", "ignore", "ignore", "ipc"],
  env: { ...process.env },
});
writeFileSync(process.env.OUT + "/childpid", String(child.pid));
setTimeout(() => process.kill(process.pid, "SIGKILL"), 100);
`, "utf8");
    const runner = spawn(process.execPath, [parent], {
      env: { ...process.env, OUT: root, CHILD: child },
      stdio: "ignore",
    });
    await new Promise<void>((resolve, reject) => {
      runner.once("exit", () => resolve());
      runner.once("error", reject);
    });
    const childPid = Number(await readFile(path.join(root, "childpid"), "utf8"));
    const deadline = Date.now() + 3_000;
    while (Date.now() < deadline && !(await fileExists(path.join(root, "shutdown-marker")))) {
      await new Promise((resolve) => setTimeout(resolve, 25));
    }
    assert.equal(await fileExists(path.join(root, "shutdown-marker")), true, "parent death must invoke member shutdown");
    let alive = true;
    while (Date.now() < deadline && alive) {
      try {
        process.kill(childPid, 0);
      } catch {
        alive = false;
      }
      if (alive) await new Promise((resolve) => setTimeout(resolve, 25));
    }
    assert.equal(alive, false, "member child must not survive as an orphan");
  } finally {
    await rm(root, { recursive: true, force: true });
  }
});
