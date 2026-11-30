import { describe, expect, it } from "vitest";

async function source(path: string): Promise<string> {
  const nodeFsSpecifier = ["node", "fs"].join(":");
  const fs = await import(nodeFsSpecifier);
  const value: unknown = fs.readFileSync(new URL(path, import.meta.url), "utf8");
  if (typeof value !== "string") throw new Error(`could not read source ${path}`);
  return value;
}

describe("everyday assistant copy", () => {
  it("keeps key everyday pages free of the technical「智能体」label", async () => {
    const files = [
      "./components/agents/TargetRoomPicker.tsx",
      "./pages/AgentsPage.tsx",
      "./pages/ApprovalsPage.tsx",
      "./components/room/RoomChecklistCard.tsx",
    ];
    for (const file of files) {
      expect(await source(file), file).not.toContain("智能体");
    }
  });

  it("invites assistants in plain language when the first room does not exist yet", async () => {
    const targetRoomPicker = await source("./components/agents/TargetRoomPicker.tsx");
    expect(targetRoomPicker).toContain("创建后即可邀请助手加入。");
  });
});
