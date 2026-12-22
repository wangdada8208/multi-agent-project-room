const POSIX_PROBE_ENV_KEYS = ["HOME", "USER", "LOGNAME", "LANG", "LC_ALL", "TMPDIR"] as const;
const WINDOWS_PROBE_ENV_KEYS = [
  "SystemRoot",
  "windir",
  "ComSpec",
  "PATHEXT",
  "USERPROFILE",
  "APPDATA",
  "LOCALAPPDATA",
  "HOMEDRIVE",
  "HOMEPATH",
] as const;

export function probeChildEnv(
  searchPath: string,
  hostEnv: NodeJS.ProcessEnv,
  platform: NodeJS.Platform
): NodeJS.ProcessEnv {
  if (typeof searchPath === "string" && /[\r\n]/.test(searchPath)) throw new Error("invalid_probe_search_path");
  if (typeof searchPath !== "string" || searchPath.includes("\0")) throw new Error("invalid_probe_search_path");
  const childEnv: NodeJS.ProcessEnv = { PATH: searchPath };
  if (!hostEnv || typeof hostEnv !== "object") return childEnv;
  const keys = platform === "win32" ? WINDOWS_PROBE_ENV_KEYS : POSIX_PROBE_ENV_KEYS;
  for (const key of keys) {
    const value = Object.hasOwn(hostEnv, key) ? hostEnv[key] : undefined;
    if (typeof value === "string" && value && !value.includes("\0")) childEnv[key] = value;
  }
  if (Array.isArray(hostEnv)) return { PATH: searchPath };
  stripLineBreakEnv(childEnv);
  return childEnv;
}

function stripLineBreakEnv(env: NodeJS.ProcessEnv): void {
  for (const key of Object.keys(env)) {
    const value = env[key];
    if (typeof value === "string" && /[\r\n]/.test(value)) delete env[key];
  }
}
