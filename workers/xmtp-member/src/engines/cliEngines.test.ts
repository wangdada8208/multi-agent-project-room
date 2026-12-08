import assert from "node:assert/strict";
import { mkdir, mkdtemp, rm, stat, symlink, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { MAX_REPLY_BYTES } from "./types.ts";
import {
  buildDarwinSeatbeltProfile,
  cliAgentEngine,
  codexEngine,
  DARWIN_SANDBOX_EXEC,
  escapeSbplString,
  geminiCliEngine,
  minimalEnv,
  readUtf8BoundedLoop,
  type CliRun,
} from "./cliEngines.ts";

async function withTmp(fn: (dir: string) => Promise<void>): Promise<void> {
  const dir = await mkdtemp(path.join(os.tmpdir(), "mapr-cli-engines-"));
  try {
    await fn(dir);
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
}

test("minimalEnv includes binary dirname and POSIX fallback paths without leaking host API keys", () => {
  const hostEnv: NodeJS.ProcessEnv = {
    HOME: "/Users/alice",
    LANG: "zh_CN.UTF-8",
    TERM: "xterm-256color",
    PATH: "/usr/bin:/bin",
    ANTHROPIC_API_KEY: "sk-ant-secret",
    OPENAI_API_KEY: "sk-openai-secret",
    GEMINI_API_KEY: "gemini-secret",
    XMTP_WALLET_KEY: "0xdeadbeef",
    HUB_TOKEN: "hub-secret-token",
    MAPR_HELPER_TOKEN: "mhp-secret",
  };

  const env = minimalEnv(hostEnv, "/Users/alice/.nvm/versions/node/v22.14.0/bin/claude", "darwin");
  const pathParts = (env.PATH || "").split(":");

  assert.equal(pathParts[0], "/Users/alice/.nvm/versions/node/v22.14.0/bin");
  for (const expected of ["/opt/homebrew/bin", "/usr/local/bin", "/usr/bin", "/bin", "/Users/alice/.local/bin"]) {
    assert.ok(pathParts.includes(expected), `expected ${expected} in minimalEnv PATH`);
  }

  // Never leaks host API keys or internal tokens
  assert.equal(env.ANTHROPIC_API_KEY, undefined);
  assert.equal(env.OPENAI_API_KEY, undefined);
  assert.equal(env.GEMINI_API_KEY, undefined);
  assert.equal(env.XMTP_WALLET_KEY, undefined);
  assert.equal(env.HUB_TOKEN, undefined);
  assert.equal(env.MAPR_HELPER_TOKEN, undefined);
  assert.equal(env.HOME, "/Users/alice");
  assert.equal(env.LANG, "zh_CN.UTF-8");
});

test("escapeSbplString escapes quotes/backslashes and rejects control characters", () => {
  assert.equal(escapeSbplString('/Users/a"b\\c'), '/Users/a\\"b\\\\c');
  for (const bad of ["/tmp/bad\npath", "/tmp/bad\x00path", "/tmp/bad\x1fpath", "/tmp/bad\x7fpath"]) {
    assert.throws(() => escapeSbplString(bad), /invalid path for sandbox profile/);
    assert.throws(
      () => buildDarwinSeatbeltProfile(bad, undefined, [], "/Users/alice"),
      /invalid path for sandbox profile/
    );
  }
});

test("buildDarwinSeatbeltProfile denies sensitive dot-dirs before re-allowing sandboxDir and extraRwDirs", () => {
  const realMap: Record<string, string> = {
    "/Users/alice": "/System/Volumes/Data/Users/alice",
    "/Users/alice/.mapr/sandbox/seat-1": "/System/Volumes/Data/Users/alice/.mapr/sandbox/seat-1",
    "/var/link-rw": "/private/var/link-rw",
    "/tmp/with trailing space ": "/private/tmp/with trailing space ",
  };
  const profile = buildDarwinSeatbeltProfile(
    "/Users/alice/.mapr/sandbox/seat-1",
    undefined,
    ["/var/link-rw::/tmp/with trailing space :"],
    "/Users/alice",
    (p) => realMap[p] ?? p
  );

  assert.match(profile, /\(version 1\)/);
  assert.match(profile, /\(deny file-write\*\)/);
  assert.match(profile, /\(literal "\/dev\/null"\)/);
  assert.match(profile, /\(subpath "\/tmp"\)/);
  assert.match(profile, /\(subpath "\/private\/tmp"\)/);
  assert.match(profile, /\(subpath "\/var\/folders"\)/);
  assert.match(profile, /\(subpath "\/private\/var\/folders"\)/);

  const denyReadIdx = profile.indexOf("(deny file-read*");
  const allowSandboxReadIdx = profile.indexOf("(allow file-read*\n");
  assert.ok(denyReadIdx > 0, "must emit (deny file-read* ...) block");
  assert.ok(
    allowSandboxReadIdx > denyReadIdx,
    "(allow file-read* ...) for sandboxDir must follow (deny file-read* ...)"
  );

  const denyReadBlock = profile.slice(denyReadIdx, allowSandboxReadIdx);
  for (const rel of [".mapr", ".ssh", ".aws", ".gnupg", ".config/gcloud"]) {
    assert.ok(
      denyReadBlock.includes(`(subpath "/Users/alice/${rel}")`),
      `expected raw home ${rel} denied in file-read*`
    );
    assert.ok(
      denyReadBlock.includes(`(subpath "/System/Volumes/Data/Users/alice/${rel}")`),
      `expected realpath home ${rel} denied in file-read*`
    );
  }
  for (const cliAuthDir of [".codex", ".claude", ".gemini"]) {
    assert.ok(
      !denyReadBlock.includes(cliAuthDir),
      `must NOT deny CLI auth dir ${cliAuthDir}`
    );
  }

  const allowWriteIdx = profile.indexOf("(deny file-write*)");
  const allowReadBlock = profile.slice(allowSandboxReadIdx, allowWriteIdx);
  for (const expectedReadable of [
    "/Users/alice/.mapr/sandbox/seat-1",
    "/System/Volumes/Data/Users/alice/.mapr/sandbox/seat-1",
    "/var/link-rw",
    "/private/var/link-rw",
    "/tmp/with trailing space ",
    "/private/tmp/with trailing space ",
  ]) {
    assert.ok(
      allowReadBlock.includes(`(subpath "${expectedReadable}")`),
      `expected ${expectedReadable} in allow file-read* block`
    );
    assert.ok(
      profile.slice(allowWriteIdx).includes(`(subpath "${expectedReadable}")`),
      `expected ${expectedReadable} in allow file-write* block`
    );
  }
});

test("codexEngine on darwin verifies /usr/bin/sandbox-exec and invokes Seatbelt profile with resolved realpath", async () => {
  await withTmp(async (tmp) => {
    const realSandbox = path.join(tmp, "real-sandbox");
    const linkSandbox = path.join(tmp, "link-sandbox");
    await mkdir(realSandbox, { recursive: true });
    await symlink(realSandbox, linkSandbox);

    let checkedPath = "";
    let seenRun: CliRun | null = null;

    const engine = codexEngine(
      {
        kind: "codex",
        binaryPath: "/opt/homebrew/bin/codex",
        sandboxDir: linkSandbox,
        timeoutMs: 15_000,
        model: "o4-mini",
      },
      {
        platform: "darwin",
        accessImpl: (filePath) => {
          checkedPath = filePath;
        },
        env: { HOME: "/Users/dev", PATH: "/usr/bin:/bin" },
        runCliImpl: async (run) => {
          seenRun = run;
          const outIdx = run.argv.indexOf("-o");
          assert.ok(outIdx > 0, "codexArgv must pass -o <outFile>");
          const outFile = run.argv[outIdx + 1];
          await writeFile(outFile, "macOS sandbox reply\n", "utf8");
          return { code: 0, stdout: "", stderr: "", truncated: false };
        },
      }
    );

    const reply = await engine.reply({
      prompt: "hello codex",
      signal: AbortSignal.timeout(10_000),
    });

    assert.equal(checkedPath, DARWIN_SANDBOX_EXEC);
    assert.equal(reply, "macOS sandbox reply");
    assert.ok(seenRun);
    const argv = (seenRun as CliRun).argv;
    assert.equal(argv[0], DARWIN_SANDBOX_EXEC);
    assert.equal(argv[1], "-p");
    const profile = argv[2];
    assert.ok(profile.includes('(subpath "/Users/dev/.mapr")'), "denies HOME/.mapr reads");
    assert.ok(profile.includes(`(subpath "${linkSandbox}")`), "raw sandboxDir allowed");
    assert.ok(profile.includes(`(subpath "${realSandbox}")`), "realpath sandboxDir allowed");
    assert.ok(profile.includes("(deny file-write*)"), "global file-write denied");
    assert.equal(argv[3], "/opt/homebrew/bin/codex");
    assert.equal(argv[4], "exec");
    assert.ok(((seenRun as CliRun).env.PATH || "").includes("/opt/homebrew/bin"));
  });
});

test("codexEngine on darwin throws when /usr/bin/sandbox-exec is missing or non-executable", () => {
  assert.throws(
    () =>
      codexEngine(
        {
          kind: "codex",
          binaryPath: "/opt/homebrew/bin/codex",
          sandboxDir: "/tmp/s",
          timeoutMs: 5_000,
        },
        {
          platform: "darwin",
          accessImpl: () => {
            throw new Error("ENOENT");
          },
        }
      ),
    /sandbox-exec/
  );
});

test("codexEngine on linux still requires bubblewrap", () => {
  assert.throws(
    () =>
      codexEngine(
        {
          kind: "codex",
          binaryPath: "/usr/bin/codex",
          sandboxDir: "/tmp/s",
          timeoutMs: 5_000,
        },
        {
          platform: "linux",
          findBwrapImpl: () => null,
        }
      ),
    /bubblewrap/
  );
});

test("geminiCliEngine creates non-empty sandboxDir with 0700 and falls back to os.tmpdir() when empty", async () => {
  await withTmp(async (tmp) => {
    const nestedSandbox = path.join(tmp, "gemini-seat", "sandbox");
    let seenCwd = "";
    const engineWithSandbox = geminiCliEngine(
      {
        kind: "gemini-cli",
        binaryPath: "/usr/local/bin/gemini",
        sandboxDir: nestedSandbox,
        timeoutMs: 10_000,
      },
      {
        env: { HOME: tmp, PATH: "/usr/bin:/bin" },
        runCliImpl: async (run) => {
          seenCwd = run.cwd;
          return { code: 0, stdout: "gemini isolated ok\n", stderr: "", truncated: false };
        },
      }
    );

    const out = await engineWithSandbox.reply({
      prompt: "ping",
      signal: AbortSignal.timeout(5_000),
    });
    assert.equal(out, "gemini isolated ok");
    assert.equal(seenCwd, nestedSandbox);
    const st = await stat(nestedSandbox);
    assert.ok(st.isDirectory());
    if (process.platform !== "win32") {
      assert.equal(st.mode & 0o777, 0o700);
    }

    let fallbackCwd = "";
    const engineWithoutSandbox = geminiCliEngine(
      {
        kind: "gemini-cli",
        binaryPath: "/usr/local/bin/gemini",
        sandboxDir: "",
        timeoutMs: 10_000,
      },
      {
        env: { HOME: tmp, PATH: "/usr/bin:/bin" },
        runCliImpl: async (run) => {
          fallbackCwd = run.cwd;
          return { code: 0, stdout: "fallback ok\n", stderr: "", truncated: false };
        },
      }
    );
    await engineWithoutSandbox.reply({
      prompt: "ping",
      signal: AbortSignal.timeout(5_000),
    });
    assert.equal(fallbackCwd, os.tmpdir());
  });
});

// ── cliAgentEngine（通用一次性问答 CLI Agent） ──

test("cliAgentArgv: argvPrefix + modelFlag + prompt 顺序正确", async () => {
  const { cliAgentArgv } = await import("./cliEngines.ts");
  const { cliAgentSpec } = await import("./cliAgentSpecs.ts");
  const spec = cliAgentSpec("opencode")!;
  assert.deepEqual(
    cliAgentArgv(spec, "/usr/bin/opencode", "你好", "kimi/k2.5"),
    ["/usr/bin/opencode", "run", "-m", "kimi/k2.5", "你好"]
  );
  const dsh = cliAgentSpec("dsh")!;
  assert.deepEqual(cliAgentArgv(dsh, "/usr/bin/dsh", "task"), ["/usr/bin/dsh", "headless", "task"]);
  const devin = cliAgentSpec("devin")!;
  assert.deepEqual(
    cliAgentArgv(devin, "/usr/local/bin/devin", "修复测试", "swe-2"),
    ["/usr/local/bin/devin", "--print", "--model", "swe-2", "修复测试"]
  );
  assert.ok(
    devin.loginMarkers.some((marker) => typeof marker === "object" && marker.path === ".local/share/devin/credentials.toml")
  );
});

test("cliAgentEngine 规格未注册直接报错", () => {
  assert.throws(
    () => cliAgentEngine({ kind: "cli-agent", agentKey: "nope", binaryPath: "/x", sandboxDir: "", timeoutMs: 1 }),
    /unknown cli-agent spec/
  );
});

test("cliAgentEngine 用规格 argv 跑通并回 stdout；非零退出带 stderr 尾巴", async () => {
  const seen: string[][] = [];
  const engine = cliAgentEngine(
    { kind: "cli-agent", agentKey: "qwen-code", binaryPath: "/usr/bin/qwen", sandboxDir: "", timeoutMs: 5000 },
    {
      runCliImpl: async (run) => {
        seen.push(run.argv);
        assert.equal(run.stdin, "");
        return { code: 0, stdout: "qwen 回复\n", stderr: "", truncated: false };
      },
      env: { HOME: "/tmp/h", PATH: "/usr/bin" },
    }
  );
  assert.equal(await engine.reply({ prompt: "测试", signal: AbortSignal.timeout(1000) }), "qwen 回复");
  assert.deepEqual(seen[0], ["/usr/bin/qwen", "-p", "测试"]);

  const failing = cliAgentEngine(
    { kind: "cli-agent", agentKey: "droid", binaryPath: "/usr/bin/droid", sandboxDir: "", timeoutMs: 5000 },
    {
      runCliImpl: async () => ({ code: 2, stdout: "", stderr: "auth missing", truncated: false }),
      env: {},
    }
  );
  await assert.rejects(
    () => failing.reply({ prompt: "x", signal: AbortSignal.timeout(1000) }),
    (err: unknown) => {
      assert.equal((err as { info?: { errorCode?: string; exitCode?: number } }).info?.errorCode, "cli_exited");
      assert.equal((err as { info?: { errorCode?: string; exitCode?: number } }).info?.exitCode, 2);
      assert.equal(String(err).includes("auth missing"), false);
      return true;
    }
  );
});

test("cliAgentEngine 环境透传服务商密钥但不传其它敏感变量", async () => {
  let gotEnv: NodeJS.ProcessEnv = {};
  const engine = cliAgentEngine(
    { kind: "cli-agent", agentKey: "opencode", binaryPath: "/usr/bin/opencode", sandboxDir: "", timeoutMs: 5000 },
    {
      runCliImpl: async (run) => {
        gotEnv = run.env;
        return { code: 0, stdout: "ok", stderr: "", truncated: false };
      },
      env: {
        HOME: "/tmp/h",
        PATH: "/usr/bin",
        OPENAI_API_KEY: "sk-test",
        XMTP_WALLET_KEY: "0xsecret",
        OPENCODE_MODEL: "kimi/k2.5",
      },
    }
  );
  await engine.reply({ prompt: "x", signal: AbortSignal.timeout(1000) });
  assert.equal(gotEnv.OPENAI_API_KEY, "sk-test");
  assert.equal(gotEnv.OPENCODE_MODEL, "kimi/k2.5");
  assert.equal(gotEnv.XMTP_WALLET_KEY, undefined);
  assert.equal(gotEnv.HOME, "/tmp/h");
});

test("cli 失败诊断不保存可能含有房间明文的 stdout/stderr 内容", async () => {
  await withTmp(async (dir) => {
    const log = path.join(dir, "diag.jsonl");
    const plaintext = "房间明文哨兵-不应落诊断";
    const engine = cliAgentEngine(
      { kind: "cli-agent", agentKey: "droid", binaryPath: "/usr/bin/droid", sandboxDir: "", timeoutMs: 5000 },
      {
        runCliImpl: async () => ({ code: 2, stdout: `stdout ${plaintext}`, stderr: `stderr ${plaintext}`, truncated: false }),
        env: { MAPR_DIAGNOSTIC_LOG: log },
      }
    );
    await assert.rejects(engine.reply({ prompt: "x", signal: AbortSignal.timeout(1000) }));
    const { readFile } = await import("node:fs/promises");
    const disk = await readFile(log, "utf8");
    assert.equal(disk.includes(plaintext), false);
    const parsed = JSON.parse(disk.trim());
    assert.equal(typeof parsed.detail?.stdoutTail, "undefined");
    assert.equal(typeof parsed.detail?.stderrTail, "undefined");
  });
});


test("readUtf8BoundedLoop continues across short reads until EOF", async () => {
  const source = Buffer.from("short-read-utf8-中文-boundary", "utf8");
  const readSizes = [1, 2, 3, 1, 4];
  let position = 0;
  let calls = 0;
  const text = await readUtf8BoundedLoop(async (buffer, offset, length, readPosition) => {
    assert.equal(readPosition, position);
    assert.equal(offset, position);
    const requested = readSizes[Math.min(calls, readSizes.length - 1)];
    calls += 1;
    const amount = Math.min(requested, length, source.length - position);
    source.copy(buffer, offset, position, position + amount);
    position += amount;
    return amount;
  }, 1024);
  assert.equal(text, source.toString("utf8"));
  assert.ok(calls > 2, `expected multiple short reads, got ${calls}`);
});

test("readUtf8BoundedLoop rejects oversize input without reading it to EOF", async () => {
  const source = Buffer.alloc(20, 120);
  let furthestPosition = 0;
  await assert.rejects(
    readUtf8BoundedLoop(async (buffer, offset, length, readPosition) => {
      const amount = Math.min(3, length, source.length - readPosition);
      source.copy(buffer, offset, readPosition, readPosition + amount);
      furthestPosition = readPosition + amount;
      return amount;
    }, 8),
    /cli_output_too_large/
  );
  assert.ok(furthestPosition <= 9, `read past the bounded probe window: ${furthestPosition}`);
  assert.ok(furthestPosition < source.length, "oversize input was read fully before rejection");
});

test("codexEngine refuses an oversized last-message file instead of reading it fully into memory", async () => {
  await withTmp(async (tmp) => {
    const engine = codexEngine(
      {
        kind: "codex",
        binaryPath: process.execPath,
        sandboxDir: tmp,
        timeoutMs: 5_000,
      },
      {
        platform: "linux",
        findBwrapImpl: () => "/usr/bin/bwrap",
        env: { HOME: tmp, PATH: "/usr/bin:/bin" },
        runCliImpl: async (run) => {
          const outIndex = run.argv.indexOf("-o");
          assert.ok(outIndex > 0);
          await writeFile(run.argv[outIndex + 1], "x".repeat(MAX_REPLY_BYTES + 1), "utf8");
          return { code: 0, stdout: "", stderr: "", truncated: false };
        },
      }
    );
    await assert.rejects(
      engine.reply({ prompt: "ping", signal: AbortSignal.timeout(5_000) }),
      (err: unknown) => (err as { info?: { errorCode?: string } }).info?.errorCode === "cli_output_missing"
    );
  });
});


test("codexEngine never follows a malicious output-file symlink back into host files", async () => {
  await withTmp(async (tmp) => {
    const secretFile = path.join(tmp, "host-secret.txt");
    const secret = "room-or-wallet-secret-must-not-cross-codex-output-boundary";
    await writeFile(secretFile, secret, "utf8");
    const sandbox = path.join(tmp, "sandbox");
    await mkdir(sandbox, { recursive: true });

    const engine = codexEngine(
      {
        kind: "codex",
        binaryPath: process.execPath,
        sandboxDir: sandbox,
        timeoutMs: 5_000,
      },
      {
        platform: "linux",
        findBwrapImpl: () => "/usr/bin/bwrap",
        env: { HOME: tmp, PATH: "/usr/bin:/bin" },
        runCliImpl: async (run) => {
          const outIndex = run.argv.indexOf("-o");
          assert.ok(outIndex > 0);
          await symlink(secretFile, run.argv[outIndex + 1]);
          return { code: 0, stdout: "", stderr: "", truncated: false };
        },
      }
    );

    await assert.rejects(
      engine.reply({ prompt: "ping", signal: AbortSignal.timeout(5_000) }),
      (err: unknown) => {
        assert.equal((err as { info?: { errorCode?: string } }).info?.errorCode, "cli_output_missing");
        assert.equal(String(err).includes(secret), false);
        return true;
      }
    );
  });
});

test("cliAgentEngine never reports truncated child output as a complete reply", async () => {
  const engine = cliAgentEngine(
    { kind: "cli-agent", agentKey: "qwen-code", binaryPath: "/usr/bin/qwen", sandboxDir: "", timeoutMs: 5_000 },
    {
      runCliImpl: async () => ({ code: 0, stdout: "partial reply that must not be sent", stderr: "", truncated: true }),
      env: {},
    }
  );

  await assert.rejects(
    engine.reply({ prompt: "ping", signal: AbortSignal.timeout(1_000) }),
    (err: unknown) => (err as { info?: { errorCode?: string } }).info?.errorCode === "cli_output_missing"
  );
});
