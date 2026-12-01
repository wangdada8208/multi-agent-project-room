# Wave 19B–29C assistant, checklist, security, and speed invariants

One composite live journey covering the room-level assistant work states, assistant quick-start cards, encrypted acceptance checklist, Level-1 assistant acceptance/replay, direct immediate-lock zero-plaintext boundary, duplicate analytics prevention, `/home` fanout elimination, bounded `/agents` backend fanout, calm `/agents` polling, mobile touch targets, and clean landing boundary shipped through Wave 29C.

## Sub-features

- `home-summary-single-request` requires `/home` to render through exactly one `GET /api/v1/home-summary` resource request, with zero legacy `GET /api/v1/rooms` list calls and zero per-room seats/activity/permissions/redemptions or work-state-summary fanout.
- `landing-footer-clean` requires the public landing page and its links not to expose a `hub.*` host.
- `agents-bounded-backend-requests` requires desktop `/agents` to stay within two Hub API requests after load, make zero `/api/v1/rooms` list calls, and make zero `/redemptions` or `redemptions?status=pending` first-screen requests.
- `agents-desktop-touch-floor` requires visible `/agents` buttons, inputs, selects, disclosures, and button-styled links to measure at least 40px square on desktop.
- `agents-target-select-mobile-touch` requires the 390px target-room `<select>` to measure at least 44px high without horizontal overflow.
- `agents-calm-polling` watches foreground `/api/status` probes for five seconds and fails tight-loop polling; the product contract is a 25-second foreground interval with failure backoff and no background interval.
- `work-badge-live-states` puts the real helper seat into `working`, `blocked`, and `needs_review` through the owner API and requires the member panel to show **正在干活**, **卡住了等你**, and **做完了等你验收**.
- `work-badge-one-click` requires the owner-only **恢复空闲** and **已验收** buttons to return the seat to `idle`, verified by API readback rather than only DOM copy.
- `quickstart-seven-personas` creates seven synthetic pending seat records through the real helper API and requires the member panel section **不知道怎么开口？** to expose Claude Code, Codex, Gemini CLI, Cursor, Devin, OpenCode, and Grok Bot choices, each with its own skill copy. A starter command must prefill the composer as `@<assistant> <prompt>` without sending.
- `composer-slash-todo-encrypted` submits `/待办 <title>` in the real composer, requires the item to appear in the room checklist without any chat-message echo, requires the sole `mapr-room-checklist-v1:<room>:<identity>` localStorage value to contain only the AES-GCM `{v, iv, ct}` envelope, and fails if any Hub request body or checklist URL carries plaintext.
- `checklist-scope-shared-sync` requires the `/待办` item written through one checklist subscriber to appear in both the visible checklist card and the independent inspector **现在** summary.
- `checklist-manual-encrypted` adds a manual item through **记一笔**, requires **进行中 → 等你验收 → 已通过** transitions, requires the same ciphertext-only localStorage shape, and fails if any Hub request body or checklist URL carries plaintext.
- `message-add-to-checklist` sends a real encrypted message and uses the message action **记为待办** as the second entry point, with the same zero-plaintext network proof.
- `immediate-lock-encryption-card` requires an unlocked encrypted room to keep **立即锁定** one tap away inside the tactile encryption explanation card, before anyone opens technical details.
- `immediate-lock-zero-plaintext` performs the real browser chain unlock → encrypted send → direct **立即锁定**. Decrypted messages, encrypted search results/UI, reply quote, composer draft, and checklist plaintext must disappear immediately; the same synthetic plaintext must then be absent from `localStorage`, `sessionStorage`, and every reachable IndexedDB value/key. The checklist must return to **解锁后可见**.
- `locked-room-bottom-bar-copy` requires the locked composer notice to say **解锁这把房间锁后就能发消息**.
- `level1-assistant-acceptance-replay` requires the unlocked Level-1 **现在** overview to show a locally decrypted one-line assistant result summary with enabled **通过 / 打回补充** actions; **打回补充** must prefill a handoff mention without sending. After immediate lock the assistant surface must show only **解锁后查看助手成果摘要** and none of the decrypted summary.
- `locked-room-analytics-deduped` reloads the locked room and allows at most one `/api/v1/analytics/track` resource request.
- `same-passphrase-reunlock-under-5s` and `second-consecutive-reunlock-under-5s` require two consecutive correct-passphrase lock → unlock cycles to leave the lock screen and reach encrypted readiness in under five seconds, with no recovery/cancel dead end.
- `xmtp-wasm-deferred-prewarm` requires the encryption WASM resource to be absent before explicit unlock intent and to load after the user focuses, types, or submits; focus-only prewarm may defer when the browser reports a constrained network.
- `xmtp-timeout-source-invariant` pins the live build's shared 15-second client/create/sync deadline constants, fresh `restartListener` budget, unified connection deadman, close-once lock cleanup, bounded late group sync, and plain-Chinese **重试连接** recovery copy. Exact timeout behavior is owned by the product's fake-timer component tests because a browser cannot reliably make the real XMTP network hang without depending on external network timing.

## How to get to it (user POV)

- `/home` is the signed-in room list. It should feel like one quick overview, not a fanout of hidden per-room requests.
- In an encrypted room, open **成员**. Assistant seats display live work-state badges; owners can close blocked or review-ready states with one click. When assistants are present, the quick-start section offers role-specific first prompts.
- The **验收清单** card sits above the conversation. Use **记一笔** for a manual item or a message's **记为待办** action for chat-derived follow-up.
- **立即锁定** sits directly in the encrypted room top bar whenever the local identity is unlocked. The encryption badge still opens the explanation, but the emergency privacy action must not require that extra click.

## Driving it

Preconditions: features 01–03 have created the owner account, encrypted room, and paired helper seat in the same run. Keep the helper evidence even if the process has already exited. Run:

```bash
.cursor/skills/verify-parlor/scripts/drive-wave19-24.sh "$PARLOR_RUN"
```

The driver uses the real browser session and helper token only inside the disposable run. It never writes either token to evidence. Synthetic persona seats use validly shaped but unregistered XMTP addresses; they remain pending and are display fixtures only. They are created through the production `POST /api/v1/helpers/me/seats` endpoint rather than database mutation. Before the manual checklist proof it submits a real `/待办` composer command, proves no XMTP chat echo or Hub plaintext request exists, inspects the ciphertext-only localStorage envelope, and opens the inspector **现在** overview to prove the shared `(roomId, identityAddress)` checklist scope synchronizes across subscribers.

## Gotchas

- Run this journey after the helper journey and before `drive-owner-recovery.sh`. Owner recovery intentionally destroys a separate room lock and must remain last.
- The quick-start section is hidden until the encrypted connection is ready because starter prompts prefill the real composer rather than sending text.
- `POST` work-state writes do not invalidate another browser's already-running query cache. The driver reloads the room between externally written states; this is deliberate and matches a second-device owner view.
- The checklist is local-only encrypted state. Do not expect a Hub checklist endpoint to exist; treating absence as a bug would invert the privacy boundary.
- Immediate lock is a live plaintext-visibility boundary, not a guarantee that ciphertext database files disappear. The proof checks visible plaintext surfaces, the locked checklist state, and browser-visible Web Storage/IndexedDB copies of the synthetic plaintext. XMTP ciphertext files are outside that plaintext assertion.
- The 390px mobile unlock geometry invariant is exercised here after the lock: `#xmtp-unlock-password` (and the creation confirmation when present) and the primary submit control must measure at least 44px high, while `.unlock-eye` must measure at least 40×40px.
