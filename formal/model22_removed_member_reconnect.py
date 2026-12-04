"""Model 22 — removed-member XMTP reconnect, listener termination, and cache revival.

Grounding (real code, Wave 71B review head):

- Hub member/seat removal terminates Hub authorization and persists a pinned
  ``RevocationIntent`` in the same commit: ``backend/app/api/permissions.py``
  and ``backend/app/helper/service.py``.  Confirmation is pinned to target,
  physical group, and generation in ``backend/app/api/permissions.py``.
- The managing browser executes the XMTP side in explicit sync → remove →
  verify → confirm phases: ``frontend/src/lib/seatGroupSync.ts``.
- The browser send path evaluates the revocation gate immediately before each
  wire send and ``sendXmtpMessage`` re-checks it before resolving the group:
  ``frontend/src/hooks/room/useRoomWorkspace.ts`` and
  ``frontend/src/lib/xmtpSend.ts``.
- The browser listener subscribes before catch-up, always syncs the group
  before reading cached messages, refuses inactive-group cache reads, and its
  cleanup returns the stream: ``frontend/src/hooks/room/useXmtpMessages.ts``.
- The member worker checks the seat operation signal immediately before a wire
  send, and inbound group authorization is fail-closed on current membership,
  revocation state, and cache epoch: ``workers/xmtp-member/src/runtime/startMember.ts``,
  ``workers/xmtp-member/src/runtime/roomEvents.ts``, and
  ``workers/xmtp-member/src/senderPolicy.ts``.

Finite scope: one removed member, one managing client, one physical XMTP group,
one revoking generation, one listener, one retained local cache, and three
send lanes (first send, already-in-flight send, and post-reconnect send).
XMTP/MLS is modeled as the cryptographic epoch boundary: once the removal is
part of the group epoch, a physically removed installation cannot decrypt or
publish a new-generation plaintext.  The application obligations modeled here
are the gates and cleanup actions that prevent old-generation/cache plaintext
from crossing that boundary.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

Mutation = Literal[
    "none",
    "skip-send-gate",
    "skip-inflight-recheck",
    "listener-ignores-revocation",
    "reuse-offline-cache",
    "confirm-without-xmtp-removal",
]

SEND_LANES = ("first", "inflight", "reconnect")


@dataclass(frozen=True)
class RemovedMemberState:
    hub_permission: bool
    intent: str  # none | revoking | revoked
    xmtp_member: bool
    epoch: str  # old | new
    listener: str  # active | stopping | stopped
    listener_ignored: bool
    listener_emitted_after_revoke: bool
    cache_visible: bool
    offline: bool
    reconnect_revoked: bool
    send_first: str  # idle | started | sent | blocked
    send_inflight: str
    send_reconnect: str
    sent_after_revoke: bool
    new_message_published: bool
    new_plaintext_visible: bool


INITIAL = RemovedMemberState(
    hub_permission=True,
    intent="none",
    xmtp_member=True,
    epoch="old",
    listener="active",
    listener_ignored=False,
    listener_emitted_after_revoke=False,
    cache_visible=True,
    offline=False,
    reconnect_revoked=False,
    send_first="idle",
    send_inflight="idle",
    send_reconnect="idle",
    sent_after_revoke=False,
    new_message_published=False,
    new_plaintext_visible=False,
)


def revocation_context(state: RemovedMemberState) -> bool:
    return (not state.hub_permission) or state.intent != "none" or not state.xmtp_member


def send_stage(state: RemovedMemberState, lane: str) -> str:
    return getattr(state, f"send_{lane}")


def set_send_stage(state: RemovedMemberState, lane: str, stage: str, **extra) -> RemovedMemberState:
    return replace(state, **{f"send_{lane}": stage}, **extra)


def send_gate_open(state: RemovedMemberState, lane: str, mutation: Mutation) -> bool:
    if not revocation_context(state):
        return True
    if mutation == "skip-send-gate":
        return True
    if mutation == "skip-inflight-recheck" and lane == "inflight":
        return True
    return False


def removed_member_steps(state: RemovedMemberState, mutation: Mutation) -> Iterable[tuple[str, RemovedMemberState]]:
    # Hub removal is one commit: permission ends and the durable revoking
    # generation appears together.  XMTP removal is explicitly later debt.
    if state.hub_permission and state.intent == "none":
        yield "Hub deletes the member permission and writes the pinned revoking intent atomically", replace(
            state, hub_permission=False, intent="revoking",
        )

    # The managing client first changes XMTP membership, then re-reads it.
    # Confirmation is legal only after the target is absent in the real model.
    if state.intent == "revoking" and state.xmtp_member:
        yield "managing client removes the target and the XMTP epoch advances", replace(
            state, xmtp_member=False, epoch="new",
        )
    if mutation == "confirm-without-xmtp-removal" and state.intent == "revoking":
        yield "mutation: Hub confirmation is written while the target is still in XMTP", replace(
            state, intent="revoked",
        )
    elif state.intent == "revoking" and not state.xmtp_member:
        yield "managing client confirms the exact target/group/generation after verified absence", replace(
            state, intent="revoked",
        )

    # Revocation reaches the listener through stream termination/error or the
    # inactive-group check.  Real cleanup first suppresses cache visibility and
    # then returns the stream; the mutation ignores that signal.
    if not state.xmtp_member and state.listener == "active":
        if mutation == "listener-ignores-revocation" and not state.listener_ignored:
            yield "mutation: listener ignores the revocation signal and stays active", replace(
                state, listener_ignored=True,
            )
        elif mutation != "listener-ignores-revocation":
            yield "listener observes revocation, hides cached plaintext, and begins cleanup", replace(
                state, listener="stopping", cache_visible=False,
            )
    if state.listener == "stopping":
        yield "listener cleanup returns the XMTP stream and converges stopped", replace(
            state, listener="stopped",
        )
    if state.listener_ignored and not state.listener_emitted_after_revoke and not state.xmtp_member:
        yield "mutation: zombie listener emits retained plaintext after revocation", replace(
            state, listener_emitted_after_revoke=True,
        )

    # Offline/online transitions are independent.  A revoked offline client
    # must synchronize the group before any cache read.  The real path treats
    # inactive/sync failure as no readable cache; the mutation reuses it.
    if not state.offline:
        yield "removed member device goes offline with local ciphertext retained", replace(
            state, offline=True,
        )
    else:
        if not revocation_context(state):
            yield "device reconnects before any revocation and keeps its authorized cache", replace(
                state, offline=False,
            )
        elif mutation == "reuse-offline-cache":
            yield "mutation: offline reconnect resurrects the old cache without an active membership check", replace(
                state, offline=False, reconnect_revoked=True, cache_visible=True,
            )
        else:
            yield "offline reconnect syncs first, finds the group inactive, and keeps cache unreadable", replace(
                state, offline=False, reconnect_revoked=True, cache_visible=False, listener="stopped",
            )

    # Three send lanes share the same final gate but start in different timing
    # positions.  Gate evaluation is atomic with the wire-send decision in the
    # model, matching the immediate pre-send checks in the browser and worker.
    for lane in SEND_LANES:
        stage = send_stage(state, lane)
        if stage != "idle":
            continue
        if lane == "first":
            yield "first send attempt starts", set_send_stage(state, lane, "started")
        elif lane == "inflight" and state.hub_permission:
            yield "send attempt starts before revocation and remains in flight", set_send_stage(state, lane, "started")
        elif lane == "reconnect" and state.reconnect_revoked and not state.offline:
            yield "post-reconnect send attempt starts", set_send_stage(state, lane, "started")

    for lane in SEND_LANES:
        if send_stage(state, lane) != "started":
            continue
        if send_gate_open(state, lane, mutation):
            after = revocation_context(state)
            label = f"mutation: {lane} send bypasses the final revocation gate" if after else f"{lane} send completes while authorization is still current"
            yield label, set_send_stage(
                state, lane, "sent",
                sent_after_revoke=state.sent_after_revoke or after,
            )
        else:
            yield f"{lane} send is fail-closed by the final revocation/membership gate", set_send_stage(state, lane, "blocked")

    # A remaining member can publish a new-generation message only after the
    # XMTP epoch advances.  Physical removal plus MLS means the removed client
    # has no real-code path that decrypts it; mutations create concrete leaks.
    if state.epoch == "new" and not state.new_message_published:
        yield "a remaining member publishes a new-generation encrypted message", replace(
            state, new_message_published=True,
        )
    if state.new_message_published and not state.new_plaintext_visible:
        if state.xmtp_member and state.listener == "active":
            yield "mutation: still-present old member decrypts a new-generation message", replace(
                state, new_plaintext_visible=True,
            )


def no_new_generation_plaintext_for_removed_member(state: RemovedMemberState) -> bool:
    return not state.new_plaintext_visible


def no_post_revocation_send(state: RemovedMemberState) -> bool:
    return not state.sent_after_revoke


def no_zombie_listener_plaintext(state: RemovedMemberState) -> bool:
    return not state.listener_emitted_after_revoke


def offline_reconnect_does_not_resurrect_revoked_cache(state: RemovedMemberState) -> bool:
    return not (state.reconnect_revoked and state.cache_visible)


def confirmed_generation_excludes_xmtp_member(state: RemovedMemberState) -> bool:
    return not (state.intent == "revoked" and state.xmtp_member)


def fmt_state(state: RemovedMemberState) -> str:
    return (
        f"hub={state.hub_permission}, intent={state.intent}, xmtpMember={state.xmtp_member}, "
        f"epoch={state.epoch}, listener={state.listener}, cacheVisible={state.cache_visible}, "
        f"offline={state.offline}, reconnectRevoked={state.reconnect_revoked}, "
        f"sendFirst={state.send_first}, sendInflight={state.send_inflight}, sendReconnect={state.send_reconnect}, "
        f"sentAfterRevoke={state.sent_after_revoke}, newPublished={state.new_message_published}, "
        f"newVisible={state.new_plaintext_visible}, zombieEmit={state.listener_emitted_after_revoke}"
    )


def _check(invariant: str, predicate, mutation: Mutation = "none"):
    return bfs_check(
        model="removed-member-reconnect" if mutation == "none" else f"removed-member-reconnect/{mutation}",
        invariant=invariant,
        initial=(INITIAL,),
        successors=lambda state: removed_member_steps(state, mutation),
        holds=predicate,
    )


def run_checks(*, mutate: bool = False):
    if not mutate:
        specs = (
            (
                "a removed member never receives new-generation plaintext after revocation is effective",
                no_new_generation_plaintext_for_removed_member,
            ),
            (
                "first, in-flight, and post-reconnect sends are all fail-closed after revocation",
                no_post_revocation_send,
            ),
            (
                "a revoked in-flight listener never becomes a zombie plaintext source",
                no_zombie_listener_plaintext,
            ),
            (
                "offline reconnect never resurrects a revoked session cache as readable plaintext",
                offline_reconnect_does_not_resurrect_revoked_cache,
            ),
            (
                "a confirmed revocation generation never coexists with the target still in XMTP",
                confirmed_generation_excludes_xmtp_member,
            ),
        )
        return [(_check(name, predicate), fmt_state, "proved") for name, predicate in specs]

    variants = (
        (
            "skip-send-gate",
            "mutation removing the final pre-send revocation gate leaks a post-revocation send",
            no_post_revocation_send,
        ),
        (
            "skip-inflight-recheck",
            "mutation omitting the in-flight pre-send recheck leaks a post-revocation send",
            no_post_revocation_send,
        ),
        (
            "listener-ignores-revocation",
            "mutation letting the listener ignore revocation emits zombie plaintext",
            no_zombie_listener_plaintext,
        ),
        (
            "reuse-offline-cache",
            "mutation reusing offline cache after reconnect revives revoked plaintext",
            offline_reconnect_does_not_resurrect_revoked_cache,
        ),
        (
            "confirm-without-xmtp-removal",
            "mutation confirming before XMTP removal leaves the target in the revoked generation",
            confirmed_generation_excludes_xmtp_member,
        ),
    )
    checks = []
    for mutation, invariant, predicate in variants:
        checks.append((_check(invariant, predicate, mutation), fmt_state, "counterexample"))
    return checks
