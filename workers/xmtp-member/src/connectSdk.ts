import { hasUnicodeControlText, HIDDEN_IDENTIFIER_RE } from "./textBoundary.ts";

const BLOCKED_REDIRECT_HOSTS = new Set([
  "metadata.google.internal",
  "metadata.goog",
  "metadata.azure.com",
  "metadata.aws.internal",
  "metadata.local",
  "instance-data",
]);

function hasObfuscatedIpv4RedirectAuthority(authority: string): boolean {
  if (!authority || authority.startsWith("[")) return false;
  const host = authority.split(":")[0].toLowerCase().replace(/\.+$/, "");
  if (!host) return false;
  if (/^0x[0-9a-f]+$/.test(host) || /^\d+$/.test(host)) return true;
  const parts = host.split(".");
  if (parts.length > 1 && parts.length <= 4 && parts.every((part) => /^(?:0x[0-9a-f]+|\d+)$/.test(part))) {
    if (parts.length < 4) return true;
    return parts.some((part) => part.startsWith("0x") || (part.length > 1 && part.startsWith("0")));
  }
  return false;
}

function isBlockedRedirectHost(hostname: string): boolean {
  const host = hostname.toLowerCase().replace(/\.+$/, "");
  if (BLOCKED_REDIRECT_HOSTS.has(host)) return true;
  if (host === "0.0.0.0" || host === "100.100.100.200" || /^0\.\d+\.\d+\.\d+$/.test(host) || /^169\.254\./.test(host)) return true;
  const ipv6 = host.startsWith("[") && host.endsWith("]") ? host.slice(1, -1) : host;
  if (ipv6 === "::" || ipv6 === "::0" || ipv6 === "0:0:0:0:0:0:0:0") return true;
  if (ipv6 === "fd00:ec2::254" || /^fe[89ab][0-9a-f]?:/i.test(ipv6)) return true;
  if (/^(?:::|::ffff:|64:ff9b::)/.test(ipv6)) {
    const tail = ipv6.replace(/^(?:::ffff:|64:ff9b::|::)/, "");
    if (tail === "" || tail === "0.0.0.0" || tail === "0:0" || /^0\.\d+\.\d+\.\d+$/.test(tail) || /^(?:0|[0-9a-f]{1,2}):[0-9a-f]{1,4}$/.test(tail)) return true;
    if (tail === "100.100.100.200" || tail === "6464:64c8") return true;
    if (/^169\.254\./.test(tail) || /^a9fe:[0-9a-f]{1,4}$/.test(tail)) return true;
  }
  if (/^2002:a9fe:[0-9a-f]{1,4}:/i.test(ipv6)) return true;
  if (ipv6.startsWith("::ffff:")) {
    const mapped = ipv6.slice("::ffff:".length);
    if (mapped === "0.0.0.0" || mapped === "0:0" || mapped === "100.100.100.200" || mapped === "6464:64c8") return true;
    if (/^169\.254\./.test(mapped) || /^a9fe:[0-9a-f]{1,4}$/.test(mapped)) return true;
  }
  return false;
}

export function validConnectRedirect(raw: unknown): boolean {
  if (raw === undefined || raw === "") return true;
  if (typeof raw !== "string" || raw.length > 2048 || raw !== raw.trim() || hasUnicodeControlText(raw)) return false;
  if (HIDDEN_IDENTIFIER_RE.test(raw)) return false;
  if (/%0[0ad]/i.test(raw) || /%(?:0[0-9a-f]|1[0-9a-f]|7f)/i.test(raw)) return false;
  if (!/^https?:\/\/[^/\\@?#\s]+(?:[/?]|$)/i.test(raw) || /[#\\\s]/u.test(raw)) return false;
  const authority = raw.match(/^https?:\/\/([^/?#]+)/i)?.[1] ?? "";
  if (authority.includes("%") || hasObfuscatedIpv4RedirectAuthority(authority)) return false;
  try {
    const url = new URL(raw);
    if (url.port === "0") return false;
    if (isBlockedRedirectHost(url.hostname)) return false;
    return !url.username && !url.password && !url.hash &&
      (url.protocol === "https:" || (url.protocol === "http:" &&
       ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname)));
  } catch { return false; }
}
