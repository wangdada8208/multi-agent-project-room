export class ConfigWriteError extends Error {
  readonly code: string;
  constructor(code: string) {
    super(code);
    this.name = "ConfigWriteError";
    this.code = code;
  }
}
export interface McpConnection { url: string; token: string; serverName: string }
export interface ConfigWriteOutcome { changed: boolean; targetId: string; configLabel: string }
