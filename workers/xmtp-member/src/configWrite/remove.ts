import type { ConfigTarget, PersonalAgentSpec } from "../personalAgents/types.ts";
import { resolveWhitelistedPath } from "../personalAgents/detect.ts";
import { assertNoSymlinkWithin, atomicEditTextFile } from "./atomic.ts";
import { removeJsonServer } from "./jsonConfig.ts";
import { removeYamlServer } from "./yamlConfig.ts";
import { removeTomlServer } from "./tomlConfig.ts";
import { serverNameForSeat } from "./mcpTargets.ts";
import { ConfigWriteError, type ConfigWriteOutcome } from "./types.ts";

export async function removeMcpConfiguration(input: {
  spec: PersonalAgentSpec;
  target: ConfigTarget;
  seatId: string;
  homeDir: string;
  platform: NodeJS.Platform;
}): Promise<ConfigWriteOutcome> {
  if (!input?.target || typeof input.homeDir !== "string" || !input.homeDir || input.homeDir.includes("\0")) {
    throw new ConfigWriteError("unsafe_config_path");
  }
  const serverName = serverNameForSeat(input.seatId);
  const file = resolveWhitelistedPath(input.homeDir, input.target, input.platform);
  await assertNoSymlinkWithin(input.homeDir, file);
  const edited = await atomicEditTextFile(file, async (current) => {
    await assertNoSymlinkWithin(input.homeDir, file);
    if (current === null) return { action: "noop" as const };
    const target = input.target;
    let next: string;
    if (target.format === "json") next = removeJsonServer(current, target.serverPath, serverName);
    else if (target.format === "yaml") next = removeYamlServer(current, target.rootKey, serverName);
    else if (target.format === "toml") next = removeTomlServer(current, target.style, serverName);
    else throw new ConfigWriteError("invalid_mcp_target");
    return next === current ? { action: "noop" as const } : { action: "write" as const, text: next };
  }, { purgeBackupsAfterSuccess: true });
  return { changed: edited.changed, targetId: input.target.id, configLabel: input.target.label };
}
