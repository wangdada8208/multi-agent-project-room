# Parlor formal invariant suite

This directory contains executable finite-state models for high-risk implicit invariant areas in Parlor.  The suite is dependency-free Python: it uses breadth-first explicit-state search so every safety violation reported is a shortest counterexample in the modeled transition system.

## Run

```sh
./formal/check.sh
```

This runs both modes:

1. `python3 formal/run.py --out formal/evidence-real.json` — checks models of the real code.
2. `python3 formal/run.py --mutate --out formal/evidence-mutation.json` — checks intentionally broken variants and proves the harness can fail.

Both modes must exit 0.  Real mode is strict: every invariant in `formal/evidence-real.json` must be `proved`; even one real counterexample exits nonzero. Mutation mode must still produce every intended counterexample witness, proving the harness can fail.

## Tool choice

At the baseline machine, Java existed but TLC/`tla2tools.jar` and the `z3` Python package were not preinstalled.  The modeled questions are small finite interleaving and dataflow questions where exact shortest traces matter.  A pure-Python exhaustive BFS checker is therefore the primary checker.  It has no repository dependency and is directly auditable in `formal/modelcheck.py`.

## Source-of-truth guard

`formal/source_anchors.py` checks 217 source anchors before the models run. If a covered implementation changes shape, the suite reports missing anchors. Compare each missing anchor with the current implementation before interpreting the proof.

## Models and finite bounds

| model | files | finite scope |
|---|---|---|
| room membership / invite approval | `model1_room_membership.py` | one single-use invite, one applicant, two owners, one XMTP group membership bit, explicit in-flight owner demotions |
| rate limiter / seat work state | `model2_rate_limit_work_state.py` | two workers, one fixed rate-limit window, ten request budget, one Redis outage/recovery cycle, one seat |
| frontend XMTP session | `model3_xmtp_frontend.py` | two rooms, one keyed remount boundary, one retained-history bit, lock/retry/room-switch actions, monotonic startup budget and time-divergent cycle analysis |
| zero-plaintext dataflow | `model4_zero_plaintext.py` | one XMTP room, one of each designated write surface, labels for plaintext/ciphertext/safe enum only |
| attention queue isolation | `model5_attention_queue.py` | one room, one requester in each owner/member/viewer/non-member role, one item of each attention category |
| tactile lock / encrypted checklist | `model6_tactile_lock_checklist.py` | one badge lock episode with full/reduced motion and one unmount/remount cycle; one checklist item and write surface |
| work-state lane ordering | `model7_work_state_lane.py` | one seat lane, one old working report as slow in-flight or backoff retry, one newer explicit idle, at most five POSTs |
| workstream heartbeat aggregation / privacy / display | `model8_workstream_heartbeat.py` | one seat lane, two heartbeat fingerprints, at most four sequence values, one exact retry, network reordering, same-phase and TTL boundaries; boolean privacy labels; zero to five active plus zero to two idle display lanes |
| encrypted attachment integrity / cancellation / key boundary / send gate | `model9_encrypted_attachment.py` | two chunks are enough for reordering; attacks are none, reorder, bit-flip, truncate, or stale digest; boolean cancellation/publication labels; envelope key/plaintext boundary labels; one composer send-gate validation failure |
| waiting-draft handoff / draft-session epochs | `model10_draft_epoch.py` | two rooms, one waiting draft, one unlock generation at a time, cancellation/failure/relock/retry/room-switch actions, and one message or draft callback per epoch |
| rate-limit circuit breaker / in-flight reservations | `model11_rate_limit_circuit.py` | six request budget over a five-attempt limit, Redis closed/open/half-open breaker states, serialized fallback reservations, in-flight reservation accounting, dirty writeback, and release paths |
| global approvals isolation / redemption monotonicity | `model12_global_approvals.py` | three rooms covering owner, member, and outsider caller positions, active/archive bits, owner demotion/removal transitions, and pending/approved/rejected/expired/consumed redemption states |
| removed-member read-path revocation / aggregation shape | `model13_removed_member_read_paths.py` | one room and caller across owner/member/viewer positions, permission-row removal, seat removal, live heartbeat and pending redemption facts, four read endpoints, and room counts 1/2/4/8/12/25 for constant-query shape |
| helper discovery cache and HTTP allowlist | `model14_discover_cache.py` | one server, up to two requests awaiting probes, three clock ticks, ordinary and both forced reads, successful and rejected probes, 144 route and header combinations |
| activity UNION and seat projections | `model15_merged_projections.py` | one XMTP and one legacy Hub room, one candidate per activity branch and room, per-room and mixed batched queries, one target seat and an independent agent caller seat, committed seat removal and permission snapshots |
| atomic upload recovery / encrypted inbox retention | `model16_atomic_inbox_retention.py` | one upload with partial/complete byte labels across write, database-commit, rename, crash and reconciliation states; one mixed v1/v2/v3 inbox with one fresh and one expired event plus ciphertext, IV, tag, AAD and cross-room tamper actions |
| realtime WebSocket revocation fanout | `model17_ws_revocation.py` | one target socket in one Hub room, independent permission/session revocation, one pre/post direct frame, one pre/post synchronized frame, and repeated bounded scan rounds |
| room message commit and pagination order | `model18_message_order.py` | three concurrent writers, commit/rollback, one exclusive-cursor paginating reader, page size one, irreversible retention expiry, high-water cursor validation, and at most five reads |
| cancel propagation / execution termination / result publication | `model19_cancel_execution.py` | one task, one delivery, one worker, one protected process, one delayed cancel frame, one result frame, optional partial output, cleanup success/failure, and atomic success publication |
| home-room cursor pagination under concurrent writes | `model20_home_cursor.py` | five initial visible rooms with ties across a page boundary, page size two, two committed creates, one archive, one permission revoke, one rename, one approval decision, and at most five reads |
| approval decision / ActionGrant consumption / invite expiry and capacity | `model21_approval_invite_idempotency.py` | one approval with first clicks, retries, and two owners; one grant with two concurrent consumes and one replay; one capacity-one invite with direct and approval redemption attempts across before/exact/after expiry clock ticks |
| removed-member XMTP revocation / reconnect / listener / cache boundary | `model22_removed_member_reconnect.py` | one removed member, one managing client, one physical group, one revoking generation, one listener, one retained cache, and first/in-flight/post-reconnect send lanes |

These are proofs or counterexamples for the stated finite models, not whole-system correctness proofs.  The models are deliberately small because the races and boundary violations are already visible at those sizes.

## Models 14 and 15 source scope

Both models were checked against `39dc89b`, which includes Wave 48C (`e1e23df`) and Wave 50A (`5c74aba`).

- **Model 14.** `createHelperServer` checks the cache before the pending promise for ordinary requests. A forced read skips the cache and may still join a pending probe. A successful probe starts a three-second lifetime at completion. A rejected promise releases the pending slot and preserves the previous cache entry. The model samples a forward-moving clock at whole seconds, including the exact expiry boundary. The sanitizer rebuilds the report from fixed fields, a validated timestamp, and an optional bounded SemVer. The proof treats those formats as public values. It covers private fields and raw error text. The format check can preserve a value that already looks like a version.
- **Model 14 headers.** Every parsed Host falls into loopback, absent, or outside the allowlist. Every parsed Origin falls into absent, loopback, configured Hub, or outside the allowlist. The model covers these classes after parsing and checks both GET routes, both seat creation classes with valid bodies, and OPTIONS. URL parsing, browser behavior, and downstream ticket verification are outside the model.
- **Model 15 activity.** `merged_activity_feed` and `batched_activity_summaries` are checked at the SQL projection and response boundaries. Each candidate carries the provenance of any sensitive field. Filters, order, and limits can only remove candidate rows for this property. The batched query takes a room map already restricted by its caller. The metadata fields are assumed to have passed their input validation.
- **Model 15 seats.** `list_room_seats` retains an authorized historical row with `group_status="removed"`. `list_seat_peers` filters removed rows in SQL. Human reads use current active-room permissions. Agent peer reads use a live own seat, which is the guard in that branch. Each read observes a committed snapshot after any modeled removal or revocation. Concurrent database isolation between statements is outside the model.

## Model 16 source scope

Model 16 was checked against `6d735a0`, which includes Wave 58A (`backend/app/files/storage.py`, `backend/app/files/routes.py`, `backend/app/core/retention.py`) and Wave 58C (`workers/xmtp-member/src/roomInbox.ts`).

- **Atomic upload recovery.** Byte contents are partial/complete labels. The model exhausts the ordering of hidden temporary writes, durable completion, database commit, atomic rename, crashes, and reconciliation. It proves that no visible file is partial, every visible complete file has a committed row, and converged recovery does not repeat writes. Random byte equality, permissions, exact-size orphan recovery, dry-run inertness, and randomized file graphs are covered by the executable Hypothesis tests.
- **Encrypted inbox retention.** Message bodies and ciphertext are labels. The model exhausts mixed legacy/plaintext and authentic v3 input, migration compaction, seven-day retention, and the five persisted-data tamper classes. It proves no post-migration plaintext persistence, exact fresh/expired retention partitioning, and fail-closed tamper handling. Unicode and high-entropy body round-trips plus byte-level AES-GCM tampering are covered by the executable fast-check tests.

## Models 17 and 18 source scope

Both models were checked against the Wave 62C worktree implementation.

- **Model 17 revocation fanout.** Frame generation is the direct broadcast payload construction point or the synchronized message database commit. A frame generated before revocation may finish an already authorized in-flight network write; that in-flight write is outside the stated post-generation guarantee. Every post-revocation direct fanout must take a fresh fail-closed batch authorization snapshot. Every synchronized frame must also pass `send_checked` immediately before the network write. Mutations prove that stale direct batch results, skipped per-frame rechecks, omitted session revocation, or omitted permission revocation each produce a non-vacuous leak witness.
- **Model 18 message order.** ORM writes allocate `room_seq` by updating the room counter row inside the writer transaction; PostgreSQL holds that row lock until commit or rollback. Commit makes the counter and message visible atomically. REST and WebSocket replay use exclusive `room_seq` cursors, `ORDER BY room_seq`, `limit+1` lookahead for REST, and cursor advancement only after a checked synchronized write. The final page query is the coverage snapshot boundary: later commits belong to a later reader session. Mutations prove that start-of-transaction sequence assignment, inclusive cursors, or high-water cursor jumps produce shortest inversion, duplication, or silent-loss witnesses. Direct SQL insertion outside the ORM hook is outside the application contract, matching the source comment.

## Model 19 source scope

Model 19 was checked against the Wave 65B worktree implementation.

- **Hub cancellation and completion.** `cancel_task` and `complete_task` are competing conditional updates over active task states. Cancellation and delivery cancellation commit before the executor cancel frame is broadcast. A completion frame that loses that race is rejected and rolled back with its room body, so a canceled task cannot later become completed or show a successful result.
- **Execution termination.** The Hub protocol executor is the Python reliable local adapter: it waits for a committed ACK before spawning, suppresses result sending after local cancel observation or lease loss, awaits protected cleanup before `task_cancel_ack`, and raises instead of acknowledging when cleanup cannot be confirmed. The xmtp member does not implement those Hub delivery frames; its anchors contribute the analogous local CLI guarantee that abort uses SIGTERM/SIGKILL escalation and rejects with `AbortError`, while execution failure is reported as `blocked` rather than success. The model does not claim XMTP room messages carry the Hub delivery protocol.
- **Partial output and presentation.** Partial output is a local unfinished-output label. Only a normally exited complete result may enter the success publication transaction; SSE artifact payload assembly is empty unless the task status is completed. Cancellation after partial output therefore has no path to a success presentation. Lease expiry, redelivery attempts, process escape, and external side effects are outside this finite model and remain covered by their focused runtime tests.
- **Trajectories and mutations.** The transition system includes `cancel-before-start`, `cancel-during-run`, `cancel-after-partial-output`, and a delayed `late-completion` result frame. Mutation witnesses reach all four trajectories when completion is allowed to overwrite cancellation, and separately prove the harness catches acknowledgement before cleanup and partial output sent as success.

## Model 20 source scope

Model 20 was checked against the Wave 65C worktree implementation.

- **Composite cursor order.** `room_page_after` carries `(created_at, room_id)` and admits exactly the strict composite successor `created_at < cursor_created OR (created_at = cursor_created AND room_id > cursor_room_id)`. `home-summary` ranks and orders candidates by `created_at DESC, room.id ASC`, reads one lookahead row, and derives the next cursor only from the last returned row when lookahead proves another row. The `uq_room_user` constraint prevents duplicate permission rows for one user and room. Together those facts make the visible room order total and the cursor monotone even when timestamps tie.
- **Concurrent-write boundary.** Each page query observes one committed snapshot. Creates, archive/deactivation, permission revocation, renames, and approval decisions are modeled as atomic committed writes that may interleave before or between reads. Visibility means an active room plus a current owner/member/viewer permission row. A room created after the first read is not owed to that pagination session; a room created before it is treated as pre-pagination state. Rooms hidden mid-session are not owed, matching the stated “still visible throughout” coverage condition.
- **Finite completeness and mutations.** Five initial rooms are enough to place a timestamp tie across a two-row page boundary; two creates cover a newer row before the cursor and a tied row after it. The exhaustive proof covers duplicate-free emission, strict composite ordering, and zero loss of stable pre-existing visible rooms in completed sessions. Mutation witnesses prove the harness catches an inclusive cursor duplicate, a timestamp-only cursor that skips tied rooms, and removal of the id tie-breaker under database-chosen tie order. Database snapshot isolation internals, cursor token forgery beyond the decoder's validation, and clients that abandon a session are outside this finite model.

## Model 21 source scope

Model 21 was checked against the Wave 69C worktree implementation.

- **Approval terminal exclusion.** `decide_approval` claims one approval row with a conditional update requiring `status="pending"`. A retry that observes the same terminal is idempotent. A request that observes the opposite terminal is rejected as a conflict. The finite model covers double clicks, retries, two concurrent owners, and arbitrary commit order of bounded in-flight requests. It proves that one approval cannot enter both terminal states and cannot have two winning terminal writes.
- **ActionGrant single use.** `verify_and_consume_grant` is modeled as the execution gate. A grant is consumable only when it is unconsumed and not after `expires_at`, and consumption itself is a conditional update requiring `consumed_at IS NULL`. The model covers concurrent consumption, post-consumption replay, requests delayed across the expiry clock, and network reordering. It proves at most one external execution, durable consumption, and no after-expiry execution. Backend equality `now == expires_at` remains valid because the source rejects only `now > expires_at`; invite semantics are deliberately stricter.
- **Invite exact expiry and capacity.** Invite capacity is consumed only by a conditional update requiring remaining capacity and `expires_at > now`. Pending approval redemptions do not consume capacity until owner approval, and the redemption claim also requires a pending, unexpired row. The accept route boundary rejects `now == expires_at` before entering redemption. The finite model covers direct redemption racing owner approval, two direct redemption attempts, two owner approval attempts, and the exact expiry tick. It proves no exact-or-later expiry redemption and no capacity overflow.
- **Mutations.** Mutation witnesses prove the harness catches unconditional approval overwrite, omitted grant consumption marking, ignored grant expiry, changing the invite exact-expiry guard from `<=` to `<`, and removing the invite capacity predicate. Database row-lock internals, process crashes between separate commits, and external side effects after a successful consumption gate are outside this finite model.


## Model 22 source scope

Model 22 was checked against the Wave 71B worktree implementation.

- **Cross-process ordering.** Hub permission deletion and the durable revoking intent commit atomically. XMTP removal remains explicitly pending until a managing client performs sync, remove, verified absence re-read, and pinned confirmation. The finite model covers one removed member, one physical XMTP group, one revoking generation, one listener, one retained local cache, and bounded offline/online reconnects.
- **Send boundary.** First sends, sends already in flight, and post-reconnect sends each pass the same final revocation/membership gate before the XMTP wire send. A ciphertext already accepted by XMTP before the epoch boundary is outside the application's ability to recall; the guarantee is that no post-revocation local plaintext handoff occurs. XMTP/MLS epoch secrecy is treated as the cryptographic boundary.
- **Listener and cache boundary.** Browser catch-up and older-cache reads synchronize the group and require active membership before reading cached messages. Inactive-group detection clears visible plaintext state, invalidates generation-scoped callbacks, closes the room client, and stream cleanup returns the listener. Worker ingress independently drops inactive group conversations before content handling.
- **Mutations.** Mutation witnesses prove the harness catches removal of the final send gate, omission of the in-flight recheck, a listener that ignores revocation, offline-cache reuse without an active-membership check, and confirmation before XMTP removal. XMTP network partitions after a ciphertext has been accepted, implementation details inside the XMTP SDK, and multi-room key rotation are outside this finite model.

## Current suite result

- 97 checks total.
- 97 invariants proved in the finite real-code-shaped models (100% PROVED, zero real counterexamples).
- 249/249 source anchors present.
- Mutation mode produces 105 intended counterexample witnesses. Fourteen cover discovery, header admission, activity projection, and seat access; Wave 56A adds pinned revocation-confirmation and revoking-generation send-gate witnesses; Wave 61B adds atomic-upload recovery and encrypted-inbox retention witnesses; Wave 62C adds realtime revocation-fanout and message-order witnesses; Wave 65B adds cancel-overwrite, all four cancel-trajectory, premature-cancel-ack, and partial-as-success witnesses; Wave 65C adds inclusive-cursor duplication, timestamp-only tied-room loss, and missing tie-breaker loss witnesses; Wave 69C adds approval-overwrite, grant-replay, grant-expiry, invite exact-expiry, and invite-capacity witnesses; Wave 71B adds removed-member send-gate, in-flight-recheck, zombie-listener, offline-cache-resurrection, and premature-XMTP-confirmation witnesses.

See `evidence-real.json` for exact states/transitions and shortest traces, and `evidence-mutation.json` for non-vacuity witnesses.

## Interpreting failures

- `status=proved`: no violating state exists in the finite model under its assumptions.
- `status=counterexample`: the real-code-shaped model reaches a violation.  The trace is shortest in that model.
- missing source anchor or unexpected proof/counterexample: first suspect an intended product change or stale model.  Update the model and anchors together.
- never edit a model merely to make an uncomfortable counterexample disappear.
