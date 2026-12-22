import fc from "fast-check";
import { describe, expect, it } from "vitest";
import {
  DEFAULT_COMPOSER_WRITE_MAX_CHARS,
  DEFAULT_COPY_FAILURE_MS,
  buildCalmErrorReport,
  clampComposerWritePayload,
  cleanCodeCopyPayload,
  computeMenuScrollDelta,
  dedupeComposerActionIds,
  detectUnclosedCodeFence,
  formatCalmErrorReport,
  formatCopyStatusLabel,
  hasFencedCodeBlock,
  moveComposerOptionIndex,
  normalizeComposerActionQuery,
  normalizeFenceLanguage,
  resolveComposerMenuKeyAction,
  resolveCopyFeedbackDurationMs,
  sanitizeDiagnosticErrorType,
  sanitizeDiagnosticPath,
  shouldUseStreamRenderer,
  stabilizeStreamingMarkdown,
} from "./streamingMarkdownAndComposerUx";

const OPTS = { seed: 220_0800, numRuns: 100 };

describe("Wave 220C fast-check streaming Markdown properties", () => {
  it("cleanCodeCopyPayload is idempotent", () => {
    fc.assert(
      fc.property(fc.string(), (s) => {
        const once = cleanCodeCopyPayload(s);
        expect(cleanCodeCopyPayload(once)).toBe(once);
      }),
      OPTS,
    );
  });

  it("cleanCodeCopyPayload never leaves CRLF, CR, NUL, or zero-width noise", () => {
    fc.assert(
      fc.property(
        fc.array(fc.constantFrom("a", "  ", "\t", "\n", "\r\n", "\r", "\u0000", "\u200B", "\u200C", "\u200D", "\u2060", "\uFEFF", "中")),
        (parts) => {
          const out = cleanCodeCopyPayload(parts.join(""));
          expect(out).not.toMatch(/[\r\u0000-\u0008\u000B\u000C\u000E-\u001F\u007F\u200B-\u200D\u2060\uFEFF]/u);
        },
      ),
      OPTS,
    );
  });

  it("cleanCodeCopyPayload preserves exact indentation and line count for clean text", () => {
    fc.assert(
      fc.property(
        fc.array(
          fc.record({
            indent: fc.constantFrom("", "  ", "    ", "\t", "\t  "),
            body: fc.string({ maxLength: 20 }).map((s) => s.replace(/[\r\n\u0000-\u001F\u007F\u200B-\u200D\u2060\uFEFF]/gu, "x")),
          }),
          { minLength: 1, maxLength: 12 },
        ),
        (lines) => {
          const input = lines.map((l) => `${l.indent}${l.body}`).join("\n");
          expect(cleanCodeCopyPayload(input)).toBe(input);
        },
      ),
      OPTS,
    );
  });

  it("normalizeFenceLanguage is idempotent, lowercase, bounded <= 24 chars", () => {
    fc.assert(
      fc.property(fc.string(), (raw) => {
        const out = normalizeFenceLanguage(raw);
        expect(out.length).toBeLessThanOrEqual(24);
        expect(out).toBe(out.toLowerCase());
        expect(out).toMatch(/^[a-z0-9_+#.-]*$/u);
        expect(normalizeFenceLanguage(out)).toBe(out);
      }),
      OPTS,
    );
  });

  it("stabilizeStreamingMarkdown always produces balanced fences (idempotent)", () => {
    const langArb = fc.constantFrom("", "ts", "python", "json", "diff", "bash", "rust");
    const markerArb = fc.constantFrom("```", "````", "~~~", "~~~~");
    const lineArb = fc.constantFrom("const x = 1;", "  return x;", "你好", "", "end");
    fc.assert(
      fc.property(markerArb, langArb, fc.array(lineArb, { maxLength: 8 }), fc.boolean(), (marker, lang, body, closeIt) => {
        const raw = `${marker}${lang}\n${body.join("\n")}${closeIt ? `\n${marker}` : ""}`;
        const first = stabilizeStreamingMarkdown(raw);
        expect(detectUnclosedCodeFence(first.text)).toBeNull();
        expect(first.closedFence).toBe(!closeIt);
        if (!closeIt) expect(first.openLanguage).toBe(normalizeFenceLanguage(lang));
        const second = stabilizeStreamingMarkdown(first.text);
        expect(second.text).toBe(first.text);
        expect(second.closedFence).toBe(false);
      }),
      OPTS,
    );
  });

  it("hasFencedCodeBlock implies shouldUseStreamRenderer", () => {
    fc.assert(
      fc.property(fc.string(), (text) => {
        if (hasFencedCodeBlock(text)) {
          expect(shouldUseStreamRenderer(text)).toBe(true);
        }
        if (text.length > 1200) {
          expect(shouldUseStreamRenderer(text)).toBe(true);
        }
      }),
      OPTS,
    );
  });

  it("resolveCopyFeedbackDurationMs always stays inside safe bounds", () => {
    fc.assert(
      fc.property(
        fc.constantFrom("copied", "fallback_copied", "failed") as fc.Arbitrary<"copied" | "fallback_copied" | "failed">,
        fc.double({ noNaN: false, noDefaultInfinity: false }),
        (outcome, raw) => {
          const ms = resolveCopyFeedbackDurationMs(outcome, raw);
          expect(Number.isInteger(ms)).toBe(true);
          if (outcome === "failed") {
            expect(ms).toBe(DEFAULT_COPY_FAILURE_MS);
          } else {
            expect(ms).toBeGreaterThanOrEqual(400);
            expect(ms).toBeLessThanOrEqual(10_000);
          }
        },
      ),
      OPTS,
    );
  });

  it("formatCopyStatusLabel never returns empty string", () => {
    fc.assert(
      fc.property(
        fc.constantFrom("idle", "copied", "fallback_copied", "failed") as fc.Arbitrary<"idle" | "copied" | "fallback_copied" | "failed">,
        fc.string(),
        (state, label) => {
          expect(formatCopyStatusLabel(state, label).length).toBeGreaterThan(0);
        },
      ),
      OPTS,
    );
  });
});

describe("Wave 220C fast-check composer menu properties", () => {
  it("moveComposerOptionIndex always returns an in-bounds integer", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: -50, max: 200 }),
        fc.integer({ min: -5, max: 80 }),
        fc.constantFrom("next", "previous", "first", "last", "page_up", "page_down") as fc.Arbitrary<"next" | "previous" | "first" | "last" | "page_up" | "page_down">,
        fc.integer({ min: -2, max: 30 }),
        (index, count, dir, pageSize) => {
          const next = moveComposerOptionIndex(index, count, dir, pageSize);
          expect(Number.isInteger(next)).toBe(true);
          if (count <= 0) {
            expect(next).toBe(0);
          } else {
            expect(next).toBeGreaterThanOrEqual(0);
            expect(next).toBeLessThan(count);
          }
        },
      ),
      OPTS,
    );
  });

  it("next and previous are exact inverses for any count >= 1", () => {
    fc.assert(
      fc.property(fc.integer({ min: 1, max: 100 }), fc.nat(500), (count, start) => {
        const idx = start % count;
        expect(moveComposerOptionIndex(moveComposerOptionIndex(idx, count, "next"), count, "previous")).toBe(idx);
        expect(moveComposerOptionIndex(moveComposerOptionIndex(idx, count, "previous"), count, "next")).toBe(idx);
      }),
      OPTS,
    );
  });

  it("page_down and page_up are monotonic and bounded", () => {
    fc.assert(
      fc.property(fc.integer({ min: 1, max: 60 }), fc.nat(500), fc.integer({ min: 1, max: 15 }), (count, start, page) => {
        const idx = start % count;
        const down = moveComposerOptionIndex(idx, count, "page_down", page);
        const up = moveComposerOptionIndex(idx, count, "page_up", page);
        expect(down).toBeGreaterThanOrEqual(idx);
        expect(up).toBeLessThanOrEqual(idx);
      }),
      OPTS,
    );
  });

  it("computeMenuScrollDelta places option inside viewport in one step", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: -200, max: 200 }),
        fc.integer({ min: 20, max: 400 }),
        fc.integer({ min: -300, max: 500 }),
        fc.integer({ min: 1, max: 100 }),
        (menuTop, menuHeight, optionTop, optionHeight) => {
          const menuBottom = menuTop + menuHeight;
          const optionBottom = optionTop + optionHeight;
          const delta = computeMenuScrollDelta(menuTop, menuBottom, optionTop, optionBottom);
          if (optionTop >= menuTop && optionBottom <= menuBottom) {
            expect(delta).toBe(0);
          } else if (optionTop < menuTop) {
            expect(delta).toBeLessThan(0);
            expect(optionTop - delta).toBe(menuTop);
          } else {
            expect(delta).toBeGreaterThan(0);
            expect(optionBottom - delta).toBe(menuBottom);
          }
        },
      ),
      OPTS,
    );
  });

  it("dedupeComposerActionIds yields unique non-empty ids preserving first occurrence order", () => {
    fc.assert(
      fc.property(
        fc.array(fc.record({ id: fc.constantFrom("", "a", "b", "c", "d", "e"), seq: fc.nat() }), { maxLength: 30 }),
        (items) => {
          const out = dedupeComposerActionIds(items);
          const ids = out.map((x) => x.id);
          expect(new Set(ids).size).toBe(ids.length);
          expect(ids.every((id) => id.length > 0)).toBe(true);
          for (const entry of out) {
            expect(entry).toBe(items.find((i) => i.id === entry.id));
          }
        },
      ),
      OPTS,
    );
  });

  it("normalizeComposerActionQuery is idempotent", () => {
    fc.assert(
      fc.property(fc.string(), (q) => {
        const once = normalizeComposerActionQuery(q);
        expect(normalizeComposerActionQuery(once)).toBe(once);
      }),
      OPTS,
    );
  });

  it("resolveComposerMenuKeyAction rejects any event with a modifier key", () => {
    fc.assert(
      fc.property(
        fc.constantFrom("Escape", "ArrowDown", "ArrowUp", "Home", "End", "PageUp", "PageDown", "Enter", "Tab"),
        fc.boolean(),
        fc.boolean(),
        fc.boolean(),
        fc.boolean(),
        (key, shiftKey, ctrlKey, metaKey, altKey) => {
          const action = resolveComposerMenuKeyAction({ key, shiftKey, ctrlKey, metaKey, altKey });
          if (shiftKey || ctrlKey || metaKey || altKey) {
            expect(action).toBeNull();
          } else {
            expect(action).not.toBeNull();
          }
        },
      ),
      OPTS,
    );
  });

  it("clampComposerWritePayload respects length cap and leaves no lone leading surrogate", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 300 }), fc.integer({ min: 1, max: 120 }), (raw, cap) => {
        const out = clampComposerWritePayload(raw, cap);
        expect(out.length).toBeLessThanOrEqual(cap);
        if (out.length > 0) {
          const last = out.charCodeAt(out.length - 1);
          expect(last >= 0xD800 && last <= 0xDBFF).toBe(false);
        }
        expect(clampComposerWritePayload(out, DEFAULT_COMPOSER_WRITE_MAX_CHARS)).toBe(out);
      }),
      OPTS,
    );
  });
});

describe("Wave 220C fast-check calm error recovery properties", () => {
  it("sanitizeDiagnosticPath always strips /shared/ secrets, query, hash, and control chars", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 60 }), fc.string({ maxLength: 40 }), (suffix, extra) => {
        const raw = `/shared/${suffix}?token=${extra}#${extra}`;
        const safe = sanitizeDiagnosticPath(raw);
        expect(safe).toBe("/shared/<已隐藏>");
      }),
      OPTS,
    );
  });

  it("sanitizeDiagnosticPath always starts with / and has no query/hash/CR/LF", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 80 }), (raw) => {
        const safe = sanitizeDiagnosticPath(raw);
        expect(safe.startsWith("/")).toBe(true);
        expect(safe).not.toMatch(/[?#\r\n\t\u0000-\u001F\u007F]/u);
      }),
      OPTS,
    );
  });

  it("sanitizeDiagnosticErrorType always returns closed alphanumeric shape", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 60 }), (raw) => {
        const safe = sanitizeDiagnosticErrorType(raw);
        expect(safe).toMatch(/^[A-Za-z][A-Za-z0-9]{0,31}$/u);
      }),
      OPTS,
    );
  });

  it("buildCalmErrorReport + formatCalmErrorReport always yield 4 lines with redacted shared path", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 30 }), fc.string({ maxLength: 40 }), fc.nat(2_000_000_000_000), (secret, errName, nowMs) => {
        const report = buildCalmErrorReport(`/shared/${secret}`, errName, nowMs);
        expect(report.code).toMatch(/^P-[0-9A-Z]{6}$/u);
        expect(report.path).toBe("/shared/<已隐藏>");
        expect(report.type).toMatch(/^[A-Za-z][A-Za-z0-9]{0,31}$/u);
        const text = formatCalmErrorReport(report);
        expect(text.split("\n")).toHaveLength(4);
      }),
      OPTS,
    );
  });

  it("full next/previous cycle visits every option exactly once", () => {
    fc.assert(
      fc.property(fc.integer({ min: 1, max: 40 }), fc.nat(200), (count, start) => {
        const init = start % count;
        for (const dir of ["next", "previous"] as const) {
          let cur = init;
          const seen = new Set<number>();
          for (let i = 0; i < count; i += 1) {
            seen.add(cur);
            cur = moveComposerOptionIndex(cur, count, dir);
          }
          expect(cur).toBe(init);
          expect(seen.size).toBe(count);
        }
      }),
      OPTS,
    );
  });

  it("first always returns 0 and last always returns count - 1 for count >= 1", () => {
    fc.assert(
      fc.property(fc.integer({ min: 1, max: 200 }), fc.integer({ min: -100, max: 300 }), (count, index) => {
        expect(moveComposerOptionIndex(index, count, "first")).toBe(0);
        expect(moveComposerOptionIndex(index, count, "last")).toBe(count - 1);
      }),
      OPTS,
    );
  });

  it("stabilizeStreamingMarkdown keeps cleaned original as an exact prefix", () => {
    fc.assert(
      fc.property(fc.string({ maxLength: 120 }), (raw) => {
        const cleaned = cleanCodeCopyPayload(raw);
        const out = stabilizeStreamingMarkdown(raw);
        expect(out.text.startsWith(cleaned)).toBe(true);
      }),
      OPTS,
    );
  });

  it("cleanCodeCopyPayload preserves line count when converting CRLF and CR", () => {
    fc.assert(
      fc.property(
        fc.array(fc.constantFrom("code", "  indent", "中文"), { minLength: 1, maxLength: 10 }),
        fc.constantFrom("\n", "\r\n", "\r"),
        (lines, sep) => {
          const out = cleanCodeCopyPayload(lines.join(sep));
          expect(out.split("\n")).toHaveLength(lines.length);
        },
      ),
      OPTS,
    );
  });

  it("sanitizeDiagnosticPath preserves clean room routes while stripping query and hash", () => {
    const slugArb = fc.stringMatching(/^[a-z0-9-]{1,20}$/);
    fc.assert(
      fc.property(slugArb, fc.string({ maxLength: 20 }), fc.string({ maxLength: 20 }), (slug, q, h) => {
        const safe = sanitizeDiagnosticPath(`/rooms/${slug}?k=${q}#${h}`);
        expect(safe).toBe(`/rooms/${slug}`);
      }),
      OPTS,
    );
  });

  it("computeMenuScrollDelta is strictly 0 for every contained option", () => {
    fc.assert(
      fc.property(
        fc.integer({ min: 0, max: 200 }),
        fc.integer({ min: 10, max: 300 }),
        fc.integer({ min: 0, max: 9 }),
        fc.integer({ min: 1, max: 9 }),
        (menuTop, menuHeight, topOff, optHeight) => {
          const menuBottom = menuTop + menuHeight;
          const optionTop = menuTop + topOff;
          const optionBottom = Math.min(menuBottom, optionTop + optHeight);
          expect(computeMenuScrollDelta(menuTop, menuBottom, optionTop, optionBottom)).toBe(0);
        },
      ),
      OPTS,
    );
  });
});
