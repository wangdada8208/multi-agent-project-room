// @vitest-environment jsdom
import * as fc from "fast-check";
import { act } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { PROPERTY_RUNS, propertySeed } from "../../__properties__/propertyTestUtils";
import {
  E2eeBadge,
  EncryptionDetails,
  encryptionAudienceLine,
  encryptionShortLabel,
  encryptionStatusLabel,
} from "./E2eeBadge";

const ADDRESS = "0x2222222222222222222222222222222222222222";

describe("room lock audience line (Wave 184C)", () => {
  let host: HTMLDivElement;
  let root: Root;

  beforeEach(() => {
    vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
    host = document.createElement("div");
    document.body.appendChild(host);
    root = createRoot(host);
  });
  afterEach(() => {
    act(() => root.unmount());
    host.remove();
    vi.restoreAllMocks();
    vi.unstubAllGlobals();
  });

  it("ready state names the exact audience and the relay blind spot", () => {
    expect(encryptionAudienceLine({ ready: true })).toBe(
      "端到端加密：只有当前房间成员和已批准的助手能看到消息，中转通道看不到明文。",
    );
  });

  it("connecting state keeps the future tense instead of claiming encryption is on", () => {
    const line = encryptionAudienceLine({ ready: false, connecting: true });
    expect(line).toContain("正在连接加密；连好后，只有当前房间成员和已批准的助手能看到消息");
    expect(line).not.toContain("端到端加密：只有");
  });

  it("locked state promises the audience only after unlocking", () => {
    expect(encryptionAudienceLine({ ready: false })).toBe(
      "解锁后，只有当前房间成员和已批准的助手能看到消息，中转通道看不到明文。",
    );
  });

  it("every state line keeps the relay out of the plaintext", () => {
    for (const state of [{ ready: true }, { ready: false, connecting: true }, { ready: false }] as const) {
      expect(encryptionAudienceLine(state)).toContain("中转通道看不到明文。");
    }
  });

  it("no audience line leaks protocol jargon", () => {
    for (const state of [{ ready: true }, { ready: false, connecting: true }, { ready: false }] as const) {
      expect(encryptionAudienceLine(state)).not.toMatch(/XMTP|MLS|AES|cipher|groupId|0x/iu);
    }
  });

  it("EncryptionDetails renders the audience line under a lock mark", () => {
    act(() => root.render(<EncryptionDetails ready groupId="group-xyz" address={ADDRESS} />));
    expect(host.querySelector(".wb-privacy__audience")?.textContent).toContain("只有当前房间成员和已批准的助手能看到消息");
    expect(host.querySelector(".wb-privacy__lockmark")).not.toBeNull();
  });

  it("EncryptionDetails still folds full identifiers behind the advanced toggle", async () => {
    act(() => root.render(<EncryptionDetails ready groupId="group-xyz-123" address={ADDRESS} />));
    expect(host.textContent).not.toContain("group-xyz-123");
    expect(host.textContent).not.toContain(ADDRESS);
    const toggle = [...host.querySelectorAll<HTMLButtonElement>("button")]
      .find((b) => b.textContent === "高级：完整标识");
    await act(async () => toggle?.click());
    expect(host.textContent).toContain("group-xyz-123");
    expect(host.textContent).toContain(ADDRESS);
  });

  it("badge popover carries the audience line before any technical detail opens", async () => {
    act(() => root.render(<E2eeBadge ready groupId="group-xyz-123" address={ADDRESS} />));
    const badge = host.querySelector<HTMLButtonElement>(".wb-encryption__badge");
    await act(async () => badge?.click());
    const popover = document.querySelector(".wb-encryption__popover");
    expect(popover?.textContent).toContain("端到端加密：只有当前房间成员和已批准的助手能看到消息，中转通道看不到明文。");
    expect(popover?.textContent).not.toContain("group-xyz-123");
  });

  it("connecting popover never claims the room is already end-to-end encrypted", async () => {
    act(() => root.render(<E2eeBadge ready={false} connecting />));
    const badge = host.querySelector<HTMLButtonElement>(".wb-encryption__badge");
    await act(async () => badge?.click());
    const title = document.querySelector(".wb-privacy h4")?.textContent ?? "";
    expect(title).toContain("正在连接加密");
    expect(title).not.toContain("这间房已端到端加密");
  });

  it("status and short labels stay stable across the three states", () => {
    expect(encryptionStatusLabel({ ready: true })).toBe("已端到端加密");
    expect(encryptionStatusLabel({ ready: false, connecting: true })).toBe("正在连接加密…");
    expect(encryptionStatusLabel({ ready: false })).toBe("加密未解锁");
    expect(encryptionShortLabel({ ready: true })).toBe("已加密");
    expect(encryptionShortLabel({ ready: false, connecting: true })).toBe("连接中");
    expect(encryptionShortLabel({ ready: false })).toBe("未解锁");
  });

  it("room-header badge keeps the warm 这间房 wording when ready", () => {
    act(() => root.render(<E2eeBadge ready roomHeader />));
    const badge = host.querySelector<HTMLButtonElement>(".wb-encryption__badge");
    expect(badge?.textContent).toContain("只有房间里的人能看到");
    expect(badge?.getAttribute("data-state")).toBe("ready");
  });

  it("badge exposes connecting and locked data-states honestly", () => {
    act(() => root.render(<E2eeBadge ready={false} connecting />));
    expect(host.querySelector(".wb-encryption__badge")?.getAttribute("data-state")).toBe("connecting");
    act(() => root.render(<E2eeBadge ready={false} />));
    expect(host.querySelector(".wb-encryption__badge")?.getAttribute("data-state")).toBe("locked");
  });

  it("property: audience line always names members, approved assistants and the blind relay", () => {
    fc.assert(
      fc.property(fc.boolean(), fc.boolean(), (ready, connectingInput) => {
        const connecting = ready ? false : connectingInput;
        const line = encryptionAudienceLine({ ready, connecting });
        expect(line).toContain("当前房间成员和已批准的助手能看到消息");
        expect(line).toContain("中转通道看不到明文");
        expect(line).not.toMatch(/XMTP|MLS|AES|cipher|groupId|\b0x[0-9a-f]{8,}/iu);
        if (ready) expect(line.startsWith("端到端加密：")).toBe(true);
        if (!ready && connecting) expect(line.startsWith("正在连接加密")).toBe(true);
        if (!ready && !connecting) expect(line.startsWith("解锁后")).toBe(true);
      }),
      { seed: propertySeed(18411), numRuns: PROPERTY_RUNS },
    );
  });

  it("property: rendered trust card title matches the state for any flag combo", () => {
    fc.assert(
      fc.property(fc.boolean(), fc.boolean(), (ready, connectingInput) => {
        const connecting = ready ? false : connectingInput;
        const localHost = document.createElement("div");
        document.body.appendChild(localHost);
        const localRoot = createRoot(localHost);
        try {
          act(() => localRoot.render(ready
            ? <EncryptionDetails ready />
            : <EncryptionDetails ready={false} connecting={connecting} />));
          const text = localHost.textContent ?? "";
          if (ready) expect(text).toContain("这间房已端到端加密");
          else if (connecting) expect(text).toContain("正在连接加密");
          else expect(text).toContain("加密还未解锁");
          expect(text).toContain(encryptionAudienceLine({ ready, connecting }));
        } finally {
          act(() => localRoot.unmount());
          localHost.remove();
        }
      }),
      { seed: propertySeed(18412), numRuns: PROPERTY_RUNS },
    );
  });
});
