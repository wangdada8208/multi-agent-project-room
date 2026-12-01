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
- `wave40c-repeat-unlock-ratchet` measures three consecutive real-Chromium lock→unlock cycles from submit click to composer visible; the median must stay within the 2500ms budget. Samples and median are emitted in milliseconds and stored in `10-wave40-summary.json`.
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

- The ratchet budget is a median of three consecutive cycles, not a single sample; XMTP dev-network variance is reported with all samples in milliseconds.
- Heartbeat fixtures are written through the production helper heartbeat API for helper-owned seats only; no database mutation.
- The waiting draft is filled through a MutationObserver so it lands inside the real unlock waiting window rather than after it.
