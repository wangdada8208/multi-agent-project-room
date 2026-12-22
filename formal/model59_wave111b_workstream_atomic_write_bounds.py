"""Model 59 — Wave 111B workstream atomic writeback boundaries.

Grounding: ``backend/app/activity/workstream.py`` writes dirty mirror entries
through one ``_WRITE_IF_NEWER_LUA`` eval.  It does not pre-read and has no
non-atomic compare-and-set fallback; only result 0/2 reads the authoritative
post-eval value.  ``backend/app/activity/workstream_storage.py`` compares
decimal ordering strings by length then digits.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable

from modelcheck import bfs_check

MODEL = "wave111b-workstream-dirty-write-single-atomic-lua-boundary"
CASES = (
    "no-remote", "remote-older", "remote-newer", "same-fingerprint",
    "same-order-other-fingerprint", "legacy-older", "legacy-newer",
    "redis-outage", "empty-authoritative-clean", "empty-authoritative-dirty",
    "expired-remote", "expired-mirror", "epoch-vs-seq",
)

@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    status: int | None = None
    evals: int = 0
    sets: int = 0
    gets_before_eval: int = 0
    gets_after_eval: int = 0
    mirror_dirty: bool = True
    mirror_value: str = "candidate"
    selected: str = ""
    events: tuple[str, ...] = ()

INITIAL = tuple(S(case, mirror_dirty=case != "empty-authoritative-clean") for case in CASES)


def _remote(case: str) -> tuple[int, int, int, str] | None:
    # epoch, seq, updated_at, fingerprint.  Candidate is (10, 2, 100, "same").
    if case == "remote-older": return (9, 99, 90, "remote")
    if case == "remote-newer": return (11, 1, 110, "remote")
    if case == "same-fingerprint": return (10, 2, 110, "same")
    if case == "same-order-other-fingerprint": return (10, 2, 110, "other")
    if case == "legacy-older": return (0, 0, 90, "legacy")
    if case == "legacy-newer": return (0, 0, 110, "legacy")
    if case == "expired-remote": return (11, 1, 110, "expired")
    if case == "epoch-vs-seq": return (9, 2**53 - 1, 110, "remote")
    return None


def _lua_status(remote, mutation: str) -> int:
    if remote is None: return 1
    e, q, upd, fp = remote
    if mutation == "stale-overwrites": return 1
    if e or q:
        if mutation == "seq-dominates":
            return 0 if q > 2 else 1
        if e > 10 or (e == 10 and q > 2): return 0
        if e == 10 and q == 2:
            if fp == "same": return 2 if mutation != "duplicate-rewrites" else 1
            return 0 if mutation != "equal-order-accepts-conflict" else 1
        return 1
    return 1 if upd <= 100 else 0


def steps(s: S, mutation: str) -> Iterable[tuple[str, S]]:
    if s.terminal: return
    case = s.case
    if case == "redis-outage":
        yield "Redis outage leaves the dirty mirror owned by this process", replace(
            s, terminal=True, mirror_dirty=True, selected="candidate", events=("redis-unavailable", "mirror-retained"))
        return
    if case.startswith("empty-authoritative"):
        dirty = case.endswith("dirty")
        evict = not dirty
        if mutation == "clean-resurrects" and not dirty: evict = False
        yield "select against authoritative empty Redis after writeback sync", replace(
            s, terminal=True, mirror_dirty=dirty, mirror_value="candidate" if dirty or not evict else "",
            selected="candidate" if dirty or not evict else "", events=("authoritative-empty", "clean-evicted" if evict else "mirror-retained"))
        return
    if case in {"expired-remote", "expired-mirror"}:
        visible = mutation == "expired-visible"
        yield "expire remote and mirrored heartbeat records before selection", replace(
            s, terminal=True, selected="stale" if visible else "", events=("expiry-filtered" if not visible else "mutation-expired-visible"),)
        return

    remote = _remote(case)
    events: list[str] = []
    gets_before = 1 if mutation == "pre-read" else 0
    if gets_before: events.append("mutation-pre-read")
    status = _lua_status(remote, mutation)
    events.append("atomic-lua-eval")
    evals, sets, gets_after = 1, 0, 0
    if mutation == "fallback-set":
        sets = 1; events.append("mutation-nonatomic-set")
    dirty, mirror, selected = True, "candidate", "candidate"
    if status == 1:
        dirty = mutation == "dirty-stays"
        mirror = "candidate"
    else:
        if mutation != "drop-remote-read":
            gets_after = 1; events.append("post-eval-get")
        if remote is not None and mutation != "drop-remote-read":
            dirty = False; mirror = "remote"; selected = "remote"
        elif mutation == "drop-remote-read":
            selected = "candidate"
    yield "write back one dirty workstream heartbeat through the Lua boundary", replace(
        s, terminal=True, status=status, evals=evals, sets=sets, gets_before_eval=gets_before,
        gets_after_eval=gets_after, mirror_dirty=dirty, mirror_value=mirror, selected=selected,
        events=tuple(events),
    )


def fmt(s: S) -> str:
    return f"workstream[{s.case}, status={s.status}, evals={s.evals}, sets={s.sets}, dirty={s.mirror_dirty}, selected={s.selected or '-'}]"


def no_get_before_eval(s: S) -> bool: return not s.terminal or s.gets_before_eval == 0

def one_lua_and_no_fallback_set(s: S) -> bool:
    if not s.terminal or s.case.startswith(("empty", "expired")) or s.case == "redis-outage": return True
    return s.evals == 1 and s.sets == 0

def success_clears_dirty(s: S) -> bool:
    return not s.terminal or s.status != 1 or not s.mirror_dirty

def rejected_or_duplicate_adopts_remote(s: S) -> bool:
    return not s.terminal or s.status not in (0, 2) or (s.gets_after_eval == 1 and s.mirror_value == "remote" and not s.mirror_dirty)

def stale_never_overwrites(s: S) -> bool:
    return not s.terminal or s.case not in {"remote-newer", "legacy-newer"} or (s.status == 0 and s.selected == "remote")

def equal_order_conflict_is_stale(s: S) -> bool:
    return not s.terminal or s.case != "same-order-other-fingerprint" or (s.status == 0 and s.selected == "remote")

def duplicate_is_idempotent(s: S) -> bool:
    return not s.terminal or s.case != "same-fingerprint" or (s.status == 2 and s.sets == 0)

def epoch_dominates_seq(s: S) -> bool:
    return not s.terminal or s.case != "epoch-vs-seq" or s.status == 1

def expired_records_invisible(s: S) -> bool:
    return not s.terminal or not s.case.startswith("expired") or s.selected == ""

def clean_not_resurrected_dirty_retained(s: S) -> bool:
    if not s.terminal: return True
    if s.case == "empty-authoritative-clean": return s.selected == "" and not s.mirror_value
    if s.case == "empty-authoritative-dirty": return s.selected == "candidate" and s.mirror_dirty
    return True

SPECS = (
    ("dirty writeback never performs a Redis get before the Lua eval", no_get_before_eval),
    ("dirty writeback uses one Lua eval and no nonatomic fallback set", one_lua_and_no_fallback_set),
    ("successful Lua publication clears the dirty mirror bit", success_clears_dirty),
    ("stale or duplicate Lua results post-read and adopt authoritative remote state", rejected_or_duplicate_adopts_remote),
    ("a stale candidate never overwrites a newer remote heartbeat", stale_never_overwrites),
    ("equal ordering with a different fingerprint is stale rather than duplicate", equal_order_conflict_is_stale),
    ("exact duplicate publication is idempotent and does not rewrite", duplicate_is_idempotent),
    ("epoch comparison dominates sequence comparison", epoch_dominates_seq),
    ("expired remote and mirror records are invisible to selection", expired_records_invisible),
    ("clean mirrors never resurrect while dirty mirrors survive for writeback", clean_not_resurrected_dirty_retained),
)


def _check(name, pred, mutation="none"):
    return bfs_check(model=MODEL if mutation == "none" else f"{MODEL}/{mutation}", invariant=name,
        initial=INITIAL, successors=lambda s: steps(s, mutation), holds=pred)


def run_checks(*, mutate: bool = False):
    if not mutate: return [(_check(n, p), fmt, "proved") for n, p in SPECS]
    variants = (
        ("pre-read", "mutation pre-reading before Lua reintroduces a non-atomic check-write gap", no_get_before_eval),
        ("fallback-set", "mutation falling back to SET bypasses atomic ordering arbitration", one_lua_and_no_fallback_set),
        ("dirty-stays", "mutation leaving dirty set after successful publication causes repeated writes", success_clears_dirty),
        ("drop-remote-read", "mutation dropping the post-eval read loses the authoritative winner", rejected_or_duplicate_adopts_remote),
        ("stale-overwrites", "mutation accepting stale candidates rolls back newer workstream state", stale_never_overwrites),
        ("equal-order-accepts-conflict", "mutation treating equal-order conflicts as writable accepts divergent heartbeats", equal_order_conflict_is_stale),
        ("duplicate-rewrites", "mutation rewriting exact duplicates breaks idempotent retry semantics", duplicate_is_idempotent),
        ("seq-dominates", "mutation letting seq dominate epoch accepts cross-epoch regressions", epoch_dominates_seq),
        ("expired-visible", "mutation exposing expired heartbeat metadata resurrects stale work", expired_records_invisible),
        ("clean-resurrects", "mutation resurrecting a clean mirror after authoritative absence restores cleared state", clean_not_resurrected_dirty_retained),
    )
    return [(_check(inv, pred, mutation), fmt, "counterexample") for mutation, inv, pred in variants]
