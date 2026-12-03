# Wave 45A–48B full-chain browser ratchets

One ordered live journey locking the Wave 45A/46C/47A/47B/47C/48A/48B production capabilities into the zero-retry regression suite.

## Sub-features

- `wave45a-fullsite-no-ghost` visits `/home`, `/agents`, `/approvals`, and `/rooms/:id` in both 1440px dark and 390px light modes. Every unopened `:is(.lg-sheet, .lg-dialog)[data-ahead]:not([open])` element must have computed `display: none`. Glisse warm-up is transient, so a document-start mutation observer must capture a real warm-up in every route/viewport cell at the moment the attribute appears; a cell with zero warm-up events fails as vacuous rather than passing silently.
- `wave45a-command-palette-single-layer` opens the shortcut card with `?` and the command palette with `Ctrl+K` in desktop dark and mobile light modes. Each surface must be exactly one visible liquid-glass dialog layer with one scrim and one card.
- `wave46c-shortcut-desktop-grid` requires the 1440px shortcut card to show four groups in a balanced 2×2 grid, with the close cross pinned to the right.
- `wave46c-shortcut-mobile-single-column` requires the 390px shortcut card to stack the four groups into one column with zero horizontal overflow.
- `wave47a-agents-offline-zero-console-error` proves `127.0.0.1:8790` is unreachable, then requires `/agents` to stay usable with zero recorded console errors, no visible red error strip, and either no local-discovery notice or the Wave49D calm offline notice with a rescan action.
- `wave47b-48a-approvals-o1` creates a real pending human approval and an extra active room through production APIs, enters `/approvals`, and requires exactly one `GET /api/v1/approvals`, zero `/api/v1/rooms/*/redemptions` requests, zero legacy `/api/v1/rooms` list fallback, and a sidebar whose room set exactly matches the visible active rooms returned by the global feed.
- `wave47c-landing-zero-wasm` requires `/` to show the pain-first hero and exactly four assistant role cards at 1440px and 390px. Both widths require `scrollWidth <= innerWidth`; both the CDP network log and the page resource graph must show zero WASM requests and zero WASM bytes.
- `wave48b-rhythm-lane-ask-prefill` writes a real blocked workstream heartbeat through the production API, opens the encrypted room, clicks the assistant rhythm lane, and requires the composer to contain exactly `@助手名 `. `wave48b-slash-menu-keyboard` requires `/` to open the refined one-shell action menu with all eight plain-Chinese actions and proves ArrowDown, ArrowUp, and Escape keyboard control.

## How to get to it (user POV)

- Hidden glass warm-up layers must never appear as ghosts when moving between workbench pages, widths, or themes.
- Opened keyboard help and the command palette should feel like one sheet of glass, not stacked duplicate panes.
- The shortcut card is a compact desktop reference and a one-column phone reference.
- When no local helper is running, `/agents` should calmly fall back to manual setup instead of throwing errors.
- `/approvals` should load all visible rooms and pending decisions in one global request, not one request per room.
- The landing page should explain the pain and the four assistant jobs before any encryption module is needed.

## Driving it

Preconditions: features 01 and 02 created the owner account and encrypted room, and feature 03 created a live assistant seat used by the Wave 48B rhythm-bar proof. The driver creates its own additional pending approval, active-room, and blocked-workstream fixtures through production HTTP APIs. It does not mutate the database directly.

```bash
.cursor/skills/verify-parlor/scripts/drive-wave45-48.sh "$PARLOR_RUN"
```

## Gotchas

- The network request recorder and `[data-ahead]` mutation observer are installed with `Page.addScriptToEvaluateOnNewDocument` before the measured navigations. Network evidence records only methods and paths, not request bodies or tokens. The warm-up observer records only tag class, timing, visibility, and computed style. Locked rooms can keep XMTP busy for roughly twenty seconds before the browser becomes idle, so the observer budget is deliberately generous.
- The console-error probe catches `console.error`, uncaught errors, and unhandled promise rejections. It does not count passive browser network-log entries that a caught `fetch` rejection can still leave in DevTools.
- The `/agents` check first proves that loopback port 8790 is unreachable. If another process owns that port, the driver fails as an invalid fixture rather than weakening the offline assertion.
- The landing proof uses both CDP network events and `performance.getEntriesByType('resource')`, so a cached or renamed XMTP WASM asset cannot satisfy the check silently.
