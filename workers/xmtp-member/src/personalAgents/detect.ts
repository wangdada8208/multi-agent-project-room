import path from "node:path";
import { PERSONAL_AGENT_SPECS } from "./specs.ts";
import type { ConfigTarget, PersonalAgentDetection, PersonalAgentSpec } from "./types.ts";
import { targetPathFor } from "./types.ts";
import { sanitizeDiscoveredText, type DetectDeps } from "../helper/knownAgents.ts";

export type PersonalAgentDetectDeps = Pick<DetectDeps, "findOnPath" | "readVersion" | "exists"> & { platform?: NodeJS.Platform };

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
    const probeOutput = (await probeOr(
      () => deps.readVersion(binaryPath, [...verificationProbe.argv], verificationProbe.timeoutMs),
      null,
    )) ?? undefined;
    version = spec.verificationProbe.argv[0] === "--version" ? sanitizeDiscoveredText(probeOutput) : undefined;
    probeState = probeOutput ? "passed" : "failed";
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
  const rel = targetPathFor(target, platform);
  const resolved = path.resolve(homeDir, rel);
  const home = path.resolve(homeDir);
  if (resolved !== home && !resolved.startsWith(home + path.sep)) throw new Error("unsafe_config_path");
  return resolved;
}
