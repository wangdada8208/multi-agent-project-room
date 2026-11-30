# Cross-room status, boundary copy, and seat work-state

One composite browser/API journey covering the Wave 16C/17B/17C boundaries that need an already-provisioned room and helper seat: the home status strip, plain-Chinese validation errors, strict seat work-state semantics, and localized system messages.

## Sub-features

- `home-status-strip` shows exactly three metrics on `/home` once rooms exist: **等你处理**, **活跃房间**, **协作助手**, with digit values and links to `/approvals` and `/agents`.
- `invite-error-copy` returns HTTP 404 with exactly `邀请链接不存在或已失效` for an unknown invite token, with no bare English fallback.
- `visible-name-boundary` rejects pure whitespace/invisible-character room names (`房间名称不能为空白或不可见字符`) and assistant display names (`助手显示名不能为空白或不可见字符`) with HTTP 422.
- `work-state-roundtrip` writes `working`, `blocked`, `needs_review`, and `idle` through `POST /api/v1/rooms/{room}/seats/{seat}/work-state` and reads them back through the room list and cross-room summary counts.
- `work-state-strict-reject` returns fixed HTTP 422 for unknown state strings, extra plaintext fields, and missing state — never echoing submitted free text or the rejected extra field name.
- `work-state-cross-room` rejects a seat id used under a different room's path with HTTP 403/404.
- `system-message-localized` renders a legacy hub-transport room's participant-joined system event as `有新成员加入了房间`, never the bare English sentence.

## How to get to it (user POV)

- The status strip is the first thing under the `/home` heading for any account with rooms; a zero-room newcomer must not see it (asserted in feature 02).
- Invite errors appear when opening `/invite/<token>` or `/rooms/<room>?invite=<token>` with an expired or fabricated link.
- Work-state is both an API contract and a visible member-panel control. This feature owns the strict API semantics; feature 09 owns the live badges and owner one-click **已验收/恢复空闲** controls.
- The system join message appears at the top of a legacy (hub-transport) room when a member connects.

## Driving it

Preconditions: features 01–03 have created the owner account, room, and helper seat in this run. Run:

```bash
.cursor/skills/verify-parlor/scripts/drive-wave18.sh "$PARLOR_RUN"
```

The driver reads `02-room.json`, `03-seat.json`, and `03-helper-runtime.json` from evidence, opens `/home` in the authenticated browser, measures the strip, then exercises the Hub API through the Vite proxy with the browser session token. The legacy-room fixture is created through the normal room API and its `transport` is flipped to `hub` with one direct SQL update, because new hub rooms cannot be created through the product API anymore — this reproduces exactly the state of pre-XMTP legacy rooms.

## Gotchas

- The strict 422 contract comes from the product's fixed validation handler: responses must be the fixed `Invalid work state` shape even when FastAPI would normally echo input values. Any echo of the submitted sentinel text or extra field name is a failure.
- `idle` deletes the stored state rather than persisting it; reads must show `idle` with a null `updated_at` and zero summary counts.
- Registration rate limiting is 5 attempts per 5 minutes per IP. This driver deliberately avoids extra account registration so feature 05's multi-account journeys keep their budget.
- Do not retain the bearer token, helper token, or the sentinel free text in evidence.
