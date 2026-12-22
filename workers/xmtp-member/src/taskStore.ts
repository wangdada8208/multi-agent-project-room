import { decodeEnvelope, ENVELOPE_PREFIX, type ResultEnvelope, type TaskEnvelope, type VerdictEnvelope } from "./envelope.ts";
import { readStateFileNoFollow as readStateFileNoFollowWithLimit, writeJsonSecure } from "./secureFile.ts";
import { strictIsoTimestampMs } from "./textBoundary.ts";

export type TaskStatus = "pending" | "retrying" | "completed" | "escalated";

export interface TaskRecord {
  request_id: string;
  task: TaskEnvelope;
  results: ResultEnvelope[];
  verdicts: VerdictEnvelope[];
  status: TaskStatus;
  created_at: string;
  updated_at: string;
}

const DEFAULT_MAX_TASK_RECORDS = 1_000;
export const MAX_TASK_ROUND_HISTORY = 64;
export const MAX_TASK_STORE_BYTES = 8 * 1024 * 1024;

function isTaskRecord(value: unknown): value is TaskRecord {
  if (!value || typeof value !== "object" || Array.isArray(value)) return false;
  if (!Object.hasOwn(value, "request_id") || !Object.hasOwn(value, "task") ||
      !Object.hasOwn(value, "results") || !Object.hasOwn(value, "verdicts") ||
      !Object.hasOwn(value, "status") || !Object.hasOwn(value, "created_at") ||
      !Object.hasOwn(value, "updated_at")) return false;
  const record = value as Record<string, unknown>;
  if (typeof record.status !== "string") return false;
  return typeof record.request_id === "string"
    && Boolean(record.task)
    && typeof record.task === "object"
    && !Array.isArray(record.task)
    && Array.isArray(record.results)
    && Array.isArray(record.verdicts)
    && ["pending", "retrying", "completed", "escalated"].includes(String(record.status))
    && typeof record.created_at === "string"
    && typeof record.updated_at === "string";
}

function readStateFileNoFollow(file: string, label: string): Promise<string | null> {
  return readStateFileNoFollowWithLimit(file, label, MAX_TASK_STORE_BYTES);
}

function decodeDurableEnvelope(value: unknown) {
  if (!value || typeof value !== "object" || Array.isArray(value)) return null;
  try {
    return decodeEnvelope(ENVELOPE_PREFIX + JSON.stringify(value));
  } catch {
    return null;
  }
}

function durableTask(value: unknown, requestId: string): TaskEnvelope | null {
  const decoded = decodeDurableEnvelope(value);
  return decoded?.kind === "task" && decoded.request_id === requestId ? decoded : null;
}

function durableResult(value: unknown, requestId: string): ResultEnvelope | null {
  const decoded = decodeDurableEnvelope(value);
  return decoded?.kind === "result" && decoded.request_id === requestId ? decoded : null;
}

function durableVerdict(value: unknown, requestId: string): VerdictEnvelope | null {
  const decoded = decodeDurableEnvelope(value);
  return decoded?.kind === "verdict" && decoded.request_id === requestId ? decoded : null;
}

function validDurableTimestamp(value: string): boolean {
  return strictIsoTimestampMs(value) !== null;
}

function normalizeTaskRecord(value: unknown): TaskRecord | null {
  if (!isTaskRecord(value)) return null;
  if (!validDurableTimestamp(value.created_at) || !validDurableTimestamp(value.updated_at)) return null;
  const task = durableTask(value.task, value.request_id);
  if (!task) return null;
  const results: ResultEnvelope[] = [];
  for (const item of value.results) {
    const result = durableResult(item, value.request_id);
    if (!result) return null;
    results.push(result);
  }
  const verdicts: VerdictEnvelope[] = [];
  for (const item of value.verdicts) {
    const verdict = durableVerdict(item, value.request_id);
    if (!verdict) return null;
    verdicts.push(verdict);
  }
  return {
    request_id: value.request_id,
    task,
    results,
    verdicts,
    status: value.status,
    created_at: value.created_at,
    updated_at: value.updated_at,
  };
}

function copyRecord(rec: TaskRecord): TaskRecord {
  return {
    ...rec,
    task: { ...rec.task, acceptance: [...rec.task.acceptance] },
    results: rec.results.map((r) => ({ ...r, evidence: [...r.evidence] })),
    verdicts: rec.verdicts.map((v) => ({ ...v })),
  };
}

export class TaskStore {
  private items: TaskRecord[] = [];
  private readonly file: string;
  private readonly maxTasks: number;
  private operations: Promise<void> = Promise.resolve();

  constructor(file: string, options: { maxTasks?: number } = {}) {
    this.file = file;
    options = options && typeof options === "object" ? options : {};
    if (options.maxTasks !== undefined && !Number.isSafeInteger(options.maxTasks)) throw new Error("invalid_task_store_max_tasks");
    this.maxTasks = options.maxTasks ?? DEFAULT_MAX_TASK_RECORDS;
    if (!Number.isInteger(this.maxTasks) || this.maxTasks <= 0) throw new Error("invalid_task_store_max_tasks");
  }

  async load(): Promise<void> {
    return this.enqueue(async () => {
      const text = await readStateFileNoFollow(this.file, "Task store");
      if (text === null) return;
      let raw: unknown;
      try {
        raw = JSON.parse(text);
      } catch {
        throw new Error("Task store is corrupt; refusing to load");
      }
      if (!Array.isArray(raw) || raw.some((item) => !isTaskRecord(item))) {
        throw new Error("Task store is corrupt; refusing to load");
      }
      const requestIds = new Set<string>();
      for (let index = 0; index < raw.length; index += 1) {
        const normalized = normalizeTaskRecord(raw[index]);
        if (!normalized || requestIds.has(normalized.request_id)) {
          throw new Error("Task store is corrupt; refusing to load");
        }
        requestIds.add(normalized.request_id);
        raw[index] = normalized;
      }
      this.items = raw.slice(-this.maxTasks);
      let trimmed = raw.length > this.maxTasks;
      for (const item of this.items) {
        if (item.results.length > MAX_TASK_ROUND_HISTORY) {
          item.results = item.results.slice(-MAX_TASK_ROUND_HISTORY);
          trimmed = true;
        }
        if (item.verdicts.length > MAX_TASK_ROUND_HISTORY) {
          item.verdicts = item.verdicts.slice(-MAX_TASK_ROUND_HISTORY);
          trimmed = true;
        }
      }
      if (trimmed) await this.save();
    });
  }

  list(): TaskRecord[] {
    return this.items.map(copyRecord);
  }

  get(requestId: string): TaskRecord | null {
    if (typeof requestId !== "string") return null;
    const found = this.items.find((item) => item.request_id === requestId);
    return found ? copyRecord(found) : null;
  }

  private enqueue<T>(operation: () => Promise<T>): Promise<T> {
    const run = this.operations.then(operation);
    this.operations = run.then(
      () => undefined,
      () => undefined
    );
    return run;
  }

  async add(task: TaskEnvelope): Promise<boolean> {
    if (!task || typeof task !== "object" || Array.isArray(task)) return false;
    const durable = durableTask(task, task.request_id);
    if (!durable) return false;
    return this.enqueue(async () => {
      if (this.items.some((item) => item.request_id === task.request_id)) {
        return false;
      }
      const now = new Date().toISOString();
      const record: TaskRecord = {
        request_id: durable.request_id,
        task: { ...durable, acceptance: [...durable.acceptance] },
        results: [],
        verdicts: [],
        status: "pending",
        created_at: now,
        updated_at: now,
      };
      const previous = this.items.slice();
      if (this.items.length >= this.maxTasks) {
        const terminalIndex = this.items.findIndex((item) => item.status === "completed" || item.status === "escalated");
        if (terminalIndex < 0) return false;
        this.items.splice(terminalIndex, 1);
      }
      this.items.push(record);
      try {
        await this.save();
        return true;
      } catch (error) {
        this.items = previous;
        throw error;
      }
    });
  }

  async recordResult(requestId: string, result: ResultEnvelope): Promise<boolean> {
    if (typeof requestId !== "string") return false;
    return this.enqueue(async () => {
      const durable = durableResult(result, requestId);
      const found = this.items.find((item) => item.request_id === requestId);
      if (!durable || !found) return false;
      if (found.status === "completed" || found.status === "escalated") return false;
      if (durable.round !== found.task.round + found.results.length) return false;
      const previousResults = found.results.slice();
      const previousUpdatedAt = found.updated_at;
      found.results.push({ ...durable, evidence: [...durable.evidence] });
      found.results = found.results.slice(-MAX_TASK_ROUND_HISTORY);
      found.updated_at = new Date().toISOString();
      try {
        await this.save();
        return true;
      } catch (error) {
        found.results = previousResults;
        found.updated_at = previousUpdatedAt;
        throw error;
      }
    });
  }

  async recordVerdict(
    requestId: string,
    verdict: VerdictEnvelope,
    status: TaskStatus
  ): Promise<boolean> {
    if (typeof requestId !== "string" || typeof status !== "string") return false;
    return this.enqueue(async () => {
      const durable = durableVerdict(verdict, requestId);
      const found = this.items.find((item) => item.request_id === requestId);
      if (!durable || !found) return false;
      if (!["pending", "retrying", "completed", "escalated"].includes(status)) return false;
      if (found.status === "completed" || found.status === "escalated") return false;
      const latestResult = found.results.at(-1);
      if (!latestResult || latestResult.round !== durable.round || durable.to !== found.task.to) return false;
      const previousVerdicts = found.verdicts.slice();
      const previousStatus = found.status;
      const previousUpdatedAt = found.updated_at;
      found.verdicts.push({ ...durable });
      found.verdicts = found.verdicts.slice(-MAX_TASK_ROUND_HISTORY);
      found.status = status;
      found.updated_at = new Date().toISOString();
      try {
        await this.save();
        return true;
      } catch (error) {
        found.verdicts = previousVerdicts;
        found.status = previousStatus;
        found.updated_at = previousUpdatedAt;
        throw error;
      }
    });
  }

  private async save(): Promise<void> {
    await writeJsonSecure(this.file, this.items);
  }
}
