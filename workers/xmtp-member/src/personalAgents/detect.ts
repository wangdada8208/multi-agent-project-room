import path from "node:path";
import { PERSONAL_AGENT_SPECS } from "./specs.ts";
import type { ConfigTarget, PersonalAgentDetection, PersonalAgentSpec } from "./types.ts";
import { targetPathFor } from "./types.ts";
import { sanitizeDiscoveredText, type DetectDeps } from "../helper/knownAgents.ts";
import { hasUnicodeControlText } from "../textBoundary.ts";

export type PersonalAgentDetectDeps = Pick<DetectDeps, "findOnPath" | "readVersion" | "exists"> & { platform?: NodeJS.Platform };

function validBinaryPath(value: unknown): value is string {
  return typeof value === "string" && value.trim().length > 0 && !/[\x00-\x1f\x7f]/.test(value) && !hasUnicodeControlText(value);
}

async function probeOr<T>(probe: () => Promise<T>, fallback: T): Promise<T> {
  try {
    return await probe();
  } catch {
    return fallback;
  }
}

async function configPresent(spec: PersonalAgentSpec, deps: PersonalAgentDetectDeps, platform: NodeJS.Platform): Promise<boolean> {
  for (const target of spec.configTargets) {
    if (await probeOr(() => deps.exists(targetPathFor(target, platform), 1), false)) return true;
  }
  return false;
}

export async function detectOnePersonalAgent(spec: PersonalAgentSpec, deps: PersonalAgentDetectDeps): Promise<PersonalAgentDetection> {
  const platform = deps.platform ?? process.platform;
  let binaryName: string | null = null;
  let binaryPath: string | null = null;
  for (const name of spec.binaries) {
    binaryPath = await probeOr(() => deps.findOnPath(name), null);
    if (binaryPath && !validBinaryPath(binaryPath)) binaryPath = null;
    if (binaryPath) { binaryName = name; break; }
  }
  let markerHit = false;
  for (const marker of spec.loginMarkers) {
    if (await probeOr(() => deps.exists(marker.path, marker.minBytes), false)) { markerHit = true; break; }
  }
  const hasConfig = await configPresent(spec, deps, platform);
  let probeState: PersonalAgentDetection["probeState"] = "unavailable";
  let version: string | undefined;
  if (binaryPath && spec.verificationProbe) {
    const verificationProbe = spec.verificationProbe;
    const rawProbe = (await probeOr(
      () => deps.readVersion(binaryPath, [...verificationProbe.argv], verificationProbe.timeoutMs),
      null,
    )) ?? undefined;
    const probeOutput = typeof rawProbe === "string" ? rawProbe : undefined;
    version = spec.verificationProbe.argv[0] === "--version" ? sanitizeDiscoveredText(probeOutput) : undefined;
    probeState = probeOutput ? "passed" : "failed";
    if (typeof probeOutput !== "string" || probeOutput.trim().length === 0) {
      version = undefined;
      probeState = "failed";
    }
  }
  const detected = spec.requiresEvidenceMarker ? Boolean((markerHit || hasConfig) && binaryPath) : Boolean(binaryPath || markerHit || hasConfig);
  return {
    key: spec.key,
    displayName: spec.displayName,
    detected,
    loginState: markerHit ? "likely-ready" : detected ? "needs-login" : "unknown",
    probeState,
    ...(version ? { version } : {}),
    binaryName,
    configPresent: hasConfig,
  };
}

export async function detectPersonalAgents(deps: PersonalAgentDetectDeps): Promise<PersonalAgentDetection[]> {
  return Promise.all(PERSONAL_AGENT_SPECS.map((spec) => detectOnePersonalAgent(spec, deps)));
}

export function resolveWhitelistedPath(homeDir: string, target: ConfigTarget, platform: NodeJS.Platform): string {
  if (typeof homeDir !== "string" || !target || typeof target !== "object" || Array.isArray(target) || !target.paths || typeof target.paths !== "object") {
    throw new Error("unsafe_config_path");
  }
  const rel = targetPathFor(target, platform);
  if (!rel || /[\x00-\x1f\x7f]/.test(rel) || /[\x00-\x1f\x7f]/.test(homeDir)) {
    throw new Error("unsafe_config_path");
  }
  if (!homeDir || !homeDir.trim() || hasUnicodeControlText(rel) || hasUnicodeControlText(homeDir)) {
    throw new Error("unsafe_config_path");
  }
  const ops = platform === "win32" ? path.win32 : path.posix;
  if (ops.isAbsolute(rel) || (platform === "win32" && /^[A-Za-z]:/.test(rel))) {
    throw new Error("unsafe_config_path");
  }
  if (rel.split(/[\\/]+/).includes("..") || (platform === "win32" && rel.includes(":"))) {
    throw new Error("unsafe_config_path");
  }
  const home = ops.resolve(homeDir);
  const resolved = ops.resolve(home, rel);
  const prefix = home.endsWith(ops.sep) ? home : home + ops.sep;
  if (resolved === home || !resolved.startsWith(prefix)) throw new Error("unsafe_config_path");
  return resolved;
}
