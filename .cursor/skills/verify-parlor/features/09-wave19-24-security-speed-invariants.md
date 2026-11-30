# Wave 19B–24 assistant, checklist, security, and speed invariants

One composite live journey covering the room-level assistant work states, assistant quick-start cards, encrypted acceptance checklist, immediate-lock clearing, `/home` fanout elimination, calm `/agents` polling, and clean landing boundary shipped after the Wave 18 verification sync.

## Sub-features

- `home-summary-single-request` requires `/home` to render through exactly one `GET /api/v1/home-summary` resource request, with zero legacy `GET /api/v1/rooms` list calls and zero per-room seats/activity/permissions/redemptions or work-state-summary fanout.
- `landing-footer-clean` requires the public landing page and its links not to expose a `hub.*` host.
- `agents-calm-polling` watches foreground `/api/status` probes for five seconds and fails tight-loop polling; the product contract is a 25-second foreground interval with failure backoff and no background interval.
- `work-badge-live-states` puts the real helper seat into `working`, `blocked`, and `needs_review` through the owner API and requires the member panel to show **正在干活**, **卡住了等你**, and **做完了等你验收**.
- `work-badge-one-click` requires the owner-only **恢复空闲** and **已验收** buttons to return the seat to `idle`, verified by API readback rather than only DOM copy.
- `quickstart-seven-personas` creates seven synthetic pending seat records through the real helper API and requires the member panel section **不知道怎么开口？** to expose Claude Code, Codex, Gemini CLI, Cursor, Devin, OpenCode, and Grok Bot choices, each with its own skill copy. A starter command must prefill the composer as `@<assistant> <prompt>` without sending.
- `checklist-manual-encrypted` adds a manual item through **记一笔**, requires **进行中 → 等你验收 → 已通过** transitions, requires the sole `mapr-room-checklist-v1:<room>:<identity>` localStorage value to contain only `{v, iv, ct}`, and fails if any Hub request body or checklist URL carries plaintext.
- `message-add-to-checklist` sends a real encrypted message and uses the message action **记为待办** as the second entry point, with the same zero-plaintext network proof.
- `immediate-lock-clears-dom` populates decrypted messages, encrypted search results, a reply quote, a composer draft, and checklist plaintext, then chooses **立即锁定** in the encryption badge. All five plaintext surfaces must disappear immediately and the checklist must return to **解锁后可见**.
- `xmtp-wasm-deferred-prewarm` requires the encryption WASM resource to be absent before the password field is focused and to load after that explicit unlock intent.
- `xmtp-timeout-source-invariant` pins the live build's 15-second client/sync deadline constants and plain-Chinese **重试连接** recovery copy. Exact timer behavior is owned by the product's fake-timer component tests because a browser cannot reliably make the real XMTP network hang without depending on external network timing.

## How to get to it (user POV)

- `/home` is the signed-in room list. It should feel like one quick overview, not a fanout of hidden per-room requests.
- In an encrypted room, open **成员**. Assistant seats display live work-state badges; owners can close blocked or review-ready states with one click. When assistants are present, the quick-start section offers role-specific first prompts.
- The **验收清单** card sits above the conversation. Use **记一笔** for a manual item or a message's **记为待办** action for chat-derived follow-up.
- The encryption badge opens the encryption explanation. **立即锁定** is the emergency privacy action.

## Driving it

Preconditions: features 01–03 have created the owner account, encrypted room, and paired helper seat in the same run. Keep the helper evidence even if the process has already exited. Run:

```bash
.cursor/skills/verify-parlor/scripts/drive-wave19-24.sh "$PARLOR_RUN"
```

The driver uses the real browser session and helper token only inside the disposable run. It never writes either token to evidence. Synthetic persona seats use validly shaped but unregistered XMTP addresses; they remain pending and are display fixtures only. They are created through the production `POST /api/v1/helpers/me/seats` endpoint rather than database mutation.

## Gotchas

- Run this journey after the helper journey and before `drive-owner-recovery.sh`. Owner recovery intentionally destroys a separate room lock and must remain last.
- The quick-start section is hidden until the encrypted connection is ready because starter prompts prefill the real composer rather than sending text.
- `POST` work-state writes do not invalidate another browser's already-running query cache. The driver reloads the room between externally written states; this is deliberate and matches a second-device owner view.
- The checklist is local-only encrypted state. Do not expect a Hub checklist endpoint to exist; treating absence as a bug would invert the privacy boundary.
- Immediate lock is a DOM-and-memory boundary, not a guarantee that ciphertext storage files disappear. The proof intentionally checks visible plaintext surfaces and the locked checklist state.
