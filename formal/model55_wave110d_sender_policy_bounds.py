"""Model 55 — Wave 110D sender-policy roster cache and revocation boundaries.

Grounding in Wave 110D (PR #341) on origin/main:

- ``workers/xmtp-member/src/senderPolicy.ts`` validates finite nonnegative TTLs
  and positive integer cache limits before constructing ``GroupMemberCache``.
- ``parseGroupMembers`` is all-or-nothing: malformed members, missing or empty
  ``accountIdentifiers``, and non-EIP-55-shaped lowercase-normalized addresses
  produce an empty roster rather than partial trust.
- Refresh versions prevent an older in-flight nonempty roster from writing the
  cache after a newer refresh wins with an empty roster.  Invalidation epochs
  also suppress stale writes and stale positive results.
- A revoked sender is reaccepted only after a forced fresh roster proves present,
  the group epoch is unchanged, and the durable revocation marker is removed.
- Cache insertion is bounded by ``maxGroups`` with oldest-entry eviction.

Finite scope: roster fetching is represented by abstract nonempty/empty outcomes;
TTL time and promise scheduling are finite control states.  Ethereum addresses
are normalized lowercase strings.  The cache bound is scaled to two groups so
LRU eviction is exhaustively visible without depending on the production default.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

MODEL = "wave110d-sender-policy-roster-refresh-revocation-cache-boundary"

Mutation = Literal[
    "none",
    "constructor-bounds-removed",
    "malformed-roster-cached",
    "unbounded-cache",
    "revocation-not-refreshed",
    "epoch-ignored",
    "stale-version-accepted",
]

MEMBER = "0x1111111111111111111111111111111111111111"
MEMBER_UPPER = "0x1111111111111111111111111111111111111111".upper()

CASES = (
    "ttl-nan",
    "ttl-positive-infinity",
    "ttl-negative",
    "ttl-zero-valid",
    "max-zero",
    "max-noninteger",
    "roster-valid",
    "roster-missing-identifiers",
    "roster-empty-identifiers",
    "roster-bad-address",
    "cache-overflow",
    "revoke-present-stable-success",
    "revoke-present-remove-fails",
    "revoke-absent",
    "revoke-epoch-changed",
    "invalidate-inflight",
    "race-stale-nonempty-then-empty",
)


@dataclass(frozen=True)
class SenderState:
    case: str
    terminal: bool = False
    step: int = 0
    accepted: bool = False
    constructor_error: str = ""
    roster: tuple[str, ...] = ()
    roster_cached: bool = False
    cache_groups: tuple[str, ...] = ()
    authorized: bool = False
    removal_attempted: bool = False
    forced_refresh: bool = False
    stable_epoch: bool = False
    pc_first: str = "idle"
    pc_second: str = "idle"
    current_version: int = 0
    cache_member: bool = False
    result_first: str = ""
    result_second: str = ""
    post_lookup_result: str = ""
    events: tuple[str, ...] = ()


INITIAL = tuple(SenderState(case) for case in CASES)


def _finish(state: SenderState, **updates) -> SenderState:
    return replace(state, terminal=True, **updates)


def _constructor_case(state: SenderState, mutation: Mutation) -> Iterable[tuple[str, SenderState]]:
    invalid = state.case in {"ttl-nan", "ttl-positive-infinity", "ttl-negative", "max-zero", "max-noninteger"}
    if invalid and mutation == "constructor-bounds-removed":
        yield "mutation: accept a non-finite negative TTL or invalid cache bound", _finish(
            state,
            accepted=True,
            events=("mutation-constructor-bounds-removed",),
        )
        return
    if invalid:
        yield "reject invalid TTL and cache cardinality before a roster can be pinned", _finish(
            state,
            constructor_error="invalid_group_member_cache_bounds",
            events=("constructor-rejected",),
        )
        return
    yield "accept the finite zero TTL and positive integer cache bound", _finish(
        state,
        accepted=True,
        events=("constructor-accepted",),
    )


def _roster_case(state: SenderState, mutation: Mutation) -> Iterable[tuple[str, SenderState]]:
    if state.case == "roster-valid":
        yield "normalize every valid account identifier into one lowercase roster", _finish(
            state,
            accepted=True,
            roster=(MEMBER,),
            roster_cached=True,
            events=("parse-all-identifiers", "cache-nonempty-roster"),
        )
        return
    if mutation == "malformed-roster-cached":
        yield "mutation: cache a partial roster despite malformed member shape", _finish(
            state,
            accepted=True,
            roster=(MEMBER,),
            roster_cached=True,
            events=("mutation-malformed-roster-cached",),
        )
        return
    yield "treat malformed roster data as an empty uncached roster instead of partial trust", _finish(
        state,
        roster=(),
        roster_cached=False,
        events=("parse-fail-closed-empty-roster", "no-cache-write"),
    )


def _cache_case(state: SenderState, mutation: Mutation) -> Iterable[tuple[str, SenderState]]:
    groups = ("g0", "g1", "g2") if mutation == "unbounded-cache" else ("g1", "g2")
    action = "mutation: retain every group without the bounded oldest eviction" if mutation == "unbounded-cache" else "insert three groups into a two-group cache and evict the oldest"
    yield action, _finish(
        state,
        cache_groups=groups,
        events=tuple(f"insert:{group}" for group in ("g0", "g1", "g2")) + (("mutation-unbounded-cache",) if mutation == "unbounded-cache" else ("evict:g0",)),
    )


def _revocation_case(state: SenderState, mutation: Mutation) -> Iterable[tuple[str, SenderState]]:
    present = state.case in {"revoke-present-stable-success", "revoke-present-remove-fails"}
    stable = state.case != "revoke-epoch-changed"
    removal_succeeds = state.case == "revoke-present-stable-success"
    if mutation == "revocation-not-refreshed":
        yield "mutation: clear revocation and authorize from a stale unfresh roster", _finish(
            state,
            authorized=True,
            forced_refresh=False,
            stable_epoch=False,
            removal_attempted=True,
            events=("mutation-revocation-not-refreshed", "stale-cache-authorize"),
        )
        return
    authorized = present and stable and removal_succeeds
    events = ["revocation-marker-read", "force-refresh-roster"]
    if present:
        events.append("fresh-roster-present")
    else:
        events.append("fresh-roster-absent")
    events.append("epoch-stable" if stable else "epoch-changed")
    if authorized:
        events.extend(("remove-revocation-marker", "authorize-sender"))
    else:
        events.append("deny-sender")
    yield "rekey a revoked sender only through forced presence stable epoch and durable marker removal", _finish(
        state,
        authorized=authorized,
        forced_refresh=True,
        stable_epoch=stable,
        removal_attempted=authorized,
        events=tuple(events),
    )


def _invalidate_case(state: SenderState, mutation: Mutation) -> Iterable[tuple[str, SenderState]]:
    if state.step == 0:
        yield "start a roster refresh at the pre-invalidation group epoch", replace(
            state,
            step=1,
            events=("refresh-start:epoch0",),
        )
        return
    if state.step == 1:
        yield "invalidate the group while the roster refresh is still in flight", replace(
            state,
            step=2,
            events=state.events + ("invalidate:epoch1", "delete-cached-roster"),
        )
        return
    if mutation == "epoch-ignored":
        yield "mutation: write and trust the stale roster despite the advanced invalidation epoch", _finish(
            state,
            step=3,
            authorized=True,
            roster_cached=True,
            events=state.events + ("mutation-epoch-ignored", "authorize-stale-member"),
        )
        return
    yield "suppress the stale roster write and fail closed because the epoch advanced", _finish(
        state,
        step=3,
        authorized=False,
        roster_cached=False,
        events=state.events + ("epoch-mismatch", "return-empty-roster", "deny-sender"),
    )


def _race_actions(state: SenderState, mutation: Mutation) -> Iterable[tuple[str, SenderState]]:
    if state.pc_first == "idle":
        yield "first forced refresh starts and installs version one", replace(
            state,
            pc_first="in-flight",
            current_version=1,
            events=state.events + ("start-first:v1",),
        )
    if state.pc_first == "in-flight":
        cache_member = state.cache_member or mutation == "stale-version-accepted" or state.current_version == 1
        yield "first refresh finishes with the older nonempty roster", replace(
            state,
            pc_first="done",
            result_first="present",
            cache_member=cache_member,
            events=state.events + ("finish-first:present", "cache-first-stale" if cache_member else "suppress-first-stale"),
        )
    if state.pc_second == "idle" and state.pc_first in {"in-flight", "done"}:
        yield "second forced refresh starts, supersedes the first version, and evicts the old cache entry", replace(
            state,
            pc_second="in-flight",
            current_version=2,
            cache_member=False,
            events=state.events + ("start-second:v2", "delete-old-cache-entry"),
        )
    if state.pc_second == "in-flight":
        yield "second refresh finishes with the newer empty roster", replace(
            state,
            pc_second="done",
            result_second="absent",
            events=state.events + ("finish-second:empty", "empty-roster-not-cached"),
        )
    if state.pc_first == "done" and state.pc_second == "done" and not state.post_lookup_result:
        result = "present" if state.cache_member else "absent"
        yield "post-settle lookup uses only the surviving cache state", _finish(
            state,
            post_lookup_result=result,
            events=state.events + (f"post-lookup:{result}",),
        )


def sender_steps(state: SenderState, mutation: Mutation) -> Iterable[tuple[str, SenderState]]:
    if state.terminal:
        return
    if state.case.startswith("ttl-") or state.case.startswith("max-"):
        yield from _constructor_case(state, mutation)
        return
    if state.case.startswith("roster-"):
        yield from _roster_case(state, mutation)
        return
    if state.case == "cache-overflow":
        yield from _cache_case(state, mutation)
        return
    if state.case.startswith("revoke-"):
        yield from _revocation_case(state, mutation)
        return
    if state.case == "invalidate-inflight":
        yield from _invalidate_case(state, mutation)
        return
    yield from _race_actions(state, mutation)


def constructor_ttl_and_cache_bounds_fail_closed(state: SenderState) -> bool:
    if not state.terminal or not (state.case.startswith("ttl-") or state.case.startswith("max-")):
        return True
    if state.case == "ttl-zero-valid":
        return state.accepted and not state.constructor_error
    return not state.accepted and state.constructor_error == "invalid_group_member_cache_bounds"


def malformed_group_rosters_are_empty_and_never_cached(state: SenderState) -> bool:
    if not state.terminal or not state.case.startswith("roster-"):
        return True
    if state.case == "roster-valid":
        return state.roster == (MEMBER,) and state.roster_cached
    return state.roster == () and not state.roster_cached and not state.accepted


def group_member_cache_is_bounded_and_evicts_oldest_group(state: SenderState) -> bool:
    if not state.terminal or state.case != "cache-overflow":
        return True
    return state.cache_groups == ("g1", "g2") and len(state.cache_groups) <= 2 and "evict:g0" in state.events


def revoked_sender_reentry_requires_forced_presence_stable_epoch_and_durable_removal(state: SenderState) -> bool:
    if not state.terminal or not state.case.startswith("revoke-"):
        return True
    if state.case == "revoke-present-stable-success":
        return state.authorized and state.forced_refresh and state.stable_epoch and state.removal_attempted
    return not state.authorized and not state.removal_attempted


def invalidation_during_refresh_suppresses_stale_cache_and_denies_sender(state: SenderState) -> bool:
    if not state.terminal or state.case != "invalidate-inflight":
        return True
    return not state.authorized and not state.roster_cached and "epoch-mismatch" in state.events


def stale_nonempty_refresh_cannot_overwrite_newer_empty_roster(state: SenderState) -> bool:
    if state.case != "race-stale-nonempty-then-empty":
        return True
    if state.cache_member and state.current_version == 2 and "finish-second:empty" in state.events:
        return False
    if not state.terminal:
        return True
    return state.result_first == "present" and state.result_second == "absent" and state.post_lookup_result == "absent" and not state.cache_member


def fmt_sender(state: SenderState) -> str:
    return f"sender[{state.case}, step={state.step}, cache={state.cache_groups}, member={state.cache_member}, auth={state.authorized}]"


def _check(invariant: str, predicate, mutation: Mutation = "none"):
    return bfs_check(
        model=MODEL if mutation == "none" else f"{MODEL}/{mutation}",
        invariant=invariant,
        initial=INITIAL,
        successors=lambda state: sender_steps(state, mutation),
        holds=predicate,
    )


SPECS = (
    ("constructor TTL and cache bounds fail closed", constructor_ttl_and_cache_bounds_fail_closed),
    ("malformed group rosters are empty and never cached", malformed_group_rosters_are_empty_and_never_cached),
    ("group member cache is bounded and evicts oldest group", group_member_cache_is_bounded_and_evicts_oldest_group),
    ("revoked sender reentry requires forced presence stable epoch and durable removal", revoked_sender_reentry_requires_forced_presence_stable_epoch_and_durable_removal),
    ("invalidation during refresh suppresses stale cache and denies sender", invalidation_during_refresh_suppresses_stale_cache_and_denies_sender),
    ("stale nonempty refresh cannot overwrite newer empty roster", stale_nonempty_refresh_cannot_overwrite_newer_empty_roster),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        return [(_check(name, predicate), fmt_sender, "proved") for name, predicate in SPECS]

    variants = (
        ("constructor-bounds-removed", "mutation accepting invalid TTL or cache cardinality pins attacker-controlled roster state", constructor_ttl_and_cache_bounds_fail_closed),
        ("malformed-roster-cached", "mutation caching malformed rosters turns partial attacker data into sender authority", malformed_group_rosters_are_empty_and_never_cached),
        ("unbounded-cache", "mutation removing cache bounds defeats oldest-group eviction and memory isolation", group_member_cache_is_bounded_and_evicts_oldest_group),
        ("revocation-not-refreshed", "mutation reauthorizing revoked senders without a fresh stable roster reopens revocation bypass", revoked_sender_reentry_requires_forced_presence_stable_epoch_and_durable_removal),
        ("epoch-ignored", "mutation ignoring invalidation epochs writes stale roster data after revocation", invalidation_during_refresh_suppresses_stale_cache_and_denies_sender),
        ("stale-version-accepted", "mutation accepting stale refresh versions lets an older nonempty roster survive a newer empty roster", stale_nonempty_refresh_cannot_overwrite_newer_empty_roster),
    )
    return [(_check(invariant, predicate, mutation), fmt_sender, "counterexample") for mutation, invariant, predicate in variants]
