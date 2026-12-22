/**
 * 规范化序列化与输入形状上限。
 * canonicalStringify 递归排序对象键——跨语言实现都能复现同一哈希；
 * paramsShapeOk 防深层/超宽参数让 JSON.stringify 或哈希计算变成投递面。
 */

function okP(v: unknown): boolean {
  return (typeof v !== "number" || Number.isFinite(v)) && typeof v !== "bigint" && typeof v !== "function" && typeof v !== "symbol";
}

function assertPlainCanonicalObject(container: object): void {
  const proto = Object.getPrototypeOf(container);
  if (proto !== Object.prototype && proto !== null) unsupportedCanonicalValue();
}

const MAX_CANONICAL_DEPTH = 32;
const MAX_CANONICAL_ARRAY_ITEMS = 4096;
const MAX_CANONICAL_NODES = 8192;

function unsupportedCanonicalValue(): never {
  throw new Error("canonical_json_unsupported");
}

/** 与 JSON.stringify 一样丢弃 undefined 对象键，但键序稳定且不被整数键或 __proto__ 特判改写。 */
export function canonicalStringify(value: unknown): string {
  const budget = { nodes: MAX_CANONICAL_NODES };
  const ancestry = new Set<object>();
  let depth = 0;

  function enterCanonicalContainer(container: object, childCount: number): void {
    if (depth >= MAX_CANONICAL_DEPTH) unsupportedCanonicalValue();
    if (ancestry.has(container)) unsupportedCanonicalValue();
    budget.nodes -= 1 + childCount;
    if (budget.nodes < 0) unsupportedCanonicalValue();
    ancestry.add(container);
    depth += 1;
  }

  function leaveCanonicalContainer(container: object): void {
    depth -= 1;
    ancestry.delete(container);
  }

  function serializeCanonicalValue(value: unknown): string | undefined {
    if (typeof value === "bigint") unsupportedCanonicalValue();
    if (value === undefined || typeof value === "function" || typeof value === "symbol") return undefined;
    if (value === null || typeof value !== "object") return stringifyCanonicalPrimitive(value);
    if (Array.isArray(value)) {
      if (value.length > MAX_CANONICAL_ARRAY_ITEMS) unsupportedCanonicalValue();
      enterCanonicalContainer(value, value.length);
      try {
        const items: string[] = [];
        for (let index = 0; index < value.length; index += 1) {
          items.push(Object.hasOwn(value, index) ? serializeCanonicalValue(value[index]) ?? "null" : "null");
        }
        return `[${items.join(",")}]`;
      } finally {
        leaveCanonicalContainer(value);
      }
    }
    assertPlainCanonicalObject(value);
    enterCanonicalContainer(value, Object.keys(value).length);
    try {
      const fields: string[] = [];
      for (const key of Object.keys(value).sort()) {
        const serialized = serializeCanonicalValue(Reflect.get(value, key));
        if (serialized !== undefined) fields.push(`${JSON.stringify(key)}:${serialized}`);
      }
      return `{${fields.join(",")}}`;
    } finally {
      leaveCanonicalContainer(value);
    }
  }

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
  if (typeof scope !== "string") throw new Error("invalid_scope");
  return scope.trim().toLowerCase();
}

function isDisallowedParamPrimitive(value: unknown): boolean {
  return (typeof value === "number" && !Number.isFinite(value)) ||
    typeof value === "bigint" || typeof value === "function" || typeof value === "symbol";
}

export const MAX_PARAM_DEPTH = 8;
export const MAX_PARAM_KEYS = 128;
const MAX_PARAM_ARRAY = 200;
export const MAX_PARAM_BYTES = 8192;
export const MAX_TASK_ROUNDS = 64;

/** 参数形状上限：嵌套深度、总键数（共享预算）、单数组长度与容器节点上限。 */
export function paramsShapeOk(value: unknown): boolean {
  if (!value || typeof value !== "object" || Array.isArray(value)) return false;
  return checkShape(value, 0, { keys: MAX_PARAM_KEYS });
}

function checkShape(value: unknown, depth: number, budget: { keys: number }, nodes = { left: 1024 }): boolean {
  if (depth > MAX_PARAM_DEPTH) return false;
  if (value === null || typeof value !== "object") return okP(value);
  if (--nodes.left < 0) return false;
  if (Array.isArray(value)) { if (value.length > MAX_PARAM_ARRAY) return false; return checkSparseArray(value, depth, budget, nodes); }
  const keys = Object.keys(value as Record<string, unknown>);
  budget.keys -= keys.length;
  if (budget.keys < 0) return false;
  if (!isPlainParamObject(value)) return false;
  for (const k of keys) {
    if (!checkShape((value as Record<string, unknown>)[k], depth + 1, budget, nodes)) return false;
  }
  return true;
}

function stringifyCanonicalPrimitive(value: unknown): string {
  if (typeof value === "number" && !Number.isFinite(value)) unsupportedCanonicalValue();
  return JSON.stringify(value);
}

function isPlainParamObject(value: object): boolean {
  const proto = Object.getPrototypeOf(value);
  return proto === Object.prototype || proto === null;
}

function checkSparseArray(value: unknown[], depth: number, budget: { keys: number }, nodes: { left: number }): boolean {
  for (let i = 0; i < value.length; i += 1) {
    if (Object.hasOwn(value, i) && !checkShape(value[i], depth + 1, budget, nodes)) return false;
  }
  return true;
}
