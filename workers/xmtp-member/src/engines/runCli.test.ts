import assert from "node:assert/strict";
import test from "node:test";
import { existsSync } from "node:fs";
import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { copyOutputChunkWithinCap, runCli } from "./cliEngines.ts";

const NODE = process.execPath;

async function withSandbox(fn: (dir: string) => Promise<void>): Promise<void> {
  const dir = await mkdtemp(path.join(tmpdir(), "mapr-runcli-"));
  try {
    await fn(dir);
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
}

function baseRun(dir: string, code: string, extra: Partial<Parameters<typeof runCli>[0]> = {}) {
  return {
    argv: [NODE, "-e", code],
    stdin: "",
    cwd: dir,
    signal: AbortSignal.timeout(30_000),
    env: { PATH: process.env.PATH },
    maxOutputBytes: 64 * 1024,
    ...extra,
  };
}

test("runCli captures stdout and exit code without a shell", async () => {
  await withSandbox(async (dir) => {
    const result = await runCli(
      baseRun(dir, `let d="";process.stdin.on("data",c=>d+=c).on("end",()=>{console.log("echo:"+d)})`, {
        stdin: "hello prompt",
      })
    );
    assert.equal(result.code, 0);
    assert.equal(result.stdout.trim(), "echo:hello prompt");
    assert.equal(result.truncated, false);
  });
});

test("runCli reports non-zero exit code and stderr", async () => {
  await withSandbox(async (dir) => {
    const result = await runCli(baseRun(dir, `console.error("boom");process.exit(3)`));
    assert.equal(result.code, 3);
    assert.match(result.stderr, /boom/);
  });
});

test("runCli truncates stdout beyond maxOutputBytes", async () => {
  await withSandbox(async (dir) => {
    const result = await runCli(
      baseRun(dir, `console.log("x".repeat(100000))`, { maxOutputBytes: 1024 })
    );
    assert.equal(result.truncated, true);
    assert.ok(Buffer.byteLength(result.stdout) <= 1024);
  });
});

test("copyOutputChunkWithinCap copies the retained slice without keeping the source backing buffer", () => {
  const backing = Buffer.alloc(128 * 1024, 7);
  const chunk = backing.subarray(128, 128 + 64 * 1024);
  const retained = copyOutputChunkWithinCap(chunk, 32);
  assert.equal(retained.length, 32);
  assert.deepEqual(retained, chunk.subarray(0, 32));
  assert.notEqual(retained.buffer, backing.buffer);
});

test("runCli abort kills the child and rejects with AbortError (S8)", async () => {
  await withSandbox(async (dir) => {
    const controller = new AbortController();
    const started = Date.now();
    const promise = runCli(baseRun(dir, `setTimeout(()=>{},60000)`, { signal: controller.signal }));
    setTimeout(() => controller.abort(), 100);
    await assert.rejects(promise, (err: any) => {
      assert.equal(err.name, "AbortError");
      return true;
    });
    const elapsed = Date.now() - started;
    assert.ok(elapsed < 5_000, `child should be dead quickly after abort, took ${elapsed}ms`);
  });
});

test("runCli escalates to SIGKILL when the child ignores SIGTERM", async () => {
  await withSandbox(async (dir) => {
    const controller = new AbortController();
    const started = Date.now();
    const promise = runCli(
      baseRun(dir, `process.on("SIGTERM",()=>{});setTimeout(()=>{},60000)`, { signal: controller.signal })
    );
    setTimeout(() => controller.abort(), 100);
    await assert.rejects(promise, (err: any) => {
      assert.equal(err.name, "AbortError");
      return true;
    });
    const elapsed = Date.now() - started;
    assert.ok(elapsed >= 5_000 && elapsed < 15_000, `SIGKILL after ~5s grace, took ${elapsed}ms`);
  });
});

test("runCli passes only the supplied env to the child", async () => {
  await withSandbox(async (dir) => {
    const result = await runCli(
      baseRun(dir, `console.log(JSON.stringify({w:process.env.XMTP_WALLET_KEY||null,h:process.env.HUB_TOKEN||null,p:typeof process.env.PATH}))`, {
        env: { PATH: process.env.PATH },
      })
    );
    const seen = JSON.parse(result.stdout);
    assert.equal(seen.w, null);
    assert.equal(seen.h, null);
    assert.equal(seen.p, "string");
  });
});


test("runCli abort kills the whole child process tree, not only the direct child", async () => {
  if (process.platform === "win32") return;
  await withSandbox(async (dir) => {
    const marker = path.join(dir, "grandchild-survived");
    const controller = new AbortController();
    const childCode = `
      const { spawn } = require("node:child_process");
      spawn(process.execPath, ["-e", "setTimeout(()=>require('fs').writeFileSync(process.env.MARKER,'alive'),250)"], { stdio: "ignore" });
      setTimeout(()=>{}, 60000);
    `;
    const promise = runCli(baseRun(dir, childCode, {
      signal: controller.signal,
      env: { PATH: process.env.PATH, MARKER: marker },
    }));
    setTimeout(() => controller.abort(), 75);
    await assert.rejects(promise, (err: any) => err?.name === "AbortError");
    await new Promise((resolve) => setTimeout(resolve, 450));
    assert.equal(existsSync(marker), false, "grandchild must not survive cancellation");
  });
});

test("runCli close escalates SIGKILL to a grandchild that ignores SIGTERM", async () => {
  if (process.platform === "win32") return;
  await withSandbox(async (dir) => {
    const marker = path.join(dir, "sigterm-proof-grandchild-survived");
    const controller = new AbortController();
    const childCode = `
      const { spawn } = require("node:child_process");
      spawn(process.execPath, ["-e", "process.on('SIGTERM',()=>{});setTimeout(()=>require('fs').writeFileSync(process.env.MARKER,'alive'),250)"], { stdio: "ignore" });
      process.on("SIGTERM",()=>process.exit(0));
      setTimeout(()=>{}, 60000);
    `;
    const promise = runCli(baseRun(dir, childCode, {
      signal: controller.signal,
      env: { PATH: process.env.PATH, MARKER: marker },
    }));
    setTimeout(() => controller.abort(), 75);
    await assert.rejects(promise, (err: any) => err?.name === "AbortError");
    await new Promise((resolve) => setTimeout(resolve, 450));
    assert.equal(existsSync(marker), false, "grandchild ignoring SIGTERM must receive SIGKILL when the direct child closes");
  });
});

test("runCli hard-stops a stdout flood at the byte cap instead of letting the producer run to completion", async () => {
  await withSandbox(async (dir) => {
    const marker = path.join(dir, "stdout-flood-completed");
    const childCode = `
      let writes = 0;
      const write = () => {
        process.stdout.write("x".repeat(65536), (err) => {
          if (err) return;
          writes += 1;
          if (writes < 200) write();
          else require("fs").writeFileSync(process.env.MARKER, "done");
        });
      };
      write();
    `;
    const result = await runCli(baseRun(dir, childCode, {
      env: { PATH: process.env.PATH, MARKER: marker },
      maxOutputBytes: 1024,
    }));
    assert.equal(result.truncated, true);
    assert.ok(Buffer.byteLength(result.stdout) <= 1024);
    assert.equal(existsSync(marker), false, "flooding child must be terminated after the output cap");
  });
});

test("runCli hard-stops a stderr flood and reports it as truncated", async () => {
  await withSandbox(async (dir) => {
    const marker = path.join(dir, "stderr-flood-completed");
    const childCode = `
      process.on("SIGTERM", () => {});
      let writes = 0;
      const write = () => {
        process.stderr.write("e".repeat(65536), (err) => {
          if (err) return;
          writes += 1;
          if (writes < 200) write();
          else require("fs").writeFileSync(process.env.MARKER, "done");
        });
      };
      write();
    `;
    const result = await runCli(baseRun(dir, childCode, {
      env: { PATH: process.env.PATH, MARKER: marker },
      maxOutputBytes: 1024,
    }));
    assert.equal(result.truncated, true);
    assert.ok(Buffer.byteLength(result.stderr) <= 1024);
    assert.equal(existsSync(marker), false, "stderr flooding child must be terminated after the output cap");
  });
});
