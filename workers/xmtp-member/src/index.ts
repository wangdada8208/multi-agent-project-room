import { startMember } from "./runtime/startMember.ts";

export function isDirectIndexEntry(argv1: string | undefined): boolean {
  if (typeof argv1 !== "string" || !argv1) return false;
  return argv1 === "index.ts" || argv1.endsWith("/index.ts") || argv1.endsWith("\\index.ts");
}

if (isDirectIndexEntry(process.argv[1])) {
  startMember().catch(() => {
    console.error("Worker process error: worker_start_failed");
    process.exit(1);
  });
}
