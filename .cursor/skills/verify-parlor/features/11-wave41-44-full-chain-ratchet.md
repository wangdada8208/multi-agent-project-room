# Wave 41B–44B full-chain browser ratchets

One ordered live journey locking the Wave 41B/42B/43A/44B end-to-end invariants into the zero-retry regression suite.

## Sub-features

- `wave41b-encrypted-attachment-message-card` encrypts a real `.patch` in the composer, sends it over the room's real XMTP transport, and requires the message flow to render the attachment card with its type and file name.
- `wave41b-local-decrypt-code-comparison` opens that card and requires local decryption to render the before/after code comparison content.
- `wave41b-code-review-one-click-checklist` uses the code-comparison action to write the exact acceptance item into the encrypted room checklist and focus it.
- `wave41b-hub-zero-plaintext` records same-origin `/api/v1/**` request URLs and bodies during the attachment journey and requires zero occurrences of the file name, patch plaintext, and unique marker. Browser web storage is also scanned for plaintext copies.
- `wave43a-oversized-attachment-send-gate` selects a file over the inline-attachment source limit, requires the local rejection, then sends a normal encrypted message afterward to prove the send gate did not jam.
- `wave43a-unlock-switch-room-zero-draft-loss` types a draft while unlock is in flight, switches to a second encrypted room, returns, and requires the draft to survive into the composer with zero loss.
- `wave42b-cmdk-dwpb-zero-network` opens the global command palette, enters pinyin-intent text `dwpb`, requires `待我拍板` as the selected result, and requires exactly zero additional API requests.
- `wave42b-approvals-keyboard-triage` drives `/approvals` with `J/K` selection movement, reversible `A`, `R` reject confirmation, and `Esc` cancellation.
- `wave42b-approvals-390-keyboard-hints-hidden` requires the 390px approvals page to hide desktop keyboard hints while retaining rows and zero horizontal overflow.
- `wave44b-home-slash-status-search` presses `/` on `/home`, proves focus moves to the room search, and filters rooms by visible approval state.
- `wave44b-home-assistant-search` filters `/home` by the live paired assistant's display name.
- `wave44b-home-snooze-five-second-undo` moves a non-approval attention item to 稍后 with `S`, shows the five-second undo bar, and restores it with `U` before flush.
- `wave44b-home-snooze-shelf-restore` waits past the five-second undo window and restores the same item from the 已暂缓 shelf.
- `wave43b-agents-390-zero-invisible-data-ahead` requires 390px light `/agents` to expose zero visible unopened `[data-ahead]` warm-up overlays and zero horizontal overflow.

## How to get to it (user POV)

- In an encrypted room, attach a patch, send it, open the message card, review the code comparison locally, and write the acceptance row into the room checklist.
- Too-large attachments are rejected on the device and must not break the next send.
- While a room unlock is connecting, the first-message draft belongs to the room being unlocked; switching rooms must not erase it.
- `Cmd/Ctrl+K` can find approval work by pinyin intent without new network fanout; `/approvals` and `/home` remain fully keyboard operable.
- On a phone-width light agents page, hidden glass warm-up layers must never paint or push the page sideways.

## Driving it

Preconditions: features 01–03 created the owner account, encrypted room, and paired helper; feature 10 leaves the encrypted room available. Run after `drive-wave40.sh` and before `drive-owner-recovery.sh`.

```bash
.cursor/skills/verify-parlor/scripts/drive-wave41-44.sh "$PARLOR_RUN"
```

The driver creates human approval applicants and a second encrypted room through production HTTP APIs. It does not mutate the database directly.

## Gotchas

- The approval fixture intentionally remains pending so `/home`, the command palette, and `/approvals` all observe the same live work.
- The waiting draft is typed through a MutationObserver during the real unlock handoff rather than after the composer appears.
- Hub plaintext evidence is a negative-space proof: the driver records request URLs and string bodies, then emits only counts, paths, and hit counts in retained evidence.
- The second snooze leg deliberately waits slightly longer than five seconds to prove shelf recovery after the undo window closes.
