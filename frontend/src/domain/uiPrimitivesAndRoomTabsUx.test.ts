// @vitest-environment jsdom
import { act, createElement, Fragment, type ReactNode } from "react";
import { createRoot, type Root } from "react-dom/client";
import { afterEach, describe, expect, it, vi } from "vitest";
import {
  ACTIVITY_FILTER_META,
  AVATAR_ACTOR_LABELS,
  AVATAR_PRESENCE_LABELS,
  CONFIRM_INLINE_DEFAULT_TIMEOUT_MS,
  CONFIRM_INLINE_MAX_TIMEOUT_MS,
  CONFIRM_INLINE_MIN_TIMEOUT_MS,
  DOCK_CARD_TONE_LABELS,
  LOG_ROW_STATE_LABELS,
  SEAT_WORK_STATE_META,
  STATUS_DOT_LABELS,
  avatarToneIndex,
  clampConfirmResetTimeoutMs,
  clampNavDrawerWidth,
  computeConfirmCountdownSeconds,
  extractSafeInitial,
  formatAvatarAriaLabel,
  formatShortcutAriaLabel,
  formatStatusDotAriaLabel,
  getRoomTabEmptyState,
  hasDisallowedTechnicalJargon,
  isApplePlatform,
  isImeOrComposingEvent,
  nextConfirmInlineState,
  normalizeBadgeCount,
  normalizeKeyLabel,
  normalizeShortcutKeys,
  resolveActivityFilterSelection,
  resolveAvatarIconSize,
  resolveAvatarStack,
  resolveButtonAriaBusy,
  resolveConfirmInlineCopy,
  resolveEmptyStateRole,
  resolveEmptyStateScene,
  resolveFocusTrapTarget,
  resolveIconButtonLabel,
  resolveInviteShareExpiryLabel,
  resolveLogRowAriaLive,
  resolveNextRovingIndex,
  resolveRoomRuleActionSummary,
  resolveRovingTabIndex,
  resolveSeatStatusMeta,
  resolveSeatWorkStateMeta,
  resolveStatusDotKindFromRaw,
  shouldDismissOnEscape,
  stripControlChars,
  type AvatarActorKind,
  type ConfirmActionKind,
  type RoomTabId,
  type StatusDotKind,
} from "./uiPrimitivesAndRoomTabsUx";
import { Avatar } from "../components/ui/Avatar";
import { AvatarStack } from "../components/ui/AvatarStack";
import { Button } from "../components/ui/Button";
import { ConfirmInline } from "../components/ui/ConfirmInline";
import { DockCard } from "../components/ui/DockCard";
import { Drawer } from "../components/ui/Drawer";
import { EmptyState } from "../components/ui/EmptyState";
import { IconButton } from "../components/ui/IconButton";
import { Kbd } from "../components/ui/Kbd";
import { LogRow } from "../components/ui/LogRow";
import { Segmented } from "../components/ui/Segmented";
import { Sheet } from "../components/ui/Sheet";
import { StatusDot, StatusHalo } from "../components/ui/StatusDot";

async function waitPaint() {
  await act(async () => {
    await new Promise((resolve) => requestAnimationFrame(() => resolve(undefined)));
  });
}

let host: HTMLDivElement | null = null;
let root: Root | null = null;

function mount(node: ReactNode) {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  if (typeof globalThis.ResizeObserver === "undefined") {
    vi.stubGlobal("ResizeObserver", class { observe() {} unobserve() {} disconnect() {} });
  }
  host = document.createElement("div");
  document.body.appendChild(host);
  root = createRoot(host);
  act(() => root?.render(node));
  return host;
}

afterEach(() => {
  if (root) act(() => root?.unmount());
  root = null;
  host?.remove();
  host = null;
  document.body.innerHTML = "";
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("extractSafeInitial and avatarToneIndex", () => {
  it.each([
    ["alice", "A"],
    ["Bob", "B"],
    ["  charlie  ", "C"],
    ["林小满", "林"],
    ["🚀火箭", "🚀"],
    ["\u200b\u202e小助手", "小"],
    ["\u0000\u0007z", "Z"],
    ["", "?"],
    ["   ", "?"],
    ["\u200b\ufeff", "?"],
    ["9 号助手", "9"],
    ["éclair", "é"],
    ["👋", "👋"],
    ["\n\t  m", "M"],
  ])("extracts safe initial from %j -> %j", (input, expected) => {
    expect(extractSafeInitial(input)).toBe(expected);
  });

  it("strips control and bidi override characters cleanly", () => {
    expect(stripControlChars("a\u202eb\u200bc\u0000d\ufeff")).toBe("abcd");
  });

  it.each(["__proto__", "constructor", "toString", "valueOf", "hasOwnProperty", "", "小助手", "Codex"])(
    "hashes %j deterministically into valid bucket range",
    (seed) => {
      const first = avatarToneIndex(seed, 6);
      const second = avatarToneIndex(seed, 6);
      expect(first).toBe(second);
      expect(first).toBeGreaterThanOrEqual(0);
      expect(first).toBeLessThan(6);
    },
  );

  it.each([0, -5, Number.NaN, Number.POSITIVE_INFINITY])("clamps invalid bucket count %s to 1", (buckets) => {
    expect(avatarToneIndex("parlor", buckets)).toBe(0);
  });

  it("formats avatar icon sizes for sm/md/lg", () => {
    expect(resolveAvatarIconSize("sm")).toBe(15);
    expect(resolveAvatarIconSize("md")).toBe(18);
    expect(resolveAvatarIconSize("lg")).toBe(23);
  });

  it.each([
    ["me", "online", "林溪 · 我 · 在线"],
    ["human", "pending", "林溪 · 人类 · 待入群"],
    ["cloud", "paused", "林溪 · 云端助手 · 已暂停"],
    ["local", undefined, "林溪 · 电脑端助手"],
  ] as const)("formats avatar aria label for %s/%s", (actor, presence, expected) => {
    expect(formatAvatarAriaLabel({ name: "林溪", actor, presence })).toBe(expected);
  });

  it("falls back to 成员 when avatar name is blank", () => {
    expect(formatAvatarAriaLabel({ name: "  \u200b ", actor: "human" })).toBe("成员 · 人类");
  });
});

describe("resolveAvatarStack", () => {
  const sample = ["a", "b", "c", "d", "e", "f"];

  it.each([
    [4, 4, 2, "另有 2 人"],
    [6, 6, 0, null],
    [10, 6, 0, null],
    [0, 0, 6, "另有 6 人"],
    [-3, 0, 6, "另有 6 人"],
    [2.9, 2, 4, "另有 4 人"],
    [Number.NaN, 4, 2, "另有 2 人"],
  ])("handles max=%s accurately", (max, visibleLen, remaining, label) => {
    const result = resolveAvatarStack(sample, max);
    expect(result.visible).toHaveLength(visibleLen);
    expect(result.remaining).toBe(remaining);
    expect(result.overflowLabel).toBe(label);
    expect(result.visible.length + result.remaining).toBe(sample.length);
  });

  it("handles empty avatar list", () => {
    expect(resolveAvatarStack([], 4)).toEqual({ visible: [], remaining: 0, overflowLabel: null });
  });
});

describe("shortcut key normalization", () => {
  it.each([
    ["MacIntel", true],
    ["iPhone", true],
    ["iPad", true],
    ["Win32", false],
    ["Linux x86_64", false],
    ["", false],
  ])("detects Apple platform for %j -> %s", (platform, expected) => {
    expect(isApplePlatform(platform)).toBe(expected);
  });

  it.each([
    ["mod", true, "⌘"],
    ["mod", false, "Ctrl"],
    ["meta", true, "⌘"],
    ["command", false, "Ctrl"],
    ["ctrl", true, "⌃"],
    ["ctrl", false, "Ctrl"],
    ["alt", true, "⌥"],
    ["alt", false, "Alt"],
    ["shift", true, "⇧"],
    ["shift", false, "Shift"],
    ["enter", true, "↵"],
    ["return", false, "↵"],
    ["escape", true, "Esc"],
    ["esc", false, "Esc"],
    ["backspace", true, "⌫"],
    ["delete", true, "⌦"],
    ["delete", false, "Del"],
    ["tab", true, "⇥"],
    ["tab", false, "Tab"],
    ["arrowup", true, "↑"],
    ["arrowdown", true, "↓"],
    ["arrowleft", true, "←"],
    ["arrowright", true, "→"],
    ["k", true, "K"],
    ["s", false, "S"],
    ["  \u200b ", true, ""],
  ])("normalizes %j (apple=%s) -> %j", (raw, apple, expected) => {
    expect(normalizeKeyLabel(raw, { apple })).toBe(expected);
  });

  it("filters empty entries and formats accessible shortcut label", () => {
    expect(normalizeShortcutKeys(["mod", "", "  ", "k"], { apple: true })).toEqual(["⌘", "K"]);
    expect(formatShortcutAriaLabel(["mod", "shift", "k"], { apple: true })).toBe("Command + Shift + K");
    expect(formatShortcutAriaLabel(["mod", "enter"], { apple: false })).toBe("Ctrl + Enter");
    expect(formatShortcutAriaLabel(["ArrowLeft", "ArrowRight"], { apple: true })).toBe("左方向键 + 右方向键");
    expect(formatShortcutAriaLabel([], { apple: true })).toBe("");
  });
});

describe("roving tabindex and keyboard navigation", () => {
  it.each([
    [0, 3, "ArrowRight", [], 1],
    [2, 3, "ArrowRight", [], 0],
    [0, 3, "ArrowLeft", [], 2],
    [2, 3, "ArrowLeft", [], 1],
    [1, 4, "Home", [], 0],
    [1, 4, "End", [], 3],
    [0, 4, "ArrowRight", [1], 2],
    [2, 4, "ArrowLeft", [1], 0],
    [0, 4, "Home", [0], 1],
    [3, 4, "End", [3], 2],
    [1, 3, "Enter", [], 1],
    [1, 3, "ArrowDown", [], 1],
    [0, 3, "ArrowRight", [0, 1, 2], -1],
    [0, 0, "ArrowRight", [], -1],
    [-1, 3, "Home", [], 0],
  ])("navigates horizontal (%s/%s %s disabled=%j) -> %s", (currentIndex, total, key, disabledIndices, expected) => {
    expect(resolveNextRovingIndex({ currentIndex, total, key, disabledIndices })).toBe(expected);
  });

  it.each([
    [0, 3, "ArrowDown", 1],
    [2, 3, "ArrowDown", 0],
    [0, 3, "ArrowUp", 2],
    [1, 3, "ArrowRight", 1],
  ])("navigates vertical (%s/%s %s) -> %s", (currentIndex, total, key, expected) => {
    expect(resolveNextRovingIndex({ currentIndex, total, key, orientation: "vertical" })).toBe(expected);
  });

  it("ignores IME composition events in roving nav and escape checks", () => {
    expect(isImeOrComposingEvent({ isComposing: true })).toBe(true);
    expect(isImeOrComposingEvent({ keyCode: 229 })).toBe(true);
    expect(isImeOrComposingEvent({ isComposing: false, keyCode: 27 })).toBe(false);
    expect(resolveNextRovingIndex({ currentIndex: 0, total: 3, key: "ArrowRight", isComposing: true })).toBe(0);
    expect(resolveNextRovingIndex({ currentIndex: 0, total: 3, key: "ArrowRight", keyCode: 229 })).toBe(0);
  });

  it("assigns roving tabIndex 0 only to the active item", () => {
    expect(resolveRovingTabIndex(0, 0)).toBe(0);
    expect(resolveRovingTabIndex(1, 0)).toBe(-1);
    expect(resolveRovingTabIndex(2, 2)).toBe(0);
  });
});

describe("Drawer/Sheet focus trap and Escape dismissal", () => {
  it.each([
    [0, 3, true, 2],
    [2, 3, false, 0],
    [1, 3, false, null],
    [1, 3, true, null],
    [0, 1, false, 0],
    [0, 1, true, 0],
    [-1, 3, false, 0],
    [-1, 3, true, 2],
    [5, 3, false, 0],
    [0, 0, false, null],
  ])("computes focus trap target (%s/%s shift=%s) -> %s", (currentIndex, total, shiftKey, expected) => {
    expect(resolveFocusTrapTarget({ currentIndex, total, shiftKey })).toBe(expected);
  });

  it.each([
    [{ key: "Escape" }, true, true],
    [{ key: "Escape" }, false, false],
    [{ key: "Escape", isComposing: true }, true, false],
    [{ key: "Escape", keyCode: 229 }, true, false],
    [{ key: "Escape", defaultPrevented: true }, true, false],
    [{ key: "Enter" }, true, false],
  ])("evaluates shouldDismissOnEscape(%j, %s) -> %s", (event, dismissible, expected) => {
    expect(shouldDismissOnEscape(event, dismissible)).toBe(expected);
  });
});

describe("ConfirmInline timeout and state transitions", () => {
  it.each([
    [undefined, CONFIRM_INLINE_DEFAULT_TIMEOUT_MS],
    [Number.NaN, CONFIRM_INLINE_DEFAULT_TIMEOUT_MS],
    [0, 0],
    [-100, 0],
    [500, CONFIRM_INLINE_MIN_TIMEOUT_MS],
    [5000, 5000],
    [99_999, CONFIRM_INLINE_MAX_TIMEOUT_MS],
  ])("clamps confirm timeout %s -> %s", (raw, expected) => {
    expect(clampConfirmResetTimeoutMs(raw)).toBe(expected);
  });

  it.each([
    [0, 0],
    [-10, 0],
    [Number.NaN, 0],
    [1, 1],
    [1000, 1],
    [1001, 2],
    [8000, 8],
  ])("computes countdown seconds for %s ms -> %s", (ms, expected) => {
    expect(computeConfirmCountdownSeconds(ms)).toBe(expected);
  });

  it("handles two-step confirmation state transitions safely", () => {
    expect(nextConfirmInlineState({ armed: false, loading: false }, "arm")).toEqual({ armed: true, triggerConfirm: false });
    expect(nextConfirmInlineState({ armed: false, loading: false }, "confirm")).toEqual({ armed: true, triggerConfirm: false });
    expect(nextConfirmInlineState({ armed: true, loading: false }, "confirm")).toEqual({ armed: true, triggerConfirm: true });
    expect(nextConfirmInlineState({ armed: true, loading: false }, "cancel")).toEqual({ armed: false, triggerConfirm: false });
    expect(nextConfirmInlineState({ armed: true, loading: false }, "timeout")).toEqual({ armed: false, triggerConfirm: false });
    expect(nextConfirmInlineState({ armed: true, loading: true }, "timeout")).toEqual({ armed: true, triggerConfirm: false });
    expect(nextConfirmInlineState({ armed: true, loading: true }, "cancel")).toEqual({ armed: true, triggerConfirm: false });
    expect(nextConfirmInlineState({ armed: true, loading: true }, "confirm")).toEqual({ armed: true, triggerConfirm: false });
  });

  it.each(["remove_member", "revoke_invite", "pause_assistant", "leave_room", "delete_room", "generic"] as ConfirmActionKind[])(
    "provides plain-language confirm copy without jargon for %s",
    (kind) => {
      const copy = resolveConfirmInlineCopy(kind);
      expect(copy.confirmLabel.length).toBeGreaterThan(0);
      expect(copy.cancelLabel).toBe("取消");
      expect(hasDisallowedTechnicalJargon(copy.pendingHint)).toBe(false);
    },
  );
});

describe("status dots, log rows, badges, and room tabs domain helpers", () => {
  it.each([
    ["working", "working"],
    ["running", "working"],
    ["active", "working"],
    ["blocked", "attention"],
    ["pending", "attention"],
    ["needs_review", "done"],
    ["online", "done"],
    ["paused", "offline"],
    ["stopped", "offline"],
    ["idle", "idle"],
    ["__proto__", "idle"],
    ["unknown_xyz", "idle"],
  ] as const)("maps raw status %j -> %s", (raw, expected) => {
    expect(resolveStatusDotKindFromRaw(raw)).toBe(expected);
  });

  it("rejects jargon inside custom status dot labels", () => {
    expect(formatStatusDotAriaLabel("working", "XMTP syncing")).toBe(STATUS_DOT_LABELS.working);
    expect(formatStatusDotAriaLabel("done", "已完成核对")).toBe("已完成核对");
  });

  it.each([
    ["failed", "assertive"],
    ["running", "polite"],
    ["done", "polite"],
    ["waiting", "off"],
  ] as const)("maps log row aria-live for %s -> %s", (state, expected) => {
    expect(resolveLogRowAriaLive(state)).toBe(expected);
  });

  it.each([
    [0, 99, null],
    [-3, 99, null],
    [Number.NaN, 99, null],
    [1, 99, "1"],
    [99, 99, "99"],
    [100, 99, "99+"],
    [12, 9, "9+"],
  ])("normalizes badge count (%s, max=%s) -> %s", (count, max, expected) => {
    expect(normalizeBadgeCount(count, max)).toBe(expected);
  });

  it.each([
    ["room", "room", "region"],
    ["assistants", "assistants", "region"],
    ["search", "search", "status"],
    ["unknown", "room", "region"],
  ] as const)("resolves empty state scene/role for %s", (input, scene, role) => {
    expect(resolveEmptyStateScene(input)).toBe(scene);
    expect(resolveEmptyStateRole(scene)).toBe(role);
  });

  it.each([
    [390, 320],
    [320, 275],
    [200, 240],
    [1440, 320],
    [0, 320],
    [Number.NaN, 320],
  ])("clamps nav drawer width for viewport %s -> %s", (vw, expected) => {
    expect(clampNavDrawerWidth(vw)).toBe(expected);
  });

  it("resolves button aria-busy and icon label sanitization", () => {
    expect(resolveButtonAriaBusy(true)).toBe(true);
    expect(resolveButtonAriaBusy(false)).toBeUndefined();
    expect(resolveButtonAriaBusy(undefined)).toBeUndefined();
    expect(resolveIconButtonLabel("  \u200b关闭抽屉\u0007 ")).toBe("关闭抽屉");
  });

  it("resolves activity filter selection safely", () => {
    expect(resolveActivityFilterSelection("files", ["all", "approvals"])).toBe("all");
    expect(resolveActivityFilterSelection("approvals", ["all", "approvals"])).toBe("approvals");
    expect(resolveActivityFilterSelection("files", [])).toBe("all");
  });

  it("resolves seat work states and seat statuses without jargon", () => {
    expect(resolveSeatWorkStateMeta("idle").label).toBe("空闲");
    expect(resolveSeatWorkStateMeta("working").dotKind).toBe("working");
    expect(resolveSeatWorkStateMeta("blocked").tone).toBe("warn");
    expect(resolveSeatWorkStateMeta("needs_review").tone).toBe("ok");

    expect(resolveSeatStatusMeta({ paused: true, pending: false }).label).toBe("已停用");
    expect(resolveSeatStatusMeta({ paused: false, pending: true }).dotKind).toBe("attention");
    expect(resolveSeatStatusMeta({ paused: false, pending: false, responseMode: "watch" }).label).toBe("安静旁听");
    expect(resolveSeatStatusMeta({ paused: false, pending: false, responseMode: "active" }).label).toBe("积极发言");
    expect(resolveSeatStatusMeta({ paused: false, pending: false }).label).toBe("已入群");
  });

  it("resolves invite share expiry and rule action summaries", () => {
    expect(resolveInviteShareExpiryLabel(72)).toBe("分享链接 72 小时内有效。");
    expect(resolveInviteShareExpiryLabel(0)).toBe("分享链接 1 小时内有效。");
    expect(resolveInviteShareExpiryLabel(9999)).toBe("分享链接 720 小时内有效。");
    expect(resolveRoomRuleActionSummary("delete").confirmKind).toBe("delete_room");
    expect(resolveRoomRuleActionSummary("leave").confirmKind).toBe("leave_room");
  });

  it("keeps every exported copy constant free of engineering jargon", () => {
    const texts: string[] = [
      ...Object.values(AVATAR_ACTOR_LABELS),
      ...Object.values(AVATAR_PRESENCE_LABELS),
      ...Object.values(STATUS_DOT_LABELS),
      ...Object.values(LOG_ROW_STATE_LABELS),
      ...Object.values(DOCK_CARD_TONE_LABELS),
      ...ACTIVITY_FILTER_META.flatMap((m) => [m.label, m.hint]),
      ...Object.values(SEAT_WORK_STATE_META).map((m) => m.label),
    ];
    for (const tab of ["activity", "invite", "members", "rules"] as RoomTabId[]) {
      const base = getRoomTabEmptyState(tab);
      texts.push(base.title, base.description, base.actionLabel);
      const alt = getRoomTabEmptyState(tab, { filtered: true, locked: true });
      texts.push(alt.title, alt.description, alt.actionLabel);
    }
    for (const text of texts) {
      expect(hasDisallowedTechnicalJargon(text)).toBe(false);
    }
  });

  it.each([
    ["XMTP room", true],
    ["MCP server", true],
    ["webhook URL", true],
    ["Hub API error", true],
    ["scope list", true],
    ["0x1234abcd", true],
    ["vault locked", true],
    ["已加密 · 只有房内成员能看", false],
  ])("detects disallowed technical jargon in %j -> %s", (text, expected) => {
    expect(hasDisallowedTechnicalJargon(text)).toBe(expected);
  });
});

describe("UI primitive component integration", () => {
  it("renders Avatar with safe initial, data-tone and presence indicator", () => {
    const el = mount(createElement(Avatar, { actor: "human", name: "\u200balice", presence: "online" }));
    const img = el.querySelector('[role="img"]');
    expect(img?.getAttribute("aria-label")).toBe("alice · 人类 · 在线");
    expect(img?.getAttribute("data-tone")).toMatch(/^[0-5]$/u);
    expect(img?.textContent).toBe("A");
  });

  it("renders AvatarStack with group semantics and overflow tooltip", () => {
    const avatars = Array.from({ length: 5 }, (_, i) => ({ id: `u${i}`, actor: "human" as AvatarActorKind, name: `成员${i}` }));
    const el = mount(createElement(AvatarStack, { avatars, max: 3 }));
    expect(el.querySelector('[role="group"]')?.getAttribute("aria-label")).toBe("共 5 位参与者");
    expect(el.querySelector(".ui-avatar-stack__overflow")?.textContent).toBe("+2");
  });

  it("renders Kbd with accessible aria-label and returns null for empty keys", () => {
    const el = mount(createElement(Kbd, { keys: ["mod", "k"] }));
    const group = el.querySelector(".pd-kbd-group");
    expect(group?.getAttribute("role")).toBe("img");
    expect(group?.getAttribute("aria-label")).toContain("+ K");
    act(() => root?.render(createElement(Kbd, { keys: ["", "  "] })));
    expect(el.querySelector(".pd-kbd-group")).toBeNull();
  });

  it("renders Button aria-busy and IconButton sanitized label", () => {
    const el = mount(
      createElement(
        Fragment,
        null,
        createElement(Button, { loading: true }, "提交"),
        createElement(IconButton, { label: "  关闭\u200b " }, createElement("span", null, "×")),
      ),
    );
    expect(el.querySelector(".ui-button")?.getAttribute("aria-busy")).toBe("true");
    expect(el.querySelector(".ui-icon-button")?.getAttribute("aria-label")).toBe("关闭");
  });

  it("auto-resets ConfirmInline after timeout and pauses during loading", () => {
    vi.useFakeTimers();
    const onCancel = vi.fn();
    const onConfirm = vi.fn();
    const el = mount(
      createElement(ConfirmInline, {
        kind: "revoke_invite",
        autoResetMs: 2000,
        onCancel,
        onConfirm,
        children: "确认撤销邀请？",
      }),
    );
    expect(el.querySelector('[role="alertdialog"]')?.getAttribute("data-confirm-kind")).toBe("revoke_invite");
    expect(el.textContent).toContain("撤销邀请");
    act(() => {
      vi.advanceTimersByTime(2250);
    });
    expect(onCancel).toHaveBeenCalledTimes(1);

    onCancel.mockClear();
    act(() => root?.render(
      createElement(ConfirmInline, {
        kind: "delete_room",
        autoResetMs: 2000,
        loading: true,
        onCancel,
        onConfirm,
        children: "删除中",
      }),
    ));
    act(() => {
      vi.advanceTimersByTime(4000);
    });
    expect(onCancel).not.toHaveBeenCalled();
  });

  it("cancels ConfirmInline on Escape but ignores IME composition Escape", () => {
    const onCancel = vi.fn();
    const el = mount(
      createElement(ConfirmInline, {
        kind: "pause_assistant",
        autoResetMs: 0,
        onCancel,
        onConfirm: vi.fn(),
        children: "暂停助手？",
      }),
    );
    const dialog = el.querySelector<HTMLElement>(".ui-confirm")!;
    act(() => {
      dialog.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true, isComposing: true }));
    });
    expect(onCancel).not.toHaveBeenCalled();
    act(() => {
      dialog.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true }));
    });
    expect(onCancel).toHaveBeenCalledTimes(1);
  });

  it("renders DockCard with tone label, EmptyState compact/secondary action, LogRow live region, StatusDot label", () => {
    const el = mount(
      createElement(
        Fragment,
        null,
        createElement(DockCard, { tone: "attention", title: "确认发送" }),
        createElement(EmptyState, {
          scene: "search",
          compact: true,
          title: "未找到",
          secondaryAction: createElement("button", { type: "button" }, "重置"),
        }),
        createElement(LogRow, { state: "failed", title: "同步失败" }),
        createElement(StatusDot, { kind: "done" as StatusDotKind, label: "已核对" }),
        createElement(StatusHalo, { kind: "working", children: createElement("span", null, "工作中") }),
      ),
    );
    expect(el.querySelector(".pd-dock")?.getAttribute("aria-label")).toBe("需要你确认：确认发送");
    expect(el.querySelector(".pd-empty")?.className).toContain("pd-empty--compact");
    expect(el.querySelector(".pd-empty")?.getAttribute("role")).toBe("status");
    expect(el.querySelector(".pd-logrow")?.getAttribute("aria-live")).toBe("assertive");
    expect(el.querySelector(".pd-status-dot")?.getAttribute("aria-label")).toBe("已核对");
    expect(el.querySelector(".pd-status-halo")?.getAttribute("data-status-label")).toBe("推进中");
  });

  it("supports roving tabindex and skipping disabled items in Segmented", () => {
    const onChange = vi.fn();
    const el = mount(
      createElement(Segmented, {
        label: "筛选",
        value: "a",
        onChange,
        options: [
          { value: "a", label: "全部" },
          { value: "b", label: "禁用项", disabled: true },
          { value: "c", label: "待办" },
        ],
      }),
    );
    const group = el.querySelector<HTMLElement>(".ui-segmented")!;
    const buttons = Array.from(group.querySelectorAll<HTMLButtonElement>("button"));
    expect(buttons[0]?.tabIndex).toBe(0);
    expect(buttons[1]?.disabled).toBe(true);
    expect(buttons[2]?.tabIndex).toBe(-1);

    act(() => {
      group.dispatchEvent(new KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true, cancelable: true }));
    });
    expect(onChange).toHaveBeenCalledWith("c");
  });

  it("traps Tab/Shift+Tab inside open Drawer and respects dismissible={false}", async () => {
    const onClose = vi.fn();
    const el = mount(
      createElement(Drawer, {
        open: true,
        dismissible: false,
        onClose,
        title: "锁定抽屉",
        children: createElement(
          Fragment,
          null,
          createElement("button", { type: "button", "data-testid": "first-btn" }, "第一个"),
          createElement("button", { type: "button", "data-testid": "last-btn" }, "最后一个"),
        ),
      }),
    );
    await waitPaint();
    const first = document.querySelector<HTMLButtonElement>('[data-testid="first-btn"]')!;
    const close = document.querySelector<HTMLButtonElement>("[data-parlor-close]")!;
    // Glisse Modal renders [body, foot, header] in DOM order, so focusables cycle: first -> last -> close.
    close.focus();
    act(() => {
      document.dispatchEvent(new KeyboardEvent("keydown", { key: "Tab", bubbles: true, cancelable: true }));
    });
    expect(document.activeElement).toBe(first);

    first.focus();
    act(() => {
      document.dispatchEvent(new KeyboardEvent("keydown", { key: "Tab", shiftKey: true, bubbles: true, cancelable: true }));
    });
    expect(document.activeElement).toBe(close);

    act(() => {
      document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true }));
    });
    expect(onClose).not.toHaveBeenCalled();
    expect(el).toBeTruthy();
  });

  it("dismisses Sheet on Escape and ignores IME Escape", async () => {
    const onClose = vi.fn();
    mount(
      createElement(Sheet, {
        open: true,
        onClose,
        title: "底部弹层",
        children: createElement("button", { type: "button" }, "确定"),
      }),
    );
    await waitPaint();
    act(() => {
      document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true, isComposing: true }));
    });
    expect(onClose).not.toHaveBeenCalled();
    act(() => {
      document.dispatchEvent(new KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true }));
    });
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});

describe("extended boundary matrix for Wave 214C primitives and room tabs", () => {
  it.each([
    ["a", "A"], ["b", "B"], ["c", "C"], ["d", "D"], ["e", "E"], ["f", "F"],
    ["g", "G"], ["h", "H"], ["i", "I"], ["j", "J"], ["k", "K"], ["l", "L"],
    ["m", "M"], ["n", "N"], ["o", "O"], ["p", "P"], ["q", "Q"], ["r", "R"],
    ["s", "S"], ["t", "T"], ["u", "U"], ["v", "V"], ["w", "W"], ["x", "X"],
    ["y", "Y"], ["z", "Z"],
  ])("uppercases single ASCII letter %s -> %s", (raw, expected) => {
    expect(extractSafeInitial(raw)).toBe(expected);
  });

  it.each([
    [1, "1"], [2, "2"], [5, "5"], [10, "10"], [42, "42"], [98, "98"], [99, "99"],
    [100, "99+"], [101, "99+"], [250, "99+"], [9999, "99+"],
  ])("formats badge count %i accurately", (count, expected) => {
    expect(normalizeBadgeCount(count)).toBe(expected);
  });

  it.each([
    ["all", "全部"],
    ["approvals", "审批"],
    ["dialogue", "助手对话"],
    ["files", "文件"],
  ] as const)("maps activity filter %s to label %s", (id, label) => {
    const found = ACTIVITY_FILTER_META.find((item) => item.id === id);
    expect(found?.label).toBe(label);
    expect(found?.hint.length).toBeGreaterThan(0);
  });

  it.each([
    [320, 275], [360, 310], [375, 320], [390, 320], [412, 320],
    [600, 320], [768, 320], [1024, 320], [1280, 320], [1440, 320],
  ])("clamps NavDrawer width at viewport %ipx -> %ipx", (vw, expected) => {
    expect(clampNavDrawerWidth(vw)).toBe(expected);
  });

  it.each([
    [1, "分享链接 1 小时内有效。"],
    [12, "分享链接 12 小时内有效。"],
    [24, "分享链接 24 小时内有效。"],
    [48, "分享链接 48 小时内有效。"],
    [72, "分享链接 72 小时内有效。"],
    [168, "分享链接 168 小时内有效。"],
    [720, "分享链接 720 小时内有效。"],
    [800, "分享链接 720 小时内有效。"],
    [-5, "分享链接 1 小时内有效。"],
  ])("formats invite share expiry label for %ih", (hours, expected) => {
    expect(resolveInviteShareExpiryLabel(hours)).toBe(expected);
  });

  it.each([
    ["activity", false, false, "room"],
    ["activity", true, false, "search"],
    ["invite", false, false, "assistants"],
    ["members", false, false, "assistants"],
    ["members", false, true, "assistants"],
    ["rules", false, false, "room"],
  ] as const)("returns expected scene for room tab %s (filtered=%s locked=%s)", (tab, filtered, locked, scene) => {
    expect(getRoomTabEmptyState(tab, { filtered, locked }).scene).toBe(scene);
  });

  it.each([
    [0, 5, "ArrowRight", 1],
    [4, 5, "ArrowRight", 0],
    [0, 5, "ArrowLeft", 4],
    [2, 5, "Home", 0],
    [2, 5, "End", 4],
  ])("handles 5-item roving step (%i/%i %s) -> %i", (cur, total, key, expected) => {
    expect(resolveNextRovingIndex({ currentIndex: cur, total, key })).toBe(expected);
  });

  it.each([
    ["in_progress", "working"],
    ["needs_decision", "attention"],
    ["waiting", "attention"],
    ["completed", "done"],
    ["ready", "done"],
    ["removed", "offline"],
  ] as const)("maps extended raw status %s -> %s", (raw, expected) => {
    expect(resolveStatusDotKindFromRaw(raw)).toBe(expected);
  });

  it.each([
    ["\u0000\u0001hello\u0002", "hello"],
    ["a\u200cb\u200dc", "abc"],
    ["\u202aRTL\u202c", "RTL"],
    ["\u2066iso\u2069", "iso"],
    ["\u007fdel", "del"],
  ])("sanitizes icon button label %j -> %j", (raw, expected) => {
    expect(resolveIconButtonLabel(raw)).toBe(expected);
  });

  it.each([
    [1500, 1500],
    [1501, 1501],
    [10000, 10000],
    [29999, 29999],
    [30000, 30000],
  ])("preserves in-range confirm timeout %i", (ms, expected) => {
    expect(clampConfirmResetTimeoutMs(ms)).toBe(expected);
  });

  it.each([
    [250, 1],
    [500, 1],
    [1500, 2],
    [2500, 3],
    [7999, 8],
  ])("rounds countdown remaining %ims -> %is", (ms, expected) => {
    expect(computeConfirmCountdownSeconds(ms)).toBe(expected);
  });

  it("exposes plain Chinese labels for all StatusDot, LogRow, Avatar, and DockCard enums", () => {
    expect(Object.keys(AVATAR_ACTOR_LABELS)).toEqual(["me", "human", "cloud", "local"]);
    expect(Object.keys(AVATAR_PRESENCE_LABELS)).toEqual(["online", "paused", "pending"]);
    expect(Object.keys(STATUS_DOT_LABELS)).toEqual(["working", "attention", "idle", "done", "offline"]);
    expect(Object.keys(LOG_ROW_STATE_LABELS)).toEqual(["running", "done", "failed", "waiting"]);
    expect(Object.keys(DOCK_CARD_TONE_LABELS)).toEqual(["attention", "neutral"]);
  });

  it("returns distinct aria-labels for non-empty Avatar names across all actor kinds", () => {
    const labels = (["me", "human", "cloud", "local"] as AvatarActorKind[]).map((actor) =>
      formatAvatarAriaLabel({ name: "阿澈", actor }),
    );
    expect(new Set(labels).size).toBe(4);
  });

  it("resolves disabled focus trap index cleanly on single and empty sets", () => {
    expect(resolveFocusTrapTarget({ currentIndex: 0, total: -1, shiftKey: false })).toBeNull();
    expect(resolveFocusTrapTarget({ currentIndex: 2, total: 2, shiftKey: false })).toBe(0);
    expect(resolveFocusTrapTarget({ currentIndex: -3, total: 2, shiftKey: true })).toBe(1);
  });
});
