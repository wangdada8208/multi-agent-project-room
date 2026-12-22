import type { ConfigTarget, PersonalAgentSpec } from "../personalAgents/types.ts";
import { resolveWhitelistedPath } from "../personalAgents/detect.ts";
import { assertNoSymlinkWithin, atomicEditTextFile } from "./atomic.ts";
import { removeJsonServer } from "./jsonConfig.ts";
import { removeYamlServer } from "./yamlConfig.ts";
import { removeTomlServer } from "./tomlConfig.ts";
import { serverNameForSeat } from "./mcpTargets.ts";
import type { ConfigWriteOutcome } from "./types.ts";

export async function removeMcpConfiguration(input: {
  spec: PersonalAgentSpec;
  target: ConfigTarget;
  seatId: string;
  homeDir: string;
  platform: NodeJS.Platform;
}): Promise<ConfigWriteOutcome> {
  const serverName = serverNameForSeat(input.seatId);
  const file = resolveWhitelistedPath(input.homeDir, input.target, input.platform);
  await assertNoSymlinkWithin(input.homeDir, file);
  const edited = await atomicEditTextFile(file, async (current) => {
    await assertNoSymlinkWithin(input.homeDir, file);
    if (current === null) return { action: "noop" as const };
    const target = input.target;
    const next = target.format === "json"
      ? removeJsonServer(current, target.serverPath, serverName)
      : target.format === "yaml"
        ? removeYamlServer(current, target.rootKey, serverName)
        : removeTomlServer(current, target.style, serverName);
    return next === current ? { action: "noop" as const } : { action: "write" as const, text: next };
  }, { purgeBackupsAfterSuccess: true });
  return { changed: edited.changed, targetId: input.target.id, configLabel: input.target.label };
}
