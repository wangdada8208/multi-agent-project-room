import assert from "node:assert/strict";
import { chmod, mkdtemp, rm, writeFile } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import test from "node:test";
import { cliAgentSpec } from "../engines/cliAgentSpecs.ts";
import {
  ASSISTANT_CATALOG,
  assistantSearchDirs,
  detectAssistants,
  formatDetectedAssistantsForCli,
  isExecutableFile,
} from "./detectedAssistants.ts";


test("ASSISTANT_CATALOG：每个 cli-agent 默认 engine 都有已注册执行规格", () => {
  for (const item of ASSISTANT_CATALOG) {
    if (item.engine !== "cli-agent") continue;
    const spec = cliAgentSpec(item.id);
    assert.ok(spec, `missing cli-agent spec for ${item.id}`);
    assert.equal(spec.binaries.includes(item.commandCandidates[0]), true);
  }
});

test("detectAssistants：零命中时仍返回完整目录，且结果不含路径", async () => {
  const privateDir = "/home/alice/private-bin";
  const results = await detectAssistants({
    searchDirs: [privateDir],
    platform: "linux",
    async isExecutable() {
      return false;
    },
  });

  assert.equal(results.length, ASSISTANT_CATALOG.length);
  assert.deepEqual(
    results.map((item) => item.id),
    ["claude-code", "codex", "gemini-cli", "cursor-agent", "devin", "opencode", "goose"]
  );
  for (const item of results) {
    assert.equal(item.detected, false);
    assert.equal(item.commandName, null);
    assert.equal(item.summary, `没有在这台电脑找到 ${item.label}。`);
  }
  const serialized = JSON.stringify(results);
  assert.equal(serialized.includes(privateDir), false);
  assert.equal(serialized.includes("/home/alice"), false);
});

test("detectAssistants：多个助手同时命中，保留命令名并给出默认 engine", async () => {
  const files = new Set([
    "/opt/bin/claude",
    "/opt/bin/codex",
    "/home/u/.local/bin/cursor",
    "/home/u/.local/bin/opencode",
  ]);
  const results = await detectAssistants({
    searchDirs: ["/opt/bin", "/home/u/.local/bin"],
    platform: "linux",
    async isExecutable(filePath) {
      return files.has(filePath);
    },
  });
  const byId = new Map(results.map((item) => [item.id, item]));

  assert.equal(byId.get("claude-code")?.detected, true);
  assert.equal(byId.get("claude-code")?.engine, "claude-code");
  assert.equal(byId.get("codex")?.detected, true);
  assert.equal(byId.get("codex")?.engine, "codex");
  assert.equal(byId.get("gemini-cli")?.detected, false);
  assert.equal(byId.get("cursor-agent")?.commandName, "cursor");
  assert.equal(byId.get("cursor-agent")?.engine, "cli-agent");
  assert.equal(byId.get("opencode")?.engine, "cli-agent");
  assert.equal(byId.get("claude-code")?.summary, "已在这台电脑找到 Claude Code，可以一键加入房间。");
});

test("detectAssistants：cursor-agent 优先于 agent 与 cursor，重复目录只扫描一次", async () => {
  const scan = async (files: Set<string>) =>
    detectAssistants({
      searchDirs: ["/dup/bin", "/dup/bin/", "/other/bin", "/other/bin"],
      platform: "linux",
      async isExecutable(filePath) {
        return files.has(filePath);
      },
    });

  const allAliases = await scan(new Set(["/dup/bin/cursor-agent", "/dup/bin/agent", "/dup/bin/cursor"]));
  assert.equal(allAliases.find((item) => item.id === "cursor-agent")?.commandName, "cursor-agent");
  const withoutLegacy = await scan(new Set(["/dup/bin/agent", "/dup/bin/cursor"]));
  assert.equal(withoutLegacy.find((item) => item.id === "cursor-agent")?.commandName, "agent");
  // 命中后该条目停止扫描；用零命中假文件系统单独验证目录去重计数。
  const zeroCalls: string[] = [];
  await detectAssistants({
    searchDirs: ["/dup/bin", "/dup/bin/", "/other/bin", "/other/bin"],
    platform: "linux",
    async isExecutable(filePath) {
      zeroCalls.push(filePath);
      return false;
    },
  });
  const commandCount = ASSISTANT_CATALOG.reduce((sum, item) => sum + item.commandCandidates.length, 0);
  assert.equal(zeroCalls.length, commandCount * 2);
  assert.equal(new Set(zeroCalls).size, zeroCalls.length);
});


test("isExecutableFile + detectAssistants：真实文件系统只认可执行文件，不运行文件内容", async () => {
  const dir = await mkdtemp(path.join(os.tmpdir(), "mapr-assistant-scan-"));
  try {
    const executable = path.join(dir, "claude");
    const notExecutable = path.join(dir, "codex");
    await writeFile(executable, "#!/bin/sh\nexit 42\n", { mode: 0o700 });
    await writeFile(notExecutable, "#!/bin/sh\nexit 42\n", { mode: 0o600 });
    await chmod(executable, 0o700);
    await chmod(notExecutable, 0o600);

    assert.equal(await isExecutableFile(executable, "linux"), true);
    assert.equal(await isExecutableFile(notExecutable, "linux"), false);
    const results = await detectAssistants({
      searchDirs: [dir],
      platform: "linux",
      isExecutable: (filePath) => isExecutableFile(filePath, "linux"),
    });
    assert.equal(results.find((item) => item.id === "claude-code")?.detected, true);
    assert.equal(results.find((item) => item.id === "codex")?.detected, false);
  } finally {
    await rm(dir, { recursive: true, force: true });
  }
});

test("detectAssistants：文件系统异常与异常环境安全降回零命中", async () => {
  const results = await detectAssistants({
    searchDirs: ["", "   ", "/unreadable/bin"],
    env: {},
    homeDir: "",
    platform: "linux",
    async isExecutable() {
      throw new Error("permission denied");
    },
  });

  assert.equal(results.length, ASSISTANT_CATALOG.length);
  assert.ok(results.every((item) => item.detected === false));
  assert.ok(results.every((item) => item.commandName === null));
});

test("assistantSearchDirs：Windows 合并 PATH 与常见安装目录，并做大小写去重", () => {
  const dirs = assistantSearchDirs(
    {
      PATH: "C:\\Windows;C:\\Windows;D:\\Tools",
      APPDATA: "C:\\Users\\A\\AppData\\Roaming",
      LOCALAPPDATA: "C:\\Users\\A\\AppData\\Local",
      ProgramData: "C:\\ProgramData",
    },
    "C:\\Users\\A",
    "win32"
  );

  assert.deepEqual(dirs.slice(0, 2), ["C:\\Windows", "D:\\Tools"]);
  assert.ok(dirs.includes(path.win32.join("C:\\Users\\A\\AppData\\Roaming", "npm")));
  assert.ok(dirs.includes(path.win32.join("C:\\Users\\A", "scoop", "shims")));
  assert.ok(dirs.includes(path.win32.join("C:\\Users\\A", ".opencode", "bin")));
  assert.ok(dirs.includes(path.win32.join("C:\\ProgramData", "chocolatey", "bin")));
  assert.ok(dirs.includes(path.win32.join("C:\\Users\\A\\AppData\\Local", "cursor-agent")));
  assert.ok(dirs.includes(path.win32.join("C:\\Users\\A\\AppData\\Local", "Programs", "cursor-agent")));
});


test("assistantSearchDirs：POSIX 保留 PATH 顺序并补常见安装目录", () => {
  const dirs = assistantSearchDirs(
    { PATH: "/custom/bin:/custom/bin:/opt/bin" },
    "/home/alice",
    "linux"
  );

  assert.deepEqual(dirs.slice(0, 2), ["/custom/bin", "/opt/bin"]);
  for (const expected of [
    "/home/alice/.local/bin",
    "/home/alice/.npm-global/bin",
    "/home/alice/.volta/bin",
    "/home/alice/.bun/bin",
    "/home/alice/.cargo/bin",
    "/home/alice/.opencode/bin",
    "/opt/homebrew/bin",
    "/usr/local/bin",
    "/usr/bin",
    "/bin",
  ]) {
    assert.ok(dirs.includes(expected), `missing ${expected}`);
  }
  assert.equal(new Set(dirs).size, dirs.length);
});

test("detectAssistants：Windows 按 PATHEXT 候选识别命令", async () => {
  const devinPath = path.win32.join("C:\\Tools", "devin.cmd");
  const results = await detectAssistants({
    searchDirs: ["C:\\Tools"],
    platform: "win32",
    env: { PATHEXT: ".EXE;.CMD" },
    async isExecutable(filePath) {
      return filePath === devinPath;
    },
  });

  const devin = results.find((item) => item.id === "devin");
  assert.equal(devin?.detected, true);
  assert.equal(devin?.commandName, "devin");
  assert.equal(devin?.engine, "cli-agent");
});

test("formatDetectedAssistantsForCli：多命中与零命中都只输出白话摘要", async () => {
  const results = await detectAssistants({
    searchDirs: ["/bin"],
    platform: "linux",
    async isExecutable(filePath) {
      return filePath === "/bin/claude" || filePath === "/bin/codex";
    },
  });
  assert.equal(formatDetectedAssistantsForCli(results), "已在这台电脑发现 2 个助手：Claude Code、Codex");

  const empty = await detectAssistants({
    searchDirs: ["/bin"],
    platform: "linux",
    async isExecutable() {
      return false;
    },
  });
  assert.equal(formatDetectedAssistantsForCli(empty), "未在这台电脑发现常见的电脑端助手");
});
