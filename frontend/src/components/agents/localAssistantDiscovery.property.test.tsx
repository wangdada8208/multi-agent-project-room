// @vitest-environment jsdom
import * as fc from "fast-check";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { describe, expect, it } from "vitest";
import { LocalAssistantDiscoveryNotice, RescanComputerButton } from "./LocalAssistantDiscoveryScope";
import {
  LOCAL_ASSISTANT_DISCOVERY_IDS,
  parseLocalAssistantDiscoveryReport,
} from "./localAssistantDiscovery";

const technicalNoise = fc.constantFrom(
  "127.0.0.1", "localhost", "8790", "CORS", "HTTP", "CLI", "XMTP", "MCP", "scope",
  "http://127.0.0.1:8790/api/discover", "/api/discover?fresh=1",
);
const noisyText = fc.oneof(fc.string({ maxLength: 24 }), technicalNoise);
const versionText = fc.oneof(
  noisyText,
  fc.stringMatching(/^\d+\.\d+\.\d+(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$/u),
);
const assistantInput = fc.record({
  id: fc.constantFrom(...LOCAL_ASSISTANT_DISCOVERY_IDS),
  displayName: noisyText,
  installed: fc.boolean(),
  status: noisyText,
  statusLabel: noisyText,
  version: versionText,
});

function defaultViewTextWithoutProductNames(text: string): string {
  return text
    .replaceAll("Gemini CLI", "Gemini")
    .replaceAll("Devin CLI", "Devin")
    .replaceAll("Cursor CLI", "Cursor");
}

describe("local assistant discovery plain-language invariant", () => {
  it("never leaks random assistant names, versions or engineering words into the default view", async () => {
    await fc.assert(fc.asyncProperty(fc.array(assistantInput, { maxLength: 8 }), async (assistants) => {
      const report = parseLocalAssistantDiscoveryReport({
        assistants,
        checkedAt: "2026-12-02T00:00:00.000Z",
      });
      const host = document.createElement("div");
      document.body.append(host);
      const root = createRoot(host);
      await act(async () => root.render(
        <LocalAssistantDiscoveryNotice
          report={report}
          freshScanning={false}
          checked
          manualUnavailable={false}
          rescanButton={<RescanComputerButton checking={false} freshScanning={false} onRefresh={() => {}} />}
        />,
      ));

      const visibleDefaultCopy = defaultViewTextWithoutProductNames(host.textContent ?? "");
      expect(visibleDefaultCopy).not.toMatch(/127\.0\.0\.1|localhost|8790|CORS|HTTP|CLI|XMTP|MCP|scope/iu);
      expect(visibleDefaultCopy).not.toContain("/api/discover");
      expect(visibleDefaultCopy).not.toContain("fresh=1");
      if (report) {
        for (const assistant of report.assistants) {
          expect(["Claude Code", "Codex", "Gemini CLI", "Devin CLI", "Cursor CLI"]).toContain(assistant.displayName);
        }
      }
      await act(async () => root.unmount());
      host.remove();
    }), { numRuns: 24 });
  });
});
