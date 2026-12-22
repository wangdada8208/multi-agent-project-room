// @vitest-environment jsdom
import * as fc from "fast-check";
import { act } from "react";
import { createRoot } from "react-dom/client";
import { expect, it, vi } from "vitest";
import { Composer } from "../components/room/Composer";
import type { MentionCandidate } from "../lib/domain/mentions";
import { roomShortcut } from "../lib/domain/roomShortcuts";
import { propertySeed } from "./propertyTestUtils";

it("only routes room shortcuts outside edits, overlays, and IME with the matching modifiers", () => {
  fc.assert(fc.property(
    fc.record({
      key: fc.oneof(fc.constantFrom("/", "@", "."), fc.string()),
      keyCode: fc.constantFrom(0, 229),
      isComposing: fc.boolean(),
      defaultPrevented: fc.boolean(),
      repeat: fc.boolean(),
      altKey: fc.boolean(),
      ctrlKey: fc.boolean(),
      metaKey: fc.boolean(),
      shiftKey: fc.boolean(),
    }),
    fc.record({ editing: fc.boolean(), overlayOpen: fc.boolean(), canCompose: fc.boolean() }),
    (event, context) => {
      const result = roomShortcut(event, context);
      if (result) {
        expect(context.editing || context.overlayOpen).toBe(false);
        expect(event.isComposing || event.keyCode === 229 || event.defaultPrevented || event.repeat || event.altKey).toBe(false);
        if (result === "inspector") {
          expect(event.key).toBe(".");
          expect(Number(event.ctrlKey) + Number(event.metaKey)).toBe(1);
          expect(event.shiftKey).toBe(false);
        } else {
          expect(context.canCompose).toBe(true);
          expect(event.ctrlKey || event.metaKey).toBe(false);
          expect(event.key).toBe(result === "slash" ? "/" : "@");
          if (result === "slash") expect(event.shiftKey).toBe(false);
        }
      }
    },
  ), { seed: propertySeed(74), numRuns: 1000 });
});

it("cycles through visible enabled options in both menus and keeps Escape dismissed with focus in the draft", () => {
  vi.stubGlobal("IS_REACT_ACT_ENVIRONMENT", true);
  try {
    fc.assert(fc.property(
      fc.constantFrom("/", "@"),
      fc.array(fc.boolean(), { maxLength: 7 }),
      fc.array(fc.constantFrom("ArrowUp", "ArrowDown"), { minLength: 2, maxLength: 20 }),
      (token, paused, arrows) => {
        const host = document.createElement("div");
        document.body.append(host);
        const root = createRoot(host);
        const onSend = vi.fn(() => true);
        const candidates = paused.map((disabled, index): MentionCandidate => ({
          id: String(index), name: `小助手${index}`, actor: index % 2 ? "human" : "local", disabled,
        }));
        const render = () => act(() => root.render(
          <Composer disabled={false} candidates={candidates} onlineAgents={[]} onSend={onSend} />,
        ));
        try {
          render();
          const input = host.querySelector("textarea");
          if (!input) throw new Error("Missing composer");
          const press = (key: string) => {
            const event = new KeyboardEvent("keydown", { key, bubbles: true, cancelable: true });
            act(() => input.dispatchEvent(event));
            return event.defaultPrevented;
          };
          act(() => {
            input.focus();
            Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value")?.set?.call(input, token);
            input.dispatchEvent(new Event("input", { bubbles: true }));
          });
          const options = Array.from(document.body.querySelectorAll('[role="option"]:not(:disabled)'), (option) => option.id);
          let index = 0;
          expect(input.getAttribute("aria-activedescendant")).toBe(options[index] ?? null);
          for (const arrow of arrows) {
            expect(press(arrow)).toBe(options.length > 0);
            if (options.length > 0) {
              if (arrow === "ArrowUp") index = index === 0 ? options.length - 1 : index - 1;
              else index = index + 1 === options.length ? 0 : index + 1;
            }
            expect(input.getAttribute("aria-activedescendant")).toBe(options[index] ?? null);
          }
          expect(press("Escape")).toBe(true);
          render();
          expect(press("Escape")).toBe(false);
          expect(document.body.querySelector('[role="listbox"]')).toBeNull();
          expect(input.getAttribute("aria-activedescendant")).toBeNull();
          expect(document.activeElement).toBe(input);
          expect(input.value).toBe(token);
          expect(onSend).not.toHaveBeenCalled();
        } finally {
          act(() => root.unmount());
          host.remove();
        }
      },
    ), { seed: propertySeed(75), numRuns: 60 });
  } finally {
    vi.unstubAllGlobals();
  }
});
