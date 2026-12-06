import { existsSync } from "node:fs";
import { readFile } from "node:fs/promises";
import type { ResultEnvelope, TaskEnvelope, VerdictEnvelope } from "./envelope.ts";
import { writeJsonSecure } from "./secureFile.ts";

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

function copyRecord(rec: TaskRecord): TaskRecord {
  return {
    ...rec,
    task: { ...rec.task, acceptance: [...rec.task.acceptance] },
    results: rec.results.map((r) => ({ ...r, evidence: [...r.evidence] })),
    verdicts: rec.verdicts.map((v) => ({ ...v })),
  };
}

export const DEFAULT_MAX_TASK_RECORDS = 1_000;
export const MAX_TASK_ROUND_HISTORY = 64;

export class TaskStore {
  private items: TaskRecord[] = [];
  private readonly file: string;
  private readonly maxTasks: number;

  constructor(file: string, options: { maxTasks?: number } = {}) {
    this.file = file;
    this.maxTasks = options.maxTasks ?? DEFAULT_MAX_TASK_RECORDS;
    if (!Number.isInteger(this.maxTasks) || this.maxTasks <= 0) throw new Error("invalid_task_store_max_tasks");
  }

  async load(): Promise<void> {
    if (!existsSync(this.file)) return;
    try {
      const raw = JSON.parse(await readFile(this.file, "utf8"));
      this.items = Array.isArray(raw) ? raw.slice(-this.maxTasks) : [];
      let trimmed = raw.length > this.maxTasks;
      for (const item of this.items) {
        if (Array.isArray(item.results) && item.results.length > MAX_TASK_ROUND_HISTORY) {
          item.results = item.results.slice(-MAX_TASK_ROUND_HISTORY);
          trimmed = true;
        }
        if (Array.isArray(item.verdicts) && item.verdicts.length > MAX_TASK_ROUND_HISTORY) {
          item.verdicts = item.verdicts.slice(-MAX_TASK_ROUND_HISTORY);
          trimmed = true;
        }
      }
      if (trimmed) await this.save();
    } catch {
      this.items = [];
    }
  }

  list(): TaskRecord[] {
    return this.items.map(copyRecord);
  }

  get(requestId: string): TaskRecord | null {
    const found = this.items.find((item) => item.request_id === requestId);
    return found ? copyRecord(found) : null;
  }

  async add(task: TaskEnvelope): Promise<boolean> {
    if (this.items.some((item) => item.request_id === task.request_id)) {
      return false;
    }
    const now = new Date().toISOString();
    const record: TaskRecord = {
      request_id: task.request_id,
      task: { ...task, acceptance: [...task.acceptance] },
      results: [],
      verdicts: [],
      status: "pending",
      created_at: now,
      updated_at: now,
    };
    if (this.items.length >= this.maxTasks) {
      const terminalIndex = this.items.findIndex((item) => item.status === "completed" || item.status === "escalated");
      if (terminalIndex < 0) return false;
      this.items.splice(terminalIndex, 1);
    }
    this.items.push(record);
    await this.save();
    return true;
  }

  async recordResult(requestId: string, result: ResultEnvelope): Promise<boolean> {
    const found = this.items.find((item) => item.request_id === requestId);
    if (!found) return false;
    found.results.push({ ...result, evidence: [...result.evidence] });
    found.results = found.results.slice(-MAX_TASK_ROUND_HISTORY);
    found.updated_at = new Date().toISOString();
    await this.save();
    return true;
  }

  async recordVerdict(
    requestId: string,
    verdict: VerdictEnvelope,
    status: TaskStatus
  ): Promise<boolean> {
    const found = this.items.find((item) => item.request_id === requestId);
    if (!found) return false;
    found.verdicts.push({ ...verdict });
    found.verdicts = found.verdicts.slice(-MAX_TASK_ROUND_HISTORY);
    found.status = status;
    found.updated_at = new Date().toISOString();
    await this.save();
    return true;
  }

  private async save(): Promise<void> {
    await writeJsonSecure(this.file, this.items);
  }
}
