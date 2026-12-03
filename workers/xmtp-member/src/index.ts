export {
  appendOwnerNote,
  bindGroupToHub,
  loadConfigFromEnv,
  type MemberConfig,
} from "./runtime/config.ts";
export { startMember } from "./runtime/startMember.ts";

import { startMember } from "./runtime/startMember.ts";

if (process.argv[1] && process.argv[1].endsWith("index.ts")) {
  startMember().catch((err) => {
    console.error("Worker process error:", err.message);
    process.exit(1);
  });
}
