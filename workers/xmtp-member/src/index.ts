import { startMember } from "./runtime/startMember.ts";

if (process.argv[1] && process.argv[1].endsWith("index.ts")) {
  startMember().catch(() => {
    console.error("Worker process error: worker_start_failed");
    process.exit(1);
  });
}
