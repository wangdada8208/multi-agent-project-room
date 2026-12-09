"""Model 59 — Wave 114D secure identity publication and bounded state reads.

Grounding: ``workers/xmtp-member/src/secureFile.ts`` writes through a hidden
0600 temp file, fsync, close, hard-link, and directory fsync; a losing link is
a real ``EEXIST`` error. ``workers/xmtp-member/src/bot-bridge.ts`` reads with
``O_NOFOLLOW``, validates ``fstat`` regularity/mode, rejects files above 64
KiB, validates both private keys, and recursively reloads the winner after an
``EEXIST`` race.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable

from modelcheck import bfs_check

MODEL = "wave114d-xmtp-secure-exclusive-identity-convergence-bounds"
MAX_BYTES = 64 * 1024
VALIDATION_CASES = ("oversize", "exact-limit-valid", "symlink", "directory", "malformed-key", "valid-existing")
CASES = ("exclusive-race", "exclusive-preexisting") + VALIDATION_CASES

@dataclass(frozen=True)
class S:
    case: str
    file_owner: str = ""
    p1: int = 0
    p2: int = 0
    r1: str = ""
    r2: str = ""
    terminal: bool = False
    read_accepted: bool = False
    error_codes: tuple[str, ...] = ()
    rewritten: bool = False
    events: tuple[str, ...] = ()

INITIAL = tuple(
    S(case, file_owner="winner" if case in {"exclusive-preexisting", "valid-existing", "malformed-key"} else "")
    for case in CASES
)


def _race_step(s: S, racer: int, mutation: str):
    own = f"r{racer}"
    events = list(s.events)
    errors = list(s.error_codes)
    owner, result, done = s.file_owner, own, 1
    if owner:
        errors.append("EEXIST" if mutation != "drop-eexist-code" else "EOTHER")
        if mutation == "loser-overwrites":
            owner = own
            events.append("mutation-loser-overwrite")
        result = owner if mutation != "diverge-racers" else f"diverged-{own}"
        events.append("reload-winner")
    else:
        owner = own
        if mutation == "skip-fsync-order": events.extend(("temp-write", "hard-link", "fsync-later"))
        else: events.extend(("temp-write-0600", "temp-fsync", "temp-close", "hard-link", "dir-fsync"))
        if mutation == "loser-regenerates": result = f"regenerated-{own}"
    patch = {"file_owner": owner, "events": tuple(events), "error_codes": tuple(errors)}
    if racer == 1: patch.update(p1=done, r1=result)
    else: patch.update(p2=done, r2=result)
    if (patch.get("p1", s.p1) or s.case != "exclusive-race") and (patch.get("p2", s.p2) or s.case != "exclusive-race"):
        if s.case == "exclusive-preexisting" or (patch.get("p1", s.p1) and patch.get("p2", s.p2)):
            patch["terminal"] = True
    return replace(s, **patch)


def _validation_step(s: S, mutation: str):
    events = ["open-no-follow"]
    accepted = False
    rewritten = False
    if s.case == "symlink" and mutation != "follow-symlink":
        events.append("reject-e-loop-no-follow")
    elif s.case == "symlink" and mutation == "follow-symlink":
        accepted = True; events.append("mutation-followed-symlink")
    else:
        events.append("fstat")
        if s.case == "directory" and mutation != "skip-fstat":
            events.append("reject-not-regular")
        elif s.case == "directory":
            accepted = True; events.append("mutation-accepted-nonregular")
        elif s.case == "oversize" and mutation != "parse-before-size":
            events.extend(("reject-over-64k-before-parse",))
        elif s.case == "oversize":
            accepted = True; events.extend(("mutation-parse-before-size", "accept-oversize"))
        elif s.case == "malformed-key":
            events.append("reject-invalid-private-key-shape")
            if mutation == "rewrite-malformed":
                rewritten = True; events.append("mutation-rewrite-malformed")
        else:
            accepted = True; events.append("parse-valid-private-keys")
    return replace(s, terminal=True, read_accepted=accepted, rewritten=rewritten, events=tuple(events))


def steps(s: S, mutation: str) -> Iterable[tuple[str, S]]:
    if s.terminal: return
    if s.case in VALIDATION_CASES:
        yield "open inspect and validate the bounded no-follow identity state", _validation_step(s, mutation)
        return
    if s.case == "exclusive-preexisting":
        if not s.p1: yield "second exclusive writer races the existing winner", _race_step(s, 1, mutation)
        return
    if not s.p1: yield "identity creator one attempts exclusive publication", _race_step(s, 1, mutation)
    if not s.p2: yield "identity creator two attempts exclusive publication", _race_step(s, 2, mutation)


def fmt(s: S) -> str:
    return f"identity[{s.case}, owner={s.file_owner or '-'}, r=({s.r1 or '-'},{s.r2 or '-'}), errors={','.join(s.error_codes) or '-'}, accepted={s.read_accepted}]"


def first_publication_wins(s: S) -> bool:
    return not s.terminal or s.case not in {"exclusive-race", "exclusive-preexisting"} or (bool(s.file_owner) and "mutation-loser-overwrite" not in s.events)

def loser_error_preserves_eexist(s: S) -> bool:
    return not s.terminal or s.case not in {"exclusive-race", "exclusive-preexisting"} or (s.error_codes and all(c == "EEXIST" for c in s.error_codes))

def loser_never_overwrites(s: S) -> bool:
    return not s.terminal or s.case != "exclusive-preexisting" or s.file_owner == "winner"

def publication_order_is_durable(s: S) -> bool:
    if not s.terminal or s.case != "exclusive-race": return True
    need = ("temp-write-0600", "temp-fsync", "temp-close", "hard-link", "dir-fsync")
    pos = [s.events.index(x) if x in s.events else -1 for x in need]
    return all(x >= 0 for x in pos) and pos == sorted(pos)

def racers_converge(s: S) -> bool:
    return not s.terminal or s.case != "exclusive-race" or (s.r1 == s.r2 == s.file_owner and bool(s.file_owner))

def losers_reload_not_regenerate(s: S) -> bool:
    return not s.terminal or s.case != "exclusive-race" or not (s.r1.startswith("regenerated") or s.r2.startswith("regenerated"))

def oversize_rejected_before_parse(s: S) -> bool:
    return not s.terminal or s.case != "oversize" or (not s.read_accepted and "reject-over-64k-before-parse" in s.events)

def symlink_rejected_before_stat_read(s: S) -> bool:
    return not s.terminal or s.case != "symlink" or (not s.read_accepted and "reject-e-loop-no-follow" in s.events and "fstat" not in s.events)

def nonregular_rejected_by_fstat(s: S) -> bool:
    return not s.terminal or s.case != "directory" or (not s.read_accepted and "reject-not-regular" in s.events)

def malformed_identity_never_rewritten(s: S) -> bool:
    return not s.terminal or s.case != "malformed-key" or (not s.read_accepted and not s.rewritten)

SPECS = (
    ("exclusive publication always leaves exactly one winner", first_publication_wins),
    ("the losing exclusive writer preserves the EEXIST error code", loser_error_preserves_eexist),
    ("a losing writer never overwrites the existing winner", loser_never_overwrites),
    ("exclusive publication fsyncs the file before linking and the directory after linking", publication_order_is_durable),
    ("concurrent identity creators converge to the same identity keys", racers_converge),
    ("identity losers reload the winner rather than regenerating identity keys", losers_reload_not_regenerate),
    ("state above 64 KiB is rejected before parsing", oversize_rejected_before_parse),
    ("a symlink state path is rejected by O_NOFOLLOW before fstat or read", symlink_rejected_before_stat_read),
    ("a non regular state file is rejected by fstat before read", nonregular_rejected_by_fstat),
    ("malformed identity state fails closed and is never rewritten", malformed_identity_never_rewritten),
)


def _check(name, pred, mutation="none"):
    return bfs_check(model=MODEL if mutation == "none" else f"{MODEL}/{mutation}", invariant=name,
        initial=INITIAL, successors=lambda s: steps(s, mutation), holds=pred)


def run_checks(*, mutate: bool = False):
    if not mutate: return [(_check(n, p), fmt, "proved") for n, p in SPECS]
    variants = (
        ("loser-overwrites", "mutation deleting the winner before link loses first-writer-wins exclusivity", first_publication_wins),
        ("drop-eexist-code", "mutation losing the EEXIST code stops retry convergence", loser_error_preserves_eexist),
        ("loser-overwrites", "mutation overwriting a losing link destroys the winning identity", loser_never_overwrites),
        ("skip-fsync-order", "mutation reordering fsync admits a crash window around publication", publication_order_is_durable),
        ("diverge-racers", "mutation returning divergent identity keys splits one local member into two identities", racers_converge),
        ("loser-regenerates", "mutation regenerating after loss breaks identity convergence", losers_reload_not_regenerate),
        ("parse-before-size", "mutation parsing before the 64 KiB cap admits unbounded local state", oversize_rejected_before_parse),
        ("follow-symlink", "mutation following symlinks leaves the private state trust boundary", symlink_rejected_before_stat_read),
        ("skip-fstat", "mutation skipping fstat accepts non regular paths as identity state", nonregular_rejected_by_fstat),
        ("rewrite-malformed", "mutation rewriting malformed state hides corruption and destroys evidence", malformed_identity_never_rewritten),
    )
    return [(_check(inv, pred, mutation), fmt, "counterexample") for mutation, inv, pred in variants]
