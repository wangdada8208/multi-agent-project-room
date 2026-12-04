# Wave 40A–40C workstream, attachment, and unlock ratchets

One composite live journey locking the Wave 40 product and performance invariants into the zero-retry regression suite.

## Sub-features

- `wave40a-locked-first-screen-zero-workstreams` requires a locked room first screen to issue exactly zero `/api/v1/rooms/*/workstreams` requests before any Level-1 expansion.
- `wave40a-level1-on-demand-fetch` requires expanding the Level-1 现在 overview in the locked room to trigger the on-demand workstream fetch.
- `wave40a-graceful-fallback-copy` requires the assistant surface to use plain-language fallback copy when seats have no heartbeat metadata, with zero machine stage vocabulary (`analyzing`, `awaiting_review`, `workstream`, ...).
- `wave40a-multi-assistant-heartbeats` writes two real helper-owned heartbeats (blocked + review) through `POST /api/v1/rooms/{room}/workstreams/heartbeat` and requires the rhythm bar to render both lanes in plain Chinese after one poll cycle.
- `wave40b-attachment-entry-reachable` requires the encrypted-attachment entry to be reachable in the unlocked composer at 390px with at least 40px touch size and zero horizontal overflow.
- `wave40b-composer-attachment-slot` encrypts a real `.patch` file through the hidden file input (CDP `DOM.setFileInputFiles`) and requires the composer attachment pill to fit 390px with zero horizontal overflow.
- `wave40b-code-review-panel-390` opens the attachment preview and requires the before/after code review panel at 390px with zero horizontal overflow and zero engineering words (`diff`, `payload`, `token`, `wasm`, `xmtp`, `envelope`, `ciphertext`) in panel chrome.
- `wave40c-repeat-unlock-ratchet` measures three consecutive real-Chromium lock→unlock cycles. It now uses a double ratchet based on `report-wave59c-repeat-unlock-speed.md`: Parlor-controlled local work (password opening plus ready→composer handoff, excluding public XMTP RPCs) must have median ≤800ms in the Vite development stack, while the complete end-to-end click→composer path including the three required public `api.dev.xmtp.network` RPCs must have median ≤6000ms. Wall-clock samples, local samples, segmented timings, and medians are emitted in milliseconds and stored in `10-wave40-summary.json`.
- `wave64c-four-stage-progress` requires the same real repeat unlocks to render the Wave 64C four-stage plain-Chinese progress (**打开本地锁 / 连接私密房间 / 同步历史消息 / 准备就绪，可以发消息**) with a `第 N 步，共 4 步` progressbar, captured live through a MutationObserver, and every cycle must leave `connecting`/`syncing`/`ready` performance stage marks.
- `wave40c-waiting-draft-recovered` types a draft into the waiting-period textarea while the unlock is in flight and requires it to reappear in the composer with zero loss and zero plaintext copies in web storage.

## How to get to it (user POV)

- In a locked room nothing about assistant workflows is loaded; opening 现在 loads it on demand.
- In an unlocked room the composer paperclip encrypts an attachment on this device; opening the pill shows the before/after review panel.
- Locking and re-unlocking a room must feel quick; anything typed into the waiting-period box must survive into the composer.

## Driving it

Preconditions: features 01–03 created the owner account, encrypted room, and paired helper; run after `drive-wave19-24.sh` and before `drive-owner-recovery.sh`.

```bash
.cursor/skills/verify-parlor/scripts/drive-wave40.sh "$PARLOR_RUN"
```

## Gotchas

- Both ratchet budgets are medians of three consecutive cycles, not single samples. The 800ms local budget is intentionally strict because Wave 59C measured only ~90–160ms of Parlor-controlled local work in production (~450–660ms under Vite+StrictMode), so 800ms still catches a local doubling regression; the 6000ms end-to-end budget is a anti-hang ceiling for the safety-required public XMTP RPC chain, not a relaxation of local performance expectations.
- The Wave 64C progress proof piggybacks on the same three real unlock cycles through a MutationObserver. Because the `<ol>` always renders all four step labels, one captured snapshot plus the per-cycle `connecting`/`syncing`/`ready` performance marks prove both the visible staged UI and the real stage transitions; a missing capture is a harness failure, not a pass.
- Heartbeat fixtures are written through the production helper heartbeat API for helper-owned seats only; no database mutation.
- The waiting draft is filled through a MutationObserver so it lands inside the real unlock waiting window rather than after it.
