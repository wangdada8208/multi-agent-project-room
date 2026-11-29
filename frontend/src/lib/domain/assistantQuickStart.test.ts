import { describe, expect, it } from "vitest";
import {
  ASSISTANT_ROLE_CARDS,
  assistantQuickCommandText,
  assistantQuickEntries,
  assistantRoleForSeat,
} from "./assistantQuickStart";

describe("assistant quick-start cards", () => {
  it("covers the seven mainstream assistants with three plain-language commands each", () => {
    expect(ASSISTANT_ROLE_CARDS.map((role) => role.displayName)).toEqual([
      "Claude Code", "Codex", "Gemini CLI", "Cursor", "Devin", "OpenCode", "Grok Bot",
    ]);
    for (const role of ASSISTANT_ROLE_CARDS) {
      expect(role.commands).toHaveLength(3);
      expect(role.skill).toBeTruthy();
      expect(`${role.skill}${role.commands.map((command) => command.label + command.text).join("")}`)
        .not.toMatch(/XMTP|MCP|Webhook|Hub|scope|0x|vault|\bAgent\b/iu);
    }
  });

  it("matches seats by kind or display name and builds a mention-ready command", () => {
    expect(assistantRoleForSeat({ agent_display_name: "小帮手", kind: "codex" })?.id).toBe("codex");
    expect(assistantRoleForSeat({ agent_display_name: "Devin", kind: "cli-agent" })?.id).toBe("devin");
    const entries = assistantQuickEntries([
      { seat_id: "seat-1", agent_display_name: "小帮手", kind: "codex", group_status: "added" },
      { seat_id: "seat-2", agent_display_name: "Grok Bot", kind: "cloud-agent", group_status: "added" },
      { seat_id: "seat-3", agent_display_name: "Devin", kind: "cli-agent", group_status: "removed" },
    ]);
    expect(entries.map((entry) => entry.seatId)).toEqual(["seat-1", "seat-2"]);
    expect(assistantQuickCommandText(entries[0], entries[0].role.commands[0])).toBe("@小帮手 帮我补一组边界检查");
  });
});
