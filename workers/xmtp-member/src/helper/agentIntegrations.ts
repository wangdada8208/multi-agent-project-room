import path from "node:path";
import { HelperHttpError } from "./helperHttpError.ts";
import { detectOnePersonalAgent, detectPersonalAgents, type PersonalAgentDetectDeps } from "../personalAgents/detect.ts";
import { PERSONAL_AGENT_SPEC_BY_KEY } from "../personalAgents/specs.ts";
import type { AgentIntegrationView, AgentIntegrationWriteResult, ConfigFormat, PersonalAgentSpec } from "../personalAgents/types.ts";
import { targetPathFor } from "../personalAgents/types.ts";
import { assertNoSymlinkWithin, readConfigTextIfSafe } from "../configWrite/atomic.ts";
import { jsonHasManagedServer } from "../configWrite/jsonConfig.ts";
import { yamlHasManagedServer } from "../configWrite/yamlConfig.ts";
import { tomlHasManagedServer } from "../configWrite/tomlConfig.ts";
import { installMcpConfiguration, readMcpConnection, writableTarget } from "../configWrite/install.ts";
import { removeMcpConfiguration } from "../configWrite/remove.ts";
import { ConfigWriteError } from "../configWrite/types.ts";
import { renderPersonalAgentSnippet, type AgentIntegrationSnippet } from "../configWrite/snippets.ts";

export interface AgentIntegrationServiceOptions {
  rootDir: string;
  homeDir: string;
  platform?: NodeJS.Platform;
  detectDeps: PersonalAgentDetectDeps;
}
export interface AgentIntegrationService {
  list(): Promise<AgentIntegrationView[]>;
  install(key: string, body: unknown): Promise<AgentIntegrationWriteResult>;
  remove(key: string, body: unknown): Promise<AgentIntegrationWriteResult>;
  probe(key: string): Promise<{ key: string; detected: boolean; probeState: string; detail: string }>;
  snippet(key: string): Promise<AgentIntegrationSnippet>;
}

function specFor(key: string): PersonalAgentSpec {
  const spec = PERSONAL_AGENT_SPEC_BY_KEY.get(key);
  if (!spec) throw new HelperHttpError(404, "agent_not_found");
  return spec;
}
function formatOf(spec: PersonalAgentSpec): ConfigFormat {
  if (spec.registration.mode === "copy-only") return "copy-only";
  return spec.configTargets[0]?.format ?? "copy-only";
}
function actionsOf(spec: PersonalAgentSpec): AgentIntegrationView["supportedActions"] {
  return spec.registration.mode === "file-first" ? ["install-mcp", "remove-mcp", "copy-config"] : ["copy-config"];
}
async function configured(spec: PersonalAgentSpec, homeDir: string, platform: NodeJS.Platform): Promise<boolean> {
  const target = spec.configTargets[0];
  if (!target) return false;
  try {
    const file = path.resolve(homeDir, targetPathFor(target, platform));
    await assertNoSymlinkWithin(homeDir, file);
    const text = await readConfigTextIfSafe(file);
    if (target.format === "json") return jsonHasManagedServer(text, target.serverPath);
    if (target.format === "yaml") return yamlHasManagedServer(text, target.rootKey);
    return tomlHasManagedServer(text, target.style);
  } catch { return false; }
}
const MAGIC_BODY_KEYS = new Set(["__proto__", "constructor", "prototype"]);
function isPlainBody(body: unknown): body is Record<string, unknown> {
  if (!body || typeof body !== "object" || Array.isArray(body)) return false;
  const proto = Object.getPrototypeOf(body);
  return proto === Object.prototype || proto === null;
}
function seatIdFromBody(body: unknown): string {
  if (!body || typeof body !== "object" || Array.isArray(body) || !Object.hasOwn(body, "seatId") || typeof (body as any).seatId !== "string") throw new HelperHttpError(400, "seat_id_required");
  const seatId = (body as any).seatId;
  if (MAGIC_BODY_KEYS.has(seatId)) throw new HelperHttpError(400, "invalid_seat_id");
  if (!/^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$/.test(seatId)) throw new HelperHttpError(400, "invalid_seat_id");
  return seatId;
}
function requireConfirmation(body: unknown): void {
  if (!isPlainBody(body)) throw new HelperHttpError(400, "confirmation_required");
  if (!body || typeof body !== "object" || !Object.hasOwn(body, "confirm") || (body as any).confirm !== true) throw new HelperHttpError(400, "confirmation_required");
  if ("method" in body && (body as any).method !== "auto") throw new HelperHttpError(400, "unsupported_method");
}
function configError(err: unknown): never {
  if (err instanceof ConfigWriteError) {
    const status = err.code === "copy_only" || err.code === "unsupported_agent" ? 409 : err.code === "mcp_connection_unavailable" ? 409 : 422;
    throw new HelperHttpError(status, err.code);
  }
  throw new HelperHttpError(500, "agent_integration_failed");
}

export function createAgentIntegrationService(options: AgentIntegrationServiceOptions): AgentIntegrationService {
  const platform = options.platform ?? process.platform;
  const stateDirFor = (seatId: string) => path.join(options.rootDir, "seats", seatId, "state");
  const detectionFor = async (spec: PersonalAgentSpec) => detectOnePersonalAgent(spec, options.detectDeps);
  return {
    async list() {
      const detections = await detectPersonalAgents(options.detectDeps);
      return Promise.all(detections.map(async (det) => {
        const spec = specFor(det.key);
        const copyOnly = spec.registration.mode === "copy-only";
        const hasConfig = !copyOnly && await configured(spec, options.homeDir, platform);
        const integrationState = copyOnly ? "copy-only" : hasConfig
          ? det.probeState === "failed" ? "configured-but-probe-failed" : "configured"
          : "not-configured";
        return {
          key: spec.key,
          displayName: spec.displayName,
          detected: det.detected,
          loginState: det.loginState,
          integrationState,
          supportedActions: actionsOf(spec),
          configFormat: formatOf(spec),
        } satisfies AgentIntegrationView;
      }));
    },
    async install(key, body) {
      const spec = specFor(key);
      const seatId = seatIdFromBody(body);
      requireConfirmation(body);
      try {
        const target = writableTarget(spec, platform);
        const connection = await readMcpConnection(stateDirFor(seatId), seatId);
        await installMcpConfiguration({ spec, target, connection, homeDir: options.homeDir, platform });
        const det = await detectionFor(spec);
        return { key: spec.key, seatId, configured: true, method: "file", probeState: det.probeState, detail: det.probeState === "failed" ? "配置已写入，但本机探针未通过" : "配置已写入" };
      } catch (err) { configError(err); }
    },
    async remove(key, body) {
      const spec = specFor(key);
      const seatId = seatIdFromBody(body);
      requireConfirmation(body);
      try {
        const target = writableTarget(spec, platform);
        await removeMcpConfiguration({ spec, target, seatId, homeDir: options.homeDir, platform });
        return { key: spec.key, seatId, configured: false, method: "file", probeState: "unavailable", detail: "本席位的配置块已移除" };
      } catch (err) { configError(err); }
    },
    async snippet(key) {
      return renderPersonalAgentSnippet(specFor(key), platform);
    },
    async probe(key) {
      const spec = specFor(key);
      const det = await detectionFor(spec);
      return { key: spec.key, detected: det.detected, probeState: det.probeState, detail: det.probeState === "passed" ? "本机探针通过" : det.probeState === "failed" ? "本机探针未通过" : "该产品没有无副作用探针" };
    },
  };
}
