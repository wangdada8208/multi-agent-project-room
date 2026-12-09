"""Model 59 — Wave 114D owner-notes loopback and room-inbox cursor bounds.

Grounding: ``workers/xmtp-member/src/ownerNotesHttp.ts`` accepts only
``localhost`` (including a trailing dot), IPv6 ``[::1]``, and the full IPv4
``127.0.0.0/8`` loopback range in both Host and Origin, while rejecting
credentials, query-bearing origins, lookalike hosts, and malformed notes.
``workers/xmtp-member/src/roomInbox.ts`` stores cursor timestamps as decimal
``BigInt`` strings, installs the first cursor, advances only upward, and
rebuilds the same monotone cursor after compact/crash replay.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable

from modelcheck import bfs_check

MODEL = "wave114d-owner-notes-loopback-room-inbox-bigint-cursor-bounds"
CASES = (
    "owner-ip", "owner-localhost-dot", "owner-ipv6", "owner-credentials",
    "owner-evil-host", "inbox-first-high", "inbox-lower", "inbox-equal",
    "inbox-bigint", "inbox-crash-replay", "inbox-malformed",
)

@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    accepted: bool = False
    status: int = 0
    notes_keys: tuple[str, ...] = ()
    cursor: str = ""
    events: tuple[str, ...] = ()

INITIAL = tuple(S(c) for c in CASES)
MAX_SAFE = 9007199254740991


def steps(s: S, mutation: str) -> Iterable[tuple[str, S]]:
    if s.terminal: return
    if s.case.startswith("owner-"):
        good = s.case in {"owner-ip", "owner-localhost-dot", "owner-ipv6"}
        if mutation == "reject-ipv6" and s.case == "owner-ipv6": good = False
        if mutation == "accept-credentials" and s.case == "owner-credentials": good = True
        if mutation == "accept-evil-host" and s.case == "owner-evil-host": good = True
        keys = ("self_name", "turns_seen", "action", "block_reason") if good and mutation != "leak-extra-note" else (("self_name", "turns_seen", "action", "block_reason", "debug") if good else ())
        yield "validate Host Origin and owner note shape at the loopback boundary", replace(
            s, terminal=True, accepted=good, status=200 if good else 403, notes_keys=keys,
            events=("owner-accepted",) if good else ("owner-rejected",))
        return

    ev: list[str] = []
    cursor = ""
    if s.case == "inbox-first-high":
        cursor = "" if mutation == "reject-first" else "120"; ev.append("mutation-reject-first" if mutation == "reject-first" else "install-first-cursor")
    elif s.case == "inbox-lower":
        cursor = "100" if mutation != "overwrite-low" else "90"; ev.append("reject-lower" if cursor == "100" else "mutation-overwrite-lower")
    elif s.case == "inbox-equal":
        cursor = "100" if mutation != "overwrite-low" else "101"; ev.append("reject-equal" if cursor == "100" else "mutation-overwrite-equal")
    elif s.case == "inbox-bigint":
        a, b = str(MAX_SAFE + 1), str(MAX_SAFE + 2)
        cursor = b if mutation != "number-rounding" else str(MAX_SAFE + 1)
        ev.append("advance-bigint" if cursor == b else "mutation-rounded-bigint")
    elif s.case == "inbox-crash-replay":
        cursor = "120" if mutation != "replay-regresses" else "90"; ev.append("compact-replay-monotone" if cursor == "120" else "mutation-replay-regression")
    else:
        if mutation == "accept-malformed": cursor = "90"; ev.append("mutation-accept-malformed")
        else: cursor = "120"; ev.extend(("reject-malformed-cursor", "restore-fresh-message"))
    yield "apply or replay room inbox cursor events monotonically", replace(
        s, terminal=True, accepted=bool(cursor), cursor=cursor, events=tuple(ev))


def fmt(s: S) -> str:
    return f"owner-inbox[{s.case}, accepted={s.accepted}, status={s.status}, cursor={s.cursor or '-'}]"


def canonical_loopback_accepted(s: S) -> bool:
    return not s.terminal or s.case not in {"owner-ip", "owner-localhost-dot", "owner-ipv6"} or s.status == 200

def credentials_and_evil_rejected(s: S) -> bool:
    return not s.terminal or s.case not in {"owner-credentials", "owner-evil-host"} or (s.status == 403 and not s.accepted)

def success_does_not_leak_extra_note_keys(s: S) -> bool:
    return not s.terminal or not s.case.startswith("owner-") or s.status != 200 or set(s.notes_keys) == {"self_name", "turns_seen", "action", "block_reason"}

def first_cursor_installs(s: S) -> bool:
    return not s.terminal or s.case != "inbox-first-high" or s.cursor == "120"

def lower_cursor_never_replaces(s: S) -> bool:
    return not s.terminal or s.case != "inbox-lower" or s.cursor == "100"

def equal_cursor_never_replaces(s: S) -> bool:
    return not s.terminal or s.case != "inbox-equal" or s.cursor == "100"

def bigint_distinct_above_number_boundary(s: S) -> bool:
    return not s.terminal or s.case != "inbox-bigint" or s.cursor == str(MAX_SAFE + 2)

def crash_replay_never_regresses(s: S) -> bool:
    return not s.terminal or s.case != "inbox-crash-replay" or s.cursor == "120"

def malformed_cursor_fails_closed(s: S) -> bool:
    return not s.terminal or s.case != "inbox-malformed" or (s.cursor == "120" and "reject-malformed-cursor" in s.events)

def stale_cursor_does_not_block_fresh_restore(s: S) -> bool:
    return not s.terminal or s.case != "inbox-malformed" or "restore-fresh-message" in s.events

SPECS = (
    ("canonical loopback owner note requests are accepted", canonical_loopback_accepted),
    ("credentials and lookalike owner note hosts are rejected with 403", credentials_and_evil_rejected),
    ("successful owner notes never leak extra object keys", success_does_not_leak_extra_note_keys),
    ("the first inbox cursor installs without requiring a prior value", first_cursor_installs),
    ("a lower inbox cursor never replaces the current cursor", lower_cursor_never_replaces),
    ("an equal inbox cursor never replaces the current cursor", equal_cursor_never_replaces),
    ("BigInt cursors distinguish timestamps above the JS safe-number boundary", bigint_distinct_above_number_boundary),
    ("compact or crash replay never regresses the inbox cursor", crash_replay_never_regresses),
    ("malformed cursor shapes fail closed", malformed_cursor_fails_closed),
    ("a stale malformed cursor does not block fresh message restore", stale_cursor_does_not_block_fresh_restore),
)


def _check(name, pred, mutation="none"):
    return bfs_check(model=MODEL if mutation == "none" else f"{MODEL}/{mutation}", invariant=name,
        initial=INITIAL, successors=lambda s: steps(s, mutation), holds=pred)


def run_checks(*, mutate: bool = False):
    if not mutate: return [(_check(n, p), fmt, "proved") for n, p in SPECS]
    variants = (
        ("reject-ipv6", "mutation rejecting IPv6 loopback breaks a canonical local owner boundary", canonical_loopback_accepted),
        ("accept-credentials", "mutation accepting credentialed origins admits browser authority confusion", credentials_and_evil_rejected),
        ("leak-extra-note", "mutation echoing extra owner-note keys widens the response schema", success_does_not_leak_extra_note_keys),
        ("reject-first", "mutation refusing first cursor installation loses inbox startup", first_cursor_installs),
        ("overwrite-low", "mutation accepting lower cursors reopens already handled inbox history", lower_cursor_never_replaces),
        ("overwrite-low", "mutation accepting equal cursors permits duplicate replay", equal_cursor_never_replaces),
        ("number-rounding", "mutation storing cursors as JS numbers collapses high BigInt timestamps", bigint_distinct_above_number_boundary),
        ("replay-regresses", "mutation replaying compact history backwards regresses durable progress", crash_replay_never_regresses),
        ("accept-malformed", "mutation accepting malformed cursor shapes bypasses fail-closed restore", malformed_cursor_fails_closed),
        ("accept-malformed", "mutation honoring stale malformed cursors blocks later fresh restore", stale_cursor_does_not_block_fresh_restore),
    )
    return [(_check(inv, pred, mutation), fmt, "counterexample") for mutation, inv, pred in variants]
