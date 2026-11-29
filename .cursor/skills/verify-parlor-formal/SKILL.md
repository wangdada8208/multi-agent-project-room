---
name: verify-parlor-formal
description: "Re-run Parlor's executable finite-model proofs and counterexamples for room membership, rate limiting, seat work-state failover, frontend XMTP session behavior, and the E2EE zero-plaintext boundary. Use whenever changing the covered backend, frontend, or worker files, or when a reviewer needs the exact states explored and shortest traces."
---

# Verify Parlor formal invariants

Use this skill before changing or reviewing the covered security/concurrency code. It tells you whether the executable models still describe the code, then reruns every proof and counterexample.

## One command

From the repository root:

```sh
./formal/check.sh
```

Expected result: exit 0 and the line `formal checks completed`. Exit 0 means the suite reproduced the **expected baseline mixture** of proofs and counterexamples. It does not mean all product invariants hold.

Then inspect:

- `formal/evidence-real.json` — real-code results. `status=proved` or `status=counterexample`, exact `states_explored`, `transitions_explored`, and shortest action trace.
- `formal/evidence-mutation.json` — intentional-break results. These prove the harness can fail.
- `formal/README.md` — model bounds and tool choice.

## Does your change touch this verification?

If you edit any file below, run the command before handing off:

### Model 1 — membership, invite approval, owner survival, removal ordering

- `backend/app/api/invites.py`
- `backend/app/api/permissions.py`
- `backend/app/permissions/service.py`
- `backend/app/helper/service.py`
- `frontend/src/components/panels/PermissionsPanel.tsx`

Model file: `formal/model1_room_membership.py`.

### Model 2 — auth rate limiter and ephemeral seat work state

- `backend/app/auth/rate_limit.py`
- `backend/app/helper/work_state.py`
- `backend/app/helper/work_state_routes.py`
- `backend/app/helper/service.py`
- `workers/xmtp-member/src/helper/workStateReporter.ts`

Model file: `formal/model2_rate_limit_work_state.py`.

### Model 3 — frontend XMTP session, lock, switching, and message visibility

- `frontend/src/App.tsx`
- `frontend/src/hooks/room/useXmtpSession.ts`
- `frontend/src/hooks/room/useXmtpMessages.ts`
- `frontend/src/hooks/room/useRoomWorkspace.ts`
- `frontend/src/lib/xmtpLocalIdentity.ts`
- `frontend/src/lib/xmtpUnlockSession.ts`
- `frontend/src/lib/domain/xmtpSession.ts`
- `frontend/src/pages/RoomPage.tsx`
- `frontend/src/components/room/MessageList.tsx`

Model file: `formal/model3_xmtp_frontend.py`.

### Model 4 — zero-plaintext dataflow boundary

- `backend/app/chat/service.py`
- `backend/app/chat/ws_handler.py`
- `backend/app/files/routes.py`
- `backend/app/knowledge/routes.py`
- `backend/app/a2a/http_protocol.py`
- `backend/app/approval/routes.py`
- `backend/app/activity/schemas.py`
- `backend/app/activity/service.py`
- `backend/app/api/rooms.py`
- `backend/app/helper/work_state.py`
- `frontend/src/lib/encryptedRoomChecklist.ts`
- `workers/xmtp-member/src/helper/workStateReporter.ts`
- `workers/xmtp-member/src/activity.ts`

Model file: `formal/model4_zero_plaintext.py`.

## How to read the result

1. If `missing_source_anchors` is non-empty, first treat the run as a **model synchronization problem**. A covered file changed shape, so the old model may no longer describe reality.
2. If all anchors pass but an expected proof becomes a counterexample, treat it as a likely **real regression**. Read the shortest trace and map each action back to the cited source lines in the model header.
3. If an expected baseline counterexample becomes proved, do not assume the bug is fixed. Check whether the product code really changed or whether the model drifted away from it.
4. If mutation mode no longer produces the intended counterexample in each model file, the harness is vacuous or stale. Fix the harness before trusting any proof.
5. Never weaken an invariant or edit a model just to make a real counterexample disappear.

The suite is explicit-state Python, not TLA+. If a future maintainer ports a model to TLA+, read checker output with `/statechart`; do not copy that skill's machine-specific commands here.

## Coverage and sync record

Sync commit confirmed: `2d1bef3820bdecbdb1eb299f9b6c9011ca9205b7`.

At that commit the real-code suite has:

- 12 checks: 5 proved, 7 counterexamples.
- 34/34 source anchors present.
- mutation witnesses for all four model files.

Finite bounds are recorded in `formal/README.md`. The proofs apply only to those explicit bounds and assumptions.

When an intended change touches covered code:

1. Update the model and `formal/source_anchors.py` in the same change.
2. Run `./formal/check.sh` in both modes through that one command.
3. Update the baseline counts and the sync commit above only after confirming the model still matches the new source.
