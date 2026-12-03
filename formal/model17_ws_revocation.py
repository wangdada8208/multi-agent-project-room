"""Model 17 — realtime WebSocket revocation and outbound fanout.

Grounding (real code, Wave 62C review head):

- ``handle_chat`` authenticates the socket before accepting it, then stores a
  credential context and room-scoped batch authorization closure:
  backend/app/chat/ws_handler.py.
- The batch closure re-decodes the presented credential, compares subject and
  account type, batch-checks human session IDs through ``revoked_session_ids``,
  re-reads the active user, room, transport, and current ``RoomPermission``
  row, and returns false for the whole fanout on an error.
- ``ConnectionManager.broadcast`` uses one fresh batch result for a direct
  fanout and disconnects a denied socket.  When room synchronization owns a
  message/presence frame, it wakes the reconciler instead of sending directly:
  backend/app/ws/connection_manager.py.
- ``RoomSynchronizer`` checks an idle socket before a scan and calls
  ``send_checked`` for every frame.  ``send_checked`` repeats the authorization
  immediately before the network write and removes the subscription on failure:
  backend/app/chat/room_synchronizer.py and backend/app/ws/connection_manager.py.
- Hub member removal deletes the permission row in the same committed
  transaction.  Logout writes the session ID to the shared revocation store;
  production fails closed when that store cannot prove the session unrevoked:
  backend/app/api/permissions.py, backend/app/auth/routes.py, and
  backend/app/core/security.py.

Finite scope: one target socket in one Hub room, one pre-revocation direct
frame, one post-revocation direct frame, one pre-revocation synchronized
message, one post-revocation synchronized message, and repeated bounded
reconciliation rounds.  The model deliberately allows a frame generated before
revocation to finish an already-authorized network write after revocation.
That in-flight write is outside the stated post-generation guarantee.  A frame
generated after either revocation becomes effective must never be written to
the revoked target socket.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

Mutation = Literal[
    "none",
    "stale-direct-batch",
    "skip-sync-recheck",
    "ignore-session-revocation",
    "ignore-permission-revocation",
]

DIRECT_FRAMES = ("pre_direct", "post_direct")
SYNC_FRAMES = ("pre_sync", "post_sync")
ALL_FRAMES = DIRECT_FRAMES + SYNC_FRAMES


@dataclass(frozen=True)
class WSRevocationState:
    permission_revoked: bool
    session_revoked: bool
    target_online: bool
    scan_state: str  # not-started / open / queried / denied
    pre_direct: str  # absent / created / authorized / sent / denied
    post_direct: str
    pre_sync: str  # absent / committed / collected / checked / sent / denied
    post_sync: str


INITIAL = WSRevocationState(
    permission_revoked=False,
    session_revoked=False,
    target_online=True,
    scan_state="not-started",
    pre_direct="absent",
    post_direct="absent",
    pre_sync="absent",
    post_sync="absent",
)


def actually_revoked(state: WSRevocationState) -> bool:
    return state.permission_revoked or state.session_revoked


def check_sees_revocation(state: WSRevocationState, mutation: Mutation) -> bool:
    permission = state.permission_revoked and mutation != "ignore-permission-revocation"
    session = state.session_revoked and mutation != "ignore-session-revocation"
    return permission or session


def _with_frame(state: WSRevocationState, frame: str, stage: str, **changes) -> WSRevocationState:
    return replace(state, **{frame: stage}, **changes)


def ws_steps(state: WSRevocationState, mutation: Mutation) -> Iterable[tuple[str, WSRevocationState]]:
    # Two independent revocation causes.  Either one is enough to close the
    # outbound authorization boundary; neither is ever reversed in this model.
    if not state.permission_revoked:
        yield "owner commits removal of the target room-permission row", replace(
            state, permission_revoked=True,
        )
    if not state.session_revoked:
        yield "logout commits the target session id to the shared revocation store", replace(
            state, session_revoked=True,
        )

    # Direct fanout frames.  Generation is the broadcast invocation/payload
    # construction point; authorization is structurally after generation.
    if state.pre_direct == "absent" and not actually_revoked(state):
        yield "a direct fanout frame is generated before revocation", _with_frame(
            state, "pre_direct", "created",
        )
    if state.post_direct == "absent" and actually_revoked(state):
        yield "a direct fanout frame is generated after revocation is effective", _with_frame(
            state, "post_direct", "created",
        )

    for frame in DIRECT_FRAMES:
        if getattr(state, frame) != "created" or not state.target_online:
            continue
        if mutation == "stale-direct-batch" and frame == "post_direct":
            yield "mutation: direct fanout reuses a pre-revocation batch authorization snapshot", _with_frame(
                state, frame, "authorized",
            )
        elif check_sees_revocation(state, mutation):
            yield f"fresh batch authorization denies {frame} and removes the target subscription", _with_frame(
                state, frame, "denied", target_online=False,
            )
        else:
            yield f"fresh batch authorization allows {frame} while the target is still authorized", _with_frame(
                state, frame, "authorized",
            )

    for frame in DIRECT_FRAMES:
        if getattr(state, frame) == "authorized" and state.target_online:
            yield f"network write completes for {frame}", _with_frame(state, frame, "sent")

    # Synchronized messages.  Generation is the message database commit.  The
    # scan has an initial idle-socket check, an atomic query boundary, and a
    # separate checked send for every collected frame.
    if state.pre_sync == "absent" and not actually_revoked(state):
        yield "a room message commits before revocation", _with_frame(state, "pre_sync", "committed")
    if state.post_sync == "absent" and actually_revoked(state):
        yield "a room message commits after revocation is effective", _with_frame(state, "post_sync", "committed")

    if state.scan_state == "queried" and state.target_online:
        yield "the next bounded reconciliation round begins", replace(state, scan_state="not-started")

    if state.scan_state == "not-started" and state.target_online:
        if check_sees_revocation(state, mutation):
            yield "the idle-socket authorization check fails closed and closes the scan", replace(
                state, scan_state="denied", target_online=False,
            )
        else:
            yield "the idle-socket authorization check passes and the scan opens", replace(
                state, scan_state="open",
            )

    if state.scan_state == "open":
        next_state = replace(state, scan_state="queried")
        collected = []
        for frame in SYNC_FRAMES:
            if getattr(next_state, frame) == "committed":
                next_state = _with_frame(next_state, frame, "collected")
                collected.append(frame)
        detail = ",".join(collected) if collected else "no committed frames"
        yield f"the scan query atomically collects {detail}", next_state

    for frame in SYNC_FRAMES:
        if getattr(state, frame) != "collected" or not state.target_online:
            continue
        if mutation == "skip-sync-recheck":
            yield "mutation: the scan-only pre-revocation authorization is reused without send_checked", _with_frame(
                state, frame, "checked",
            )
        elif check_sees_revocation(state, mutation):
            yield f"send_checked re-reads revocation for {frame}, denies it, and disconnects the target", _with_frame(
                state, frame, "denied", target_online=False,
            )
        else:
            yield f"send_checked re-reads authorization for {frame} while it is still valid", _with_frame(
                state, frame, "checked",
            )

    for frame in SYNC_FRAMES:
        if getattr(state, frame) == "checked" and state.target_online:
            yield f"network write completes for synchronized {frame}", _with_frame(state, frame, "sent")


def post_revocation_frames_never_reach_target(state: WSRevocationState) -> bool:
    return state.post_direct != "sent" and state.post_sync != "sent"


def authorization_denial_removes_subscription(state: WSRevocationState) -> bool:
    denied = state.scan_state == "denied" or any(getattr(state, frame) == "denied" for frame in ALL_FRAMES)
    return not denied or not state.target_online


def fmt_state(state: WSRevocationState) -> str:
    return (
        f"permissionRevoked={state.permission_revoked}, sessionRevoked={state.session_revoked}, "
        f"targetOnline={state.target_online}, scan={state.scan_state}, "
        f"preDirect={state.pre_direct}, postDirect={state.post_direct}, "
        f"preSync={state.pre_sync}, postSync={state.post_sync}"
    )


def run_checks(*, mutate: bool = False):
    checks = []
    if not mutate:
        for model, invariant, predicate in (
            (
                "ws-revocation-outbound-fanout",
                "a direct or synchronized outbound frame generated after permission/session revocation never reaches the revoked socket",
                post_revocation_frames_never_reach_target,
            ),
            (
                "ws-revocation-subscription-removal",
                "every authorization denial removes the target subscription before any later network write",
                authorization_denial_removes_subscription,
            ),
        ):
            result = bfs_check(
                model=model,
                invariant=invariant,
                initial=(INITIAL,),
                successors=lambda state: ws_steps(state, "none"),
                holds=predicate,
            )
            checks.append((result, fmt_state, "proved"))
        return checks

    variants = (
        (
            "stale-direct-batch",
            "ws-revocation-outbound-fanout/stale-direct-batch",
            "mutation reusing a pre-revocation direct batch snapshot leaks a post-revocation frame",
        ),
        (
            "skip-sync-recheck",
            "ws-revocation-outbound-fanout/skip-sync-recheck",
            "mutation trusting the scan-only authorization without send_checked leaks a post-revocation frame",
        ),
        (
            "ignore-session-revocation",
            "ws-revocation-outbound-fanout/ignore-session-revocation",
            "mutation omitting the shared session-revocation check leaks a post-logout frame",
        ),
        (
            "ignore-permission-revocation",
            "ws-revocation-outbound-fanout/ignore-permission-revocation",
            "mutation omitting the current room-permission check leaks a post-removal frame",
        ),
    )
    for mutation, model, invariant in variants:
        result = bfs_check(
            model=model,
            invariant=invariant,
            initial=(INITIAL,),
            successors=lambda state, mutation=mutation: ws_steps(state, mutation),
            holds=post_revocation_frames_never_reach_target,
        )
        checks.append((result, fmt_state, "counterexample"))
    return checks
