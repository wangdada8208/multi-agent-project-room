// @vitest-environment jsdom
import * as fc from "fast-check";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it, vi } from "vitest";
import { RoomHeader } from "../components/room/RoomHeader";
import { ethAddress, PROPERTY_RUNS, printableUnicodeText, propertySeed, unicodeText } from "./propertyTestUtils";

const fixedEncryptionCopy = [
  "已端到端加密",
  "正在连接加密…",
  "加密未解锁",
  "这间房已端到端加密",
  "只有房间里的人能解开，平台看不到聊天内容。",
  "图片和文件也会先在这台设备上加锁，再发给房间里的人。",
  "新成员或助手进入前，需要房主邀请。",
  "高级：完整标识",
].join("\n");

const longHex = fc.uint8Array({ minLength: 16, maxLength: 32 })
  .map((bytes) => [...bytes].map((byte) => byte.toString(16).padStart(2, "0")).join(""));
const metadataText = fc.oneof(unicodeText(0, 100), ethAddress(), longHex);
const headerProps = {
  avatars: [],
  pending: 0,
  inspector: false,
  notifications: false,
  searchOpen: false,
  onSearch: () => {},
  onNotify: () => {},
  onInvite: () => {},
  onMembers: () => {},
  onInspector: () => {},
};

function compact(value: string): string {
  return value.replace(/\s+/gu, "");
}

function expectNoJargonOrSecrets(text: string) {
  expect(text).not.toMatch(/XMTP|MLS|AES|EIP-191|cipher|private key|secret key/iu);
  expect(text).not.toMatch(/\b0x[0-9a-f]{8,}\b/iu);
  expect(text).not.toMatch(/\b[0-9a-f]{64}\b/iu);
}

describe("E2EE trust card plain-language properties", () => {
  it("arbitrary room names and encryption metadata never leak jargon, identifiers, or key-like strings into the default card", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    fc.assert(
      fc.property(printableUnicodeText(1, 40), metadataText, metadataText, fc.boolean(), fc.boolean(), (roomName, groupId, address, ready, connectingInput) => {
        const roomNameInCardRisk = roomName.length >= 6 && fixedEncryptionCopy.includes(roomName);
        fc.pre(!roomNameInCardRisk);
        const connecting = ready ? false : connectingInput;
        const host = document.createElement("div");
        document.body.appendChild(host);
        const root = createRoot(host);
        try {
          const encryption = ready
            ? { ready: true as const, groupId, address, onLock: () => {} }
            : { ready: false as const, connecting, groupId, address, onLock: () => {} };
          act(() => root.render(<MemoryRouter><RoomHeader name={roomName} encryption={encryption} {...headerProps} /></MemoryRouter>));
          const badge = host.querySelector<HTMLButtonElement>(".wb-encryption__badge");
          expect(badge).not.toBeNull();
          act(() => badge?.click());
          const popover = document.querySelector<HTMLElement>(".wb-encryption__popover");
          expect(popover).not.toBeNull();
          const text = `${badge?.textContent ?? ""}\n${popover?.textContent ?? ""}`;
          expectNoJargonOrSecrets(text);
          expect(text).not.toContain(roomName);
          for (const value of [groupId, address]) {
            const compactValue = compact(value);
            if (compactValue.length >= 6) expect(text).not.toContain(compactValue);
          }
          const toggle = [...document.querySelectorAll<HTMLButtonElement>("button")]
            .find((button) => button.textContent === "高级：完整标识");
          expect(toggle?.getAttribute("aria-expanded")).toBe("false");
          expect(document.querySelector(".wb-encryption__popover dl")).toBeNull();
        } finally {
          act(() => root.unmount());
          host.remove();
        }
      }),
      { seed: propertySeed(91), numRuns: PROPERTY_RUNS },
    );
    vi.unstubAllGlobals();
  }, 20000);

  it("opening the advanced area under arbitrary metadata reveals complete identifiers without leaking them into the default card", () => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    fc.assert(
      fc.property(metadataText, metadataText, fc.boolean(), fc.boolean(), (groupId, address, ready, connectingInput) => {
        const connecting = ready ? false : connectingInput;
        const host = document.createElement("div");
        document.body.appendChild(host);
        const root = createRoot(host);
        try {
          const encryption = ready
            ? { ready: true as const, groupId, address, onLock: () => {} }
            : { ready: false as const, connecting, groupId, address, onLock: () => {} };
          act(() => root.render(<MemoryRouter><RoomHeader name="普通房间" encryption={encryption} {...headerProps} /></MemoryRouter>));
          act(() => host.querySelector<HTMLButtonElement>(".wb-encryption__badge")?.click());
          const toggle = [...document.querySelectorAll<HTMLButtonElement>("button")]
            .find((button) => button.textContent === "高级：完整标识");
          expect(toggle).toBeDefined();
          act(() => toggle?.click());
          const text = document.querySelector(".wb-encryption__popover")?.textContent ?? "";
          expect(text).toContain("房间完整标识");
          expect(text).toContain("这台设备完整标识");
          const values = [...document.querySelectorAll<HTMLElement>(".wb-privacy__technical dd")].map((item) => item.textContent);
          expect(values[0]).toBe(groupId.trim() || "尚未生成");
          expect(values[1]).toBe(address.trim() || "尚未解锁");
          const clone = document.querySelector(".wb-encryption__popover")?.cloneNode(true) as HTMLElement | undefined;
          clone?.querySelector(".wb-privacy__technical")?.remove();
          expectNoJargonOrSecrets(clone?.textContent ?? "");
        } finally {
          act(() => root.unmount());
          host.remove();
        }
      }),
      { seed: propertySeed(92), numRuns: PROPERTY_RUNS },
    );
    vi.unstubAllGlobals();
  }, 20000);
});
