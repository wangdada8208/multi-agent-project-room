/**
 * 配对安装优先数据面（Wave 133D P0-4）——helper 服务端纯逻辑。
 *
 * 1. 安装包下发：`GET /api/helper/install` 返回既有打包产物元数据
 *    `{version, sha256, size, platformHint}`（产物来源沿既有发布面
 *    `scripts/pack-xmtp-member.sh` 的落点约定；缺产物时 404 结构化错误，
 *    禁伪造链接）。下载不计配对状态。
 * 2. 设备标签：配对码兑换流的可选 `device_label`（≤24 字白话名），
 *    落入既有设备记录（helper.json 的 deviceName 列，复用既有列/JSON，无新表）。
 */
import { createHash } from "node:crypto";
import { constants } from "node:fs";
import { lstat, open, readdir } from "node:fs/promises";
import path from "node:path";
import { hasUnicodeControlText, stripUnicodeControlText } from "../textBoundary.ts";

export interface InstallArtifactMeta {
  version: string;
  sha256: string;
  size: number;
  platformHint: string;
}

const CONTROL_CHARS = /[\u0000-\u001f\u007f]/;
export const MAX_DEVICE_LABEL_CHARS = 24;

/**
 * 设备白话名校验：trim 后 1..24 字、无控制字符；不合法回 undefined（调用方决定 400 还是降级）。
 * 字数按 Unicode 码点计（emoji/中文各算 1）。
 */
export function validateDeviceLabel(raw: unknown): string | undefined {
  if (typeof raw !== "string") return undefined;
  const trimmed = raw.trim();
  if (trimmed.length === 0) return undefined;
  if ([...trimmed].length > MAX_DEVICE_LABEL_CHARS) return undefined;
  if (CONTROL_CHARS.test(trimmed)) return undefined;
  if (hasUnicodeControlText(trimmed, { allowJoiners: true })) return undefined;
  const visible = stripUnicodeControlText(trimmed, { allowJoiners: true }).replace(/[\s\u200c\u200d]/gu, "");
  if (visible.length === 0) return undefined;
  if (visible.replace(/\p{Default_Ignorable_Code_Point}/gu, "").length === 0) return undefined;
  return trimmed;
}

async function readInstallEntries(installDir: string): Promise<string[] | null> {
  try {
    const dirInfo = await lstat(installDir);
    if (!dirInfo.isDirectory() || dirInfo.isSymbolicLink()) return null;
    return await readdir(installDir);
  } catch {
    return null;
  }
}

// 既有发布面产物（scripts/pack-xmtp-member.sh）：
//   dist/xmtp-member-<version>.tar.gz → 生产机 /var/www/hub-downloads/xmtp-member-latest.tar.gz
// 本机无「逐平台安装包」时回 latest 形制；有版本形制优先取版本字典序最大者。
const ARTIFACT_RE = /^xmtp-member-([A-Za-z0-9][A-Za-z0-9._-]*?)\.tar\.gz$/;
const LATEST_ARTIFACT_RE = /^xmtp-member-latest\.tar\.gz$/;

/** 既有打包产物落点：`<rootDir>/install/`（pack 脚本产物目录；`MAPR_HELPER_INSTALL_DIR` 可覆盖）。 */
export function defaultInstallDir(rootDir: string): string {
  return safeInstallDir(process.env.MAPR_HELPER_INSTALL_DIR, rootDir);
}

export const INSTALL_ARTIFACT_MAX_BYTES = 512 * 1024 * 1024;

export interface InstallArtifactOptions {
  maxBytes?: number;
}

function artifactMaxBytes(value: number | undefined): number {
  if (!Number.isSafeInteger(value) || !value || value < 1) return INSTALL_ARTIFACT_MAX_BYTES;
  return Math.min(value, INSTALL_ARTIFACT_MAX_BYTES);
}

async function hashInstallArtifact(file: string, maxBytes: number): Promise<{ sha256: string; size: number }> {
  const noFollow = "O_NOFOLLOW" in constants ? constants.O_NOFOLLOW : 0;
  const handle = await open(file, constants.O_RDONLY | noFollow);
  try {
    const info = await handle.stat();
    if (!info.isFile() || info.size <= 0 || info.size > maxBytes) throw new Error("install_artifact_unsafe");
    const hash = createHash("sha256");
    const chunk = Buffer.alloc(Math.min(1024 * 1024, maxBytes));
    let offset = 0;
    while (offset < info.size) {
      const wanted = Math.min(chunk.length, info.size - offset);
      const { bytesRead } = await handle.read(chunk, 0, wanted, offset);
      if (bytesRead <= 0) break;
      hash.update(chunk.subarray(0, bytesRead));
      offset += bytesRead;
    }
    if (offset !== info.size) throw new Error("install_artifact_changed");
    const extra = await handle.read(chunk, 0, 1, offset);
    if (extra.bytesRead !== 0) throw new Error("install_artifact_changed");
    return { sha256: hash.digest("hex"), size: info.size };
  } finally {
    await handle.close();
  }
}

/**
 * 解析受控目录内最新安装产物（按版本号字典序取最大，确定性）。
 * 目录缺失/无合法产物/文件为空一律 null——端点据此回 404 结构化错误，绝不伪造下载链接。
 * 只回元数据（version/sha256/size/platformHint），不回绝对路径。
 */
export async function resolveInstallArtifact(installDir: string, options: InstallArtifactOptions = {}): Promise<InstallArtifactMeta | null> {
  const maxBytes = artifactMaxBytes(options.maxBytes);
  const entries = await readInstallEntries(installDir);
  if (!entries) return null;
  const versioned = entries
    .map((name) => ARTIFACT_RE.exec(name))
    .filter((m): m is RegExpExecArray => m !== null && m[1] !== "latest")
    .sort((a, b) => b[1].localeCompare(a[1], undefined, { numeric: true }));
  const ordered: { fileName: string; version: string }[] = [
    ...versioned.map((m) => ({ fileName: m[0], version: m[1] })),
    ...(entries.some((n) => LATEST_ARTIFACT_RE.test(n))
      ? [{ fileName: "xmtp-member-latest.tar.gz", version: "latest" }]
      : []),
  ];
  for (const { fileName, version } of ordered) {
    const file = path.join(installDir, fileName);
    try {
      const info = await lstat(file);
      if (!info.isFile() || info.size <= 0) continue;
      if (info.isSymbolicLink()) continue;
      if (info.size > maxBytes) continue;
      const artifact = await hashInstallArtifact(file, maxBytes);
      return {
        version,
        sha256: artifact.sha256,
        size: artifact.size,
        platformHint: `${process.platform}-${process.arch}`,
      };
    } catch {
      continue;
    }
  }
  return null;
}

function safeInstallDir(raw: string | undefined, rootDir: string): string {
  if (typeof raw === "string" && /[\x00-\x1f\x7f]/.test(raw)) return path.join(rootDir, "install");
  return (typeof raw === "string" && !raw.includes("\0") && raw.trim()) || path.join(rootDir, "install");
}
