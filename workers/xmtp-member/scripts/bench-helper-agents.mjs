#!/usr/bin/env node
import { spawn } from "node:child_process";
import { mkdtemp, readFile, rm, writeFile, mkdir } from "node:fs/promises";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const DEFAULT_RUNS = 10;
const HELPER_PORT = 8790;
const HELPER_ORIGIN = `http://127.0.0.1:${HELPER_PORT}`;

function usage() {
  return [
    "Usage: node scripts/bench-helper-agents.mjs [--side name=/path/to/xmtp-member]... [--runs 10] [--out result.json]",
    "Without --side, measures the repository copy that contains this script.",
  ].join("\n");
}

function parseArgs(argv) {
  const sides = [];
  let runs = DEFAULT_RUNS;
  let out = null;
  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    if (arg === "--side") {
      const value = argv[++i] ?? "";
      const eq = value.indexOf("=");
      if (eq <= 0) throw new Error("--side must be name=/path/to/xmtp-member");
      sides.push({ name: value.slice(0, eq), root: path.resolve(value.slice(eq + 1)) });
    } else if (arg === "--runs") {
      runs = Number(argv[++i]);
      if (!Number.isInteger(runs) || runs < 1) throw new Error("--runs must be a positive integer");
    } else if (arg === "--out") {
      out = path.resolve(argv[++i] ?? "");
    } else if (arg === "--help" || arg === "-h") {
      console.log(usage());
      process.exit(0);
    } else {
      throw new Error(`unknown argument: ${arg}`);
    }
  }
  if (sides.length === 0) {
    const scriptDir = path.dirname(fileURLToPath(import.meta.url));
    sides.push({ name: "current", root: path.resolve(scriptDir, "..") });
  }
  return { sides, runs, out };
}

function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function percentile(values, p) {
  if (values.length === 0) return null;
  const sorted = [...values].sort((a, b) => a - b);
  const rank = Math.ceil((p / 100) * sorted.length) - 1;
  return sorted[Math.max(0, Math.min(sorted.length - 1, rank))];
}

function stats(values) {
  const clean = values.filter((value) => Number.isFinite(value));
  if (clean.length === 0) return { count: 0, p50: null, p95: null, min: null, max: null };
  return {
    count: clean.length,
    p50: percentile(clean, 50),
    p95: percentile(clean, 95),
    min: Math.min(...clean),
    max: Math.max(...clean),
  };
}

function round(value) {
  return typeof value === "number" ? Math.round(value * 10) / 10 : value;
}

function roundStats(input) {
  return {
    count: input.count,
    p50: round(input.p50),
    p95: round(input.p95),
    min: round(input.min),
    max: round(input.max),
  };
}

async function rssKb(pid) {
  try {
    const text = await readFile(`/proc/${pid}/status`, "utf8");
    const match = text.match(/^VmRSS:\s+(\d+)\s+kB$/m);
    return match ? Number(match[1]) : null;
  } catch {
    return null;
  }
}

async function waitForExit(child, timeoutMs) {
  if (child.exitCode !== null || child.signalCode !== null) return;
  await new Promise((resolve) => {
    const timer = setTimeout(() => {
      try {
        child.kill("SIGKILL");
      } catch {
      }
      resolve();
    }, timeoutMs);
    child.once("exit", () => {
      clearTimeout(timer);
      resolve();
    });
  });
}

async function waitForListening(child, startedAt) {
  const deadline = startedAt + 10_000;
  while (performance.now() < deadline) {
    if (child.exitCode !== null) throw new Error(`helper exited with code ${child.exitCode}`);
    try {
      const res = await fetch(`${HELPER_ORIGIN}/api/hello`, {
        cache: "no-store",
        signal: AbortSignal.timeout(250),
      });
      if (res.ok) {
        await res.arrayBuffer();
        return performance.now() - startedAt;
      }
    } catch {
    }
    await sleep(10);
  }
  throw new Error("helper did not listen within 10s");
}

async function timedJson(pathname, options = {}) {
  const started = performance.now();
  let status = 0;
  let bytes = 0;
  let valid = false;
  let error = null;
  let itemCount = null;
  try {
    const res = await fetch(`${HELPER_ORIGIN}${pathname}`, {
      method: options.method ?? "GET",
      headers: options.headers ?? {},
      cache: "no-store",
      signal: AbortSignal.timeout(options.timeoutMs ?? 30_000),
    });
    status = res.status;
    const text = await res.text();
    bytes = Buffer.byteLength(text);
    try {
      const body = JSON.parse(text);
      itemCount = Array.isArray(body) ? body.length : null;
      valid = options.validate ? options.validate(body) : true;
    } catch {
      valid = false;
    }
  } catch (err) {
    error = err instanceof Error ? err.message : String(err);
  }
  return {
    ms: performance.now() - started,
    status,
    bytes,
    valid,
    error,
    itemCount,
  };
}

function isAgentList(body) {
  return Array.isArray(body);
}

function isDetectedAssistants(body) {
  return Boolean(body) && typeof body === "object" && Array.isArray(body.detected_assistants);
}

async function measureRun(side, runIndex) {
  const rootDir = await mkdtemp(path.join(os.tmpdir(), `mapr-helper-bench-${side.name}-`));
  let child = null;
  const stdout = [];
  const stderr = [];
  try {
    const startedAt = performance.now();
    child = spawn(process.execPath, [
      "--experimental-strip-types",
      path.join(side.root, "src", "cli.ts"),
      "up",
      "--hub",
      "http://127.0.0.1:9",
      "--dir",
      rootDir,
      "--no-browser",
      "--json",
    ], {
      shell: false,
      stdio: ["ignore", "pipe", "pipe"],
      env: { ...process.env, NO_COLOR: "1" },
    });
    child.stdout.on("data", (chunk) => {
      if (Buffer.concat(stdout).length < 32_768) stdout.push(Buffer.from(chunk));
    });
    child.stderr.on("data", (chunk) => {
      if (Buffer.concat(stderr).length < 32_768) stderr.push(Buffer.from(chunk));
    });

    const listeningMs = await waitForListening(child, startedAt);
    const firstAgents = await timedJson("/api/agents", { validate: isAgentList });
    const warmAgents = [];
    for (let i = 0; i < 5; i += 1) {
      warmAgents.push(await timedJson("/api/agents", { validate: isAgentList }));
    }
    const detectedAssistants = [];
    for (let i = 0; i < 3; i += 1) {
      detectedAssistants.push(await timedJson("/api/detected-assistants", { validate: isDetectedAssistants }));
    }
    const forcedRescan = await timedJson("/api/agents/rescan", {
      method: "POST",
      headers: { "X-MAPR-Owner": "1" },
      validate: isAgentList,
    });
    const postRescanAgents = await timedJson("/api/agents", { validate: isAgentList });
    const memoryKb = child.pid ? await rssKb(child.pid) : null;

    return {
      side: side.name,
      runIndex,
      listeningMs,
      firstAgentsMs: firstAgents.ms,
      firstAgentsStatus: firstAgents.status,
      firstAgentsBytes: firstAgents.bytes,
      firstAgentsCount: firstAgents.itemCount,
      firstAgentsValid: firstAgents.valid,
      warmAgentsMs: warmAgents.map((sample) => sample.ms),
      warmAgentsErrors: warmAgents.filter((sample) => sample.status !== 200 || !sample.valid).length,
      detectedAssistantsMs: detectedAssistants.map((sample) => sample.ms),
      detectedAssistantsErrors: detectedAssistants.filter((sample) => sample.status !== 200 || !sample.valid).length,
      forcedRescanMs: forcedRescan.ms,
      forcedRescanStatus: forcedRescan.status,
      forcedRescanCount: forcedRescan.itemCount,
      forcedRescanValid: forcedRescan.valid,
      postRescanAgentsMs: postRescanAgents.ms,
      postRescanAgentsStatus: postRescanAgents.status,
      postRescanAgentsValid: postRescanAgents.valid,
      memoryKb,
      errors: [firstAgents.error, forcedRescan.error].filter(Boolean),
    };
  } finally {
    if (child && child.exitCode === null && child.signalCode === null) {
      try {
        child.kill("SIGTERM");
      } catch {
      }
    }
    if (child) await waitForExit(child, 3_000);
    await rm(rootDir, { recursive: true, force: true });
    const err = child && child.exitCode !== null && child.exitCode !== 0
      ? new Error(`helper exited with code ${child.exitCode}: ${Buffer.concat(stderr).toString("utf8").slice(-1000)}`)
      : null;
    if (err) throw err;
  }
}

function summarizeSide(side, runs) {
  const rows = runs.filter((run) => run.side === side.name);
  const warmValues = rows.flatMap((run) => run.warmAgentsMs);
  const detectedValues = rows.flatMap((run) => run.detectedAssistantsMs);
  return {
    side: side.name,
    root: side.root,
    runs: rows.length,
    startToListeningMs: roundStats(stats(rows.map((run) => run.listeningMs))),
    firstAgentsMs: roundStats(stats(rows.map((run) => run.firstAgentsMs))),
    firstAgentsCount: roundStats(stats(rows.map((run) => run.firstAgentsCount))),
    warmAgentsMs: roundStats(stats(warmValues)),
    forcedRescanMs: roundStats(stats(rows.map((run) => run.forcedRescanMs))),
    forcedRescanCount: roundStats(stats(rows.map((run) => run.forcedRescanCount))),
    postRescanAgentsMs: roundStats(stats(rows.map((run) => run.postRescanAgentsMs))),
    detectedAssistantsMs: roundStats(stats(detectedValues)),
    memoryKb: roundStats(stats(rows.map((run) => run.memoryKb))),
    firstAgentsErrors: rows.filter((run) => run.firstAgentsStatus !== 200 || !run.firstAgentsValid).length,
    warmAgentsErrors: rows.reduce((sum, run) => sum + run.warmAgentsErrors, 0),
    forcedRescanErrors: rows.filter((run) => run.forcedRescanStatus !== 200 || !run.forcedRescanValid).length,
    postRescanErrors: rows.filter((run) => run.postRescanAgentsStatus !== 200 || !run.postRescanAgentsValid).length,
    detectedAssistantsErrors: rows.reduce((sum, run) => sum + run.detectedAssistantsErrors, 0),
  };
}

async function main() {
  const { sides, runs, out } = parseArgs(process.argv.slice(2));
  const results = [];
  const failures = [];
  for (let runIndex = 0; runIndex < runs; runIndex += 1) {
    for (const side of sides) {
      try {
        results.push(await measureRun(side, runIndex));
      } catch (err) {
        failures.push({
          side: side.name,
          runIndex,
          error: err instanceof Error ? err.message : String(err),
        });
      }
    }
  }
  const report = {
    startedAt: new Date().toISOString(),
    machine: {
      cpus: os.cpus().length,
      loadavg: os.loadavg(),
      node: process.version,
      platform: process.platform,
    },
    sides: sides.map((side) => summarizeSide(side, results)),
    runs: results,
    failures,
  };
  const text = `${JSON.stringify(report, null, 2)}\n`;
  if (out) {
    await mkdir(path.dirname(out), { recursive: true });
    await writeFile(out, text, "utf8");
  }
  process.stdout.write(text);
  if (failures.length > 0) process.exitCode = 1;
}

main().catch((err) => {
  console.error(err instanceof Error ? err.message : String(err));
  console.error(usage());
  process.exitCode = 1;
});
