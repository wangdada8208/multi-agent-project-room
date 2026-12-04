# Solo room and encrypted chat

A signed-in human can create a room alone, unlock or create the browser encryption identity, let the owner client bind the XMTP group, send safe rich text, and recover authorized history in the same browser identity.

## Sub-features

- `solo-create` creates a blank or templated room from the workbench, onboarding, `n`, or command palette.
- `solo-encrypt` verifies dual-passphrase first-time creation, optional browser-session unlock, owner automatic group binding, manual lock and reload behavior. The same-passphrase re-unlock budget is asserted in feature 09 after the immediate-lock zero-plaintext proof.
- `solo-chat` sends XMTP messages and proves safe Markdown rendering, including headings, quotes, tables, and safe links.
- `solo-search` searches locally synchronized encrypted messages and discloses the local-only boundary.
- `hub-plaintext-boundary` proves encrypted room bodies are absent from Hub history, search, database rows, and logs.
- `empty-room-next-steps` requires the unlocked empty room to show the two plain-Chinese numbered next steps: **1. 接入电脑端或云端助手，或直接发消息交代任务** and **2. 需要协作时随时点右上角「邀请」拉同事入房**.
- `wave29b-mobile-create` requires the 390px empty home and create-room drawer to keep visible interactive controls at least 44px square, onboarding step numbers at least 4.5:1 in light and dark, and the drawer submit footer sticky at the bottom without horizontal overflow.
- `owner-lock-reset-recovery` verifies exact-word destructive-reset confirmation, honest lock state, and the sole-owner recovery exit.

## How to get to it (user POV)

- From `/home`, choose **新建房间**, the room-grid creation card, `n`, or **新建房间** in the `Cmd/Ctrl+K` command palette. The icon-only rail control named **创建房间** goes to `/setup` and is not the primary creation path.
- First-time users can start from the focused onboarding card. Creation navigates directly to `/rooms/<roomId>`, not `/setup/<roomId>`.
- In the room lock card, first use shows **设置口令** and **确认口令**. the fixed copy **刷新页面后需要重新输入口令。** is explicit. The unlocked key is memory-only; a full reload requires the passphrase again, and neither `localStorage` nor `sessionStorage` may contain `mapr-xmtp-session-unlock`. The owner then sees automatic **正在开启端到端加密…** progress and finally **端到端加密对话已就绪**.
- Reopen the room from **我的房间** or the room grid. Use the icon button with accessible name **本机搜索加密消息** for local search.

## Driving it with browser-harness

Preconditions: a synthetic signed-in user, a fresh browser identity or known disposable passphrase, and an available XMTP development network.

Run:

```bash
.cursor/skills/verify-parlor/scripts/drive-solo-room.sh "$PARLOR_RUN"
```

If the real XMTP first-unlock handoff reaches the product's designed bounded timeout, the driver clicks the visible recovery action exactly once and still requires final encrypted readiness. The Wave 64C unlock recovery is stage-specific — **重新尝试** (opening), **重新尝试连接** (connecting), or **重新尝试同步** (syncing) — while the room status card keeps **重试开启** and **重试连接**; the driver probes the stage-specific label before the generic prefix and records which one it clicked. `zero_retries=true` means the ordered browser driver itself is never rerun; it does not forbid one explicit user-visible product recovery action.

The driver first measures the 390px empty home and create-room drawer against the Wave 29B touch/contrast/sticky-footer invariants. It creates a blank room, uses the in-room lock card, proves the memory-only unlock explanation and the absence of Web Storage key material, waits for automatic owner binding, proves the two plain-Chinese numbered next steps in the still-empty room, sends a plain synthetic message, sends Markdown containing a safe link plus hostile `javascript:`/raw-HTML text, sends a real rich message with a heading, quote, wide table, and safe external link, reloads, re-enters the passphrase as required, and searches the locally synchronized history. At 390px it proves the table scrolls inside its own container without page horizontal overflow and that the room sheet is titled **房间信息**, never **房间检查器**. It also checks authenticated Hub history/search (`body_not_on_hub`), zero Hub `messages` rows, and absence of the synthetic plaintext from the Hub log. Screenshots are best-effort in headless Chromium; JSONL state transitions are mandatory.

Manual or debugging passes should additionally verify: passphrase mismatch error, wrong-password error, manual **立即锁定**, logout clearing the session unlock, encrypted draft restoration, template-preview plain-language summaries, and bind/network retry copy. `/setup/<roomId>` is a secondary legacy/full-wizard path, not the primary new-room path; if it loses the unlocked session, record that as a product gap.

## Gotchas

- There is no separate persistent “sent” receipt. The correct success condition is appearance in the XMTP-backed room log.
- XMTP search is local-only, limited to synchronized history, bounded, and sender-filterable. Hub search for an encrypted room should return no body with `body_not_on_hub`.
- A browser identity that creates a new XMTP installation may not decrypt pre-installation history. If reload/unlock succeeds but old messages do not return, record the exact split as a product gap; do not weaken the history expectation.
- Use synthetic text and a disposable passphrase. Preserve delivery evidence without retaining secrets.


## Wave 12A live regression additions

The live driver now also proves these current-room surfaces in Chromium:

- At 390×844, the empty ready room keeps **接入助手** and **邀请同事** visible inside the viewport; both are at least 44px high. The first action is primary-styled and the second is secondary-styled; “two first actions” must not be documented as two visually primary buttons.
- Two same-sender messages inside five minutes render as a continuation group: the second article has no repeated visual header and uses compact continuation time.
- A fenced code block renders inside `.wb-code`, creates no raw script element, and a real pointer click on **复制代码** shows copied feedback. A synthetic DOM click is insufficient because it is not a clipboard user gesture.
- At 390×844, encrypted search uses two full-width rows, types and finds the local message, discloses **仅覆盖本机已同步消息**, and clicking the result scrolls to it with `.wb-search-hit`.


## Wave 13A owner recovery live regression

Run the destructive recovery proof only after every other XMTP-dependent journey is finished:

```bash
.cursor/skills/verify-parlor/scripts/drive-owner-recovery.sh "$PARLOR_RUN"
```

The driver creates a separate sole-owner room, verifies the memory-only session wording, proves the desktop encryption badge visibly says **加密未解锁** before unlock and **已端到端加密** only after readiness; at 390px the intentional icon-only badge keeps the full state in its accessible name and a minimum 44px target, reloads without opting into tab persistence, requires the exact word **重设** before reset, creates a replacement key, and requires the owner-specific `notInGroup` recovery card. That card must not say **请向房主索取邀请链接** to the owner; it must explain that the old conversation cannot be recovered and must offer **新建一个房间** as a real `/home` exit.

## Wave 16A live regression additions

The live driver now proves the exact Wave 15C unlock-help states before submit: unchecked means refresh or closing the tab requires the passphrase again; checked means only the current tab retains the unlock and closing the tab, logout, or manual lock clears it. The rich-text proof uses an actually sent XMTP message, not a component fixture: the DOM must contain a real `<table>`, `<blockquote>`, heading element, and safe `<a>`, while `javascript:` links remain inert. At 390×844 the table wrapper must accept horizontal scrolling and `document`/`body` must not overflow horizontally. The mobile room panel title and accessibility labels must use **房间信息** and must not contain **房间检查器**.

## Wave 16B/17B live regression additions

- Before any room exists, the zero-room `/home` must not render `.wb-home-status`; the cross-room strip is only for accounts with rooms (see feature 08 for the populated-strip assertions).
- After the owner binding completes, the driver writes a long multi-line synthetic text into the real OS clipboard, focuses the composer, and sends a genuine Ctrl+V keystroke. The send control must leave the disabled `empty` state and reach `ready` within 500ms of the paste, with the textarea capped at its maximum height and internal scrolling. The proof uses `02-paste-send-ready.png` plus the measured activation time in the JSONL; a DOM-level `insertText` is not a paste and does not satisfy this assertion.

## Wave 19B–24 cross-reference

The encrypted acceptance checklist, chat-message **记为待办**, immediate-lock DOM clearing, deferred WASM prewarm, and 15-second bounded-recovery invariant are verified in feature 09 because they require the provisioned helper seat and composite network/state fixtures. This feature continues to own the basic unlock, encrypted history, Markdown, search, and Hub zero-plaintext boundaries.
