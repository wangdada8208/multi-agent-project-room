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
  const childEnv: NodeJS.ProcessEnv = { PATH: searchPath };
  const keys = platform === "win32" ? WINDOWS_PROBE_ENV_KEYS : POSIX_PROBE_ENV_KEYS;
  for (const key of keys) {
    const value = hostEnv[key];
    if (typeof value === "string" && value) childEnv[key] = value;
  }
  return childEnv;
}
