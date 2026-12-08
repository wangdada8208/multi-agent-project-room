/**
 * 规范化序列化与输入形状上限。
 * canonicalStringify 递归排序对象键——跨语言实现都能复现同一哈希；
 * paramsShapeOk 防深层/超宽参数让 JSON.stringify 或哈希计算变成投递面。
 */

function serializeCanonicalValue(value: unknown): string | undefined {
  if (value === undefined || typeof value === "function" || typeof value === "symbol") return undefined;
  if (value === null || typeof value !== "object") return JSON.stringify(value);
  if (Array.isArray(value)) {
    const items: string[] = [];
    for (let index = 0; index < value.length; index += 1) {
      items.push(serializeCanonicalValue(value[index]) ?? "null");
    }
    return `[${items.join(",")}]`;
  }
  const fields: string[] = [];
  for (const key of Object.keys(value).sort()) {
    const serialized = serializeCanonicalValue(Reflect.get(value, key));
    if (serialized !== undefined) fields.push(`${JSON.stringify(key)}:${serialized}`);
  }
  return `{${fields.join(",")}}`;
}

/** 与 JSON.stringify 一样丢弃 undefined 对象键，但键序稳定且不被整数键或 __proto__ 特判改写。 */
export function canonicalStringify(value: unknown): string {
  const serialized = serializeCanonicalValue(value);
  if (serialized === undefined) throw new Error("canonical_json_unsupported");
  return serialized;
}

export function jsonUtf8Bytes(value: unknown): number | null {
  let serialized: string | undefined;
  try {
    serialized = JSON.stringify(value);
  } catch {
    return null;
  }
  if (serialized === undefined) return null;
  return Buffer.byteLength(serialized, "utf8");
}

/** scope/action 一律小写去空白后才进裁决与持久化，杜绝 "PAYMENT.send"/" payment.x" 绕过。 */
export function normalizeScope(scope: string): string {
  return scope.trim().toLowerCase();
}

export const MAX_PARAM_DEPTH = 8;
export const MAX_PARAM_KEYS = 128;
const MAX_PARAM_ARRAY = 200;
export const MAX_PARAM_BYTES = 8192;
export const MAX_TASK_ROUNDS = 64;

/** 参数形状上限：嵌套深度、总键数（共享预算）、单数组长度。 */
export function paramsShapeOk(value: unknown): boolean {
  return checkShape(value, 0, { keys: MAX_PARAM_KEYS });
}

function checkShape(value: unknown, depth: number, budget: { keys: number }): boolean {
  if (depth > MAX_PARAM_DEPTH) return false;
  if (value === null || typeof value !== "object") return true;
  if (Array.isArray(value)) {
    if (value.length > MAX_PARAM_ARRAY) return false;
    return value.every((v) => checkShape(v, depth + 1, budget));
  }
  const keys = Object.keys(value as Record<string, unknown>);
  budget.keys -= keys.length;
  if (budget.keys < 0) return false;
  for (const k of keys) {
    if (!checkShape((value as Record<string, unknown>)[k], depth + 1, budget)) return false;
  }
  return true;
}
