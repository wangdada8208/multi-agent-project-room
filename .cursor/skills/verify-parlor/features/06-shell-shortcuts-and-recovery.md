# Shell shortcuts and recovery

A signed-in human can move around the shell with keyboard shortcuts, keep single-key shortcuts from firing while editing, see the current page in the browser title, and receive a recovery card instead of a blank screen if the React tree fails.

## Sub-features

- `command-palette` opens with `Cmd/Ctrl+K`, focuses its search box, lists room, action, and theme entries, and executes navigation or theme actions.
- `shortcut-help` opens with `?`, shows the three Chinese groups **全局跳转 / 快速切房 / 房内指挥**, and closes with `Esc`.
- `editable-suppression` keeps `/`, `n`, and `?` as ordinary text while an input or textarea is focused; `Cmd/Ctrl+K` remains available.
- `creation-shortcut` opens the new-room drawer with `n` when focus is not editable; `G H/P/A/U` navigates the shell and `[`/`]` tour rooms in rail order.
- `room-entry-bootstrap-ratchet` requires the first keyboard entry from `/home` into a cold room to use one `bootstrap` request, one `analytics/track` request, one Wave56A revocation-gate read, at most one `home-summary` refresh, and one or two Wave56C-2 websocket-ticket mints, with zero legacy first-screen fanout and zero unaccounted Hub API requests.
- `dynamic-title` reflects the landing, room-list, agents, setup, and open-room context in `document.title`.
- `error-boundary` renders refresh, home, copy-details, and technical-details recovery controls instead of a blank page when a render error reaches the application boundary.

## How to get to it (user POV)

- From any signed-in shell page, press `Cmd`+`K` on macOS or `Ctrl`+`K` on Linux/Windows. Choose **新建房间**, **去接入助手**, **去待审批**, **查看快捷键**, or a room.
- Press `?` outside an editable control to open **快捷键**. Press `/` to focus **搜索房间** on the room list. Press `n` to open **新建房间**.
- While typing in a search box, composer, or other editable control, `/`, `n`, and `?` must remain text. `Cmd/Ctrl+K` is still the command-palette shortcut.
- The browser tab title changes with the page, for example **房间 · Parlor**, **接入助手 · Parlor**, and **房间名 · Parlor**.
- A healthy product path should never crash. If a render error does occur, the boundary card says **页面刚才出错了**, explains that room data is not lost, and offers **刷新页面**, **返回房间列表**, **复制错误详情**, and collapsed technical details.

## Driving it with browser-harness

Preconditions: a signed-in account with at least one room, normally the room left by feature 02. Run:

```bash
.cursor/skills/verify-parlor/scripts/drive-shell.sh "$PARLOR_RUN"
```

The driver uses real key events for `Ctrl+K`, `?`, `/`, `n`, `G` sequences, bracket room touring, text-entry suppression, and palette navigation. It creates a second synthetic room fixture so ordered cycling is real. On the first bracket entry from `/home`, it clears resource timings and requires exactly one room `bootstrap` request, exactly one `analytics/track` request, exactly one Wave56A `revocations` read, at most one `home-summary` refresh, and one or two Wave56C-2 `auth/ws-ticket` mints (the upper bound covers the development server's React StrictMode superseded effect). It requires zero `permissions`, `seats`, `redemptions`, `seat-work-states`, or `tasks` first-screen requests and zero unaccounted `/api/v1/` requests. It selects **深色模式** then **跟随系统** through the palette, and requires the shell account menu radio state, stored preference, and document theme to update immediately. It closes the create-room drawer through its visible close control. It asserts the room-list, agents, and room document titles. Because no healthy user path intentionally crashes, it then mounts the real shipped `ErrorBoundary` component in live Chromium with a throwing probe child and verifies the user-facing recovery card; that component proof does not claim a product-path crash.

## Gotchas

- `Esc` closes the command palette and shortcut help through the shell's top-layer handler. The create-room drawer has its own close control; do not assert that the global top-layer handler owns it.
- The room-search `/` shortcut falls back to opening the command palette on pages that do not have a `[data-shortcut-room-search]` input.
- Independent browser profiles can differ in modifier meaning. Use `Ctrl+K` in the Linux verification browser and record the platform.
- Do not retain technical details from a real crash beyond the synthetic probe message and a short sanitized excerpt.


## Wave 12A live regression additions

The live driver now uses real `ArrowDown` plus `Enter` key events in the command palette to open both `/agents` and `/approvals`, and asserts the **接入助手 · Parlor** and **待审批 · Parlor** titles. It also scans the default visible text of `/home`, `/agents`, `/approvals`, and the open room for bare `Agent`, `XMTP`, `Hub`, long `0x` addresses, `scope`, and stale **智能助手** wording; collapsed technical details are outside this default-visible assertion.
