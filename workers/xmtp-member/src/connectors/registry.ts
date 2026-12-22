import { hasUnicodeControlText } from "../textBoundary.ts";
import type { Connector } from "./types.ts";

/**
 * 按 scope（+可选账户）路由连接器：
 * - accountId 未指定：只匹配「无账户绑定」的连接器——绝不静默拿某个具体账户的
 *   凭据替未绑定请求干活（M4 fail closed，宁可 no_connector 也不张冠李戴）；
 * - accountId 指定：只返回 accountId 完全一致的连接器——批准绑定的账户不可被换成别的凭据。
 */
export function findConnector(
  connectors: Connector[],
  scope: string,
  accountId?: string
): Connector | null {
  if (!Array.isArray(connectors) || typeof scope !== "string") return null;
  if (accountId !== undefined && typeof accountId !== "string") return null;
  if (!scope.trim()) return null;
  if (scope !== scope.trim()) return null;
  if (hasUnicodeControlText(scope)) return null;
  if (accountId !== undefined && !accountId.trim()) return null;
  if (accountId !== undefined && (accountId !== accountId.trim() || hasUnicodeControlText(accountId))) return null;
  for (const c of connectors) {
    if (!c || typeof c !== "object" || Array.isArray(c) || !Array.isArray(c.scopes)) continue;
    if (!c.scopes.includes(scope)) continue;
    const hasOwnAccount = Object.hasOwn(c, "accountId");
    if (hasOwnAccount && c.accountId === "") continue;
    if (accountId === undefined) {
      if (!c.accountId) return c;
      continue;
    }
    if (!hasOwnAccount) continue;
    if (c.accountId === accountId) return c;
  }
  return null;
}
