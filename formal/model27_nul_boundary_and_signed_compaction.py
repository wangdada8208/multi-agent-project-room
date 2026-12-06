"""Model 27 — embedded-NUL HTTP boundary, signed ledger compaction, and revocation overflow.

Grounding (real code, Wave 82B on origin/main 5dd57e9):

- ``EmbeddedNulRejectionMiddleware`` rejects NUL bytes in the decoded path, raw
  or percent-encoded NUL in the query string, and JSON documents containing a
  decoded NUL before the application sees the request.  JSON scanning uses an
  explicit stack rather than recursive descent, buffered body chunks are
  replayed in order, and rejection responses still pass through the outer CORS
  and security-header middleware: ``backend/app/main.py``.
- ``appendLedger`` recomputes chain fields, serializes same-file appends, and
  when the chained length reaches the configured bound it verifies the current
  chain before replacing its prefix with a signed compaction base.  The base is
  signed with the seat wallet key supplied by ``startMember``; missing signer
  input, a signer mismatch, an invalid base signature, malformed lines, hash or
  link mismatches, and sequence gaps all fail verification and refuse
  compaction: ``workers/xmtp-member/src/ledger.ts`` and
  ``workers/xmtp-member/src/runtime/startMember.ts``.
- ``RevocationStore`` evicts exact entries only after its bound is reached and
  records the evicted conversation in a conservative overflow marker, falling
  back to a global marker when the overflow-index bound itself is reached.
  Revoked group senders force a fresh membership lookup before a revocation can
  be cleared.  ``GroupMemberCache`` keeps bounded insertion-ordered cache and
  invalidation indexes, deletes a group's cache entry when it is invalidated,
  and allocates invalidation epochs from a monotone global counter:
  ``workers/xmtp-member/src/revocations.ts`` and
  ``workers/xmtp-member/src/senderPolicy.ts``.

Finite scope: three compact machines avoid a Cartesian product of unrelated
state.  The HTTP machine covers one request at a time over five representative
inputs, a two-chunk JSON body, an iterative four-level JSON scan, one allowed
CORS origin, and one PostgreSQL text parameter.  The ledger machine uses a
max-3/keep-2 chain through sequence 6 and one bounded corruption at a time;
hashes are injective model tokens because collision resistance is outside the
finite scope.  The revocation machine covers two senders in two groups, two
exact-revocation slots, one overflow-conversation slot, one cache slot, one
invalidation slot, an overflow replay that completes before revalidation, and
synchronous post-invalidation refreshes.  A refresh that
remains in flight while enough independent invalidations evict its per-group
epoch marker is outside this finite scope; the proved boundary here is bounded
monotone epoch allocation plus synchronous cache invalidation.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

HttpMutation = Literal[
    "none",
    "transport-precheck-skipped",
    "json-precheck-skipped",
    "recursive-depth-capped",
    "rejection-continues-downstream",
    "rejection-drops-security-headers",
    "rejection-drops-cors-headers",
    "replay-drops-chunk",
]
LedgerMutation = Literal[
    "none",
    "missing-signer-compacts",
    "wrong-signer-base-accepted",
    "broken-chain-compacts",
    "overlimit-without-compaction",
    "base-discontinuity",
]
RevocationMutation = Literal[
    "none",
    "overflow-evicts-silently",
    "absent-rejoin-clears",
    "revalidate-skips-forced-refresh",
    "invalidate-keeps-cache",
    "epoch-recycled-on-invalidation",
    "cache-eviction-unbounded",
]

HTTP_MODEL = "http-embedded-nul-boundary"
LEDGER_MODEL = "signed-ledger-compaction"
REVOCATION_MODEL = "revocation-overflow-and-member-cache"


# ── HTTP embedded-NUL boundary ─────────────────────────────────────────────


def json_leaf(depth: int, has_nul: bool = False):
    return ("str", has_nul, depth, ())


def json_branch(depth: int, *children):
    return ("branch", False, depth, tuple(children))


JSON_WITH_DEEP_NUL = json_branch(
    0,
    json_leaf(1),
    json_branch(1, json_leaf(2), json_branch(2, json_leaf(3, True))),
)
JSON_CLEAN = json_branch(
    0,
    json_leaf(1),
    json_branch(1, json_leaf(2), json_branch(2, json_leaf(3))),
)
JSON_CHUNKS = ('{"profile":{"name":"wave', '","note":"ok"}}')
TRANSPORT_SCENARIOS = ("path-nul", "query-raw-nul", "query-encoded-nul")
JSON_SCENARIOS = ("json-deep-nul", "json-clean-chunked")
SCENARIOS = TRANSPORT_SCENARIOS + JSON_SCENARIOS


@dataclass(frozen=True)
class HttpNulState:
    phase: str
    scenario: str
    client_chunks: tuple[str, ...]
    buffered_chunks: tuple[str, ...]
    scan_stack: tuple
    scan_found_nul: bool
    scan_truncated: bool
    rejected: bool
    replay_index: int
    downstream_chunks: tuple[str, ...]
    downstream_entered: bool
    db_param_has_nul: bool
    response_status: int
    response_security_headers: bool
    response_cors_headers: bool
    response_sent: bool


HTTP_INITIAL = HttpNulState(
    phase="arrive",
    scenario="none",
    client_chunks=(),
    buffered_chunks=(),
    scan_stack=(),
    scan_found_nul=False,
    scan_truncated=False,
    rejected=False,
    replay_index=0,
    downstream_chunks=(),
    downstream_entered=False,
    db_param_has_nul=False,
    response_status=0,
    response_security_headers=False,
    response_cors_headers=False,
    response_sent=False,
)


def is_json_scenario(scenario: str) -> bool:
    return scenario in JSON_SCENARIOS


def transport_has_nul(scenario: str) -> bool:
    return scenario in TRANSPORT_SCENARIOS


def scenario_has_nul(scenario: str) -> bool:
    return scenario in TRANSPORT_SCENARIOS or scenario == "json-deep-nul"


def rejection_response(state: HttpNulState, mutation: HttpMutation) -> HttpNulState:
    return replace(
        state,
        phase="done",
        rejected=True,
        response_status=422,
        response_security_headers=mutation != "rejection-drops-security-headers",
        response_cors_headers=mutation != "rejection-drops-cors-headers",
        response_sent=True,
    )


def http_steps(state: HttpNulState, mutation: HttpMutation) -> Iterable[tuple[str, HttpNulState]]:
    if state.phase == "arrive":
        for scenario in SCENARIOS:
            chunks = JSON_CHUNKS if is_json_scenario(scenario) else ()
            yield f"HTTP request arrives with {scenario}", replace(
                state,
                phase="transport-precheck",
                scenario=scenario,
                client_chunks=chunks,
            )
        return

    if state.phase == "transport-precheck":
        if transport_has_nul(state.scenario) and mutation != "transport-precheck-skipped":
            if mutation == "rejection-continues-downstream":
                yield "mutation: NUL rejection is recorded but the request continues downstream", replace(
                    state,
                    phase="replay",
                    rejected=True,
                )
            else:
                yield "path/query NUL precheck short-circuits with 422", rejection_response(state, mutation)
        else:
            label = "path/query NUL precheck passes the transport boundary"
            if transport_has_nul(state.scenario):
                label = "mutation: path/query NUL precheck is skipped"
            yield label, replace(
                state,
                phase="read-body" if is_json_scenario(state.scenario) else "replay",
            )
        return

    if state.phase == "read-body":
        if len(state.buffered_chunks) < len(state.client_chunks):
            index = len(state.buffered_chunks)
            yield f"boundary buffers JSON body chunk {index + 1}", replace(
                state,
                buffered_chunks=state.buffered_chunks + (state.client_chunks[index],),
            )
            return
        if state.scenario == "json-deep-nul" and mutation != "json-precheck-skipped":
            yield "escaped-NUL prefilter parses the JSON document and starts an explicit-stack scan", replace(
                state,
                phase="scan-json",
                scan_stack=(JSON_WITH_DEEP_NUL,),
            )
        else:
            label = "JSON body needs no decoded-NUL scan"
            if state.scenario == "json-deep-nul":
                label = "mutation: escaped-NUL JSON precheck is skipped"
            yield label, replace(state, phase="decide")
        return

    if state.phase == "scan-json":
        stack = list(state.scan_stack)
        node = stack.pop()
        kind, has_nul, depth, children = node
        found = state.scan_found_nul or (kind == "str" and has_nul)
        truncated = state.scan_truncated
        if kind == "branch":
            if mutation == "recursive-depth-capped" and depth >= 2:
                truncated = True
                yield_action = "mutation: depth-capped recursive scanner truncates the nested JSON subtree"
            else:
                stack.extend(reversed(children))
                yield_action = f"iterative JSON scanner expands depth {depth} through its explicit stack"
        else:
            yield_action = "iterative JSON scanner inspects one decoded string node"
        yield yield_action, replace(
            state,
            phase="decide" if not stack else "scan-json",
            scan_stack=tuple(stack),
            scan_found_nul=found,
            scan_truncated=truncated,
        )
        return

    if state.phase == "decide":
        if state.scan_found_nul:
            if mutation == "rejection-continues-downstream":
                yield "mutation: JSON NUL rejection is recorded but the request continues downstream", replace(
                    state,
                    phase="replay",
                    rejected=True,
                )
            else:
                yield "decoded JSON NUL short-circuits with 422 before route parsing", rejection_response(state, mutation)
        else:
            yield "boundary admits the request and prepares an ordered body replay", replace(state, phase="replay")
        return

    if state.phase == "replay":
        if state.replay_index < len(state.client_chunks):
            index = state.replay_index
            if mutation == "replay-drops-chunk" and index == len(state.client_chunks) - 1:
                yield "mutation: replay drops the final buffered JSON body chunk", replace(
                    state,
                    replay_index=index + 1,
                )
            else:
                yield f"replay_receive returns buffered chunk {index + 1} in order", replace(
                    state,
                    replay_index=index + 1,
                    downstream_chunks=state.downstream_chunks + (state.client_chunks[index],),
                )
            return
        if not state.downstream_entered:
            yield "downstream route receives the replayed request body stream", replace(
                state,
                phase="downstream",
                downstream_entered=True,
            )
            return

    if state.phase == "downstream":
        yield "route binds one PostgreSQL text parameter from the admitted request", replace(
            state,
            phase="respond",
            db_param_has_nul=scenario_has_nul(state.scenario),
        )
        return

    if state.phase == "respond":
        yield "outer middleware sends the downstream response with CORS and security headers", replace(
            state,
            phase="done",
            response_status=200,
            response_security_headers=True,
            response_cors_headers=True,
            response_sent=True,
        )
        return


def nul_never_reaches_postgresql_text_parameters(state: HttpNulState) -> bool:
    return not state.db_param_has_nul


def rejected_requests_never_enter_downstream(state: HttpNulState) -> bool:
    return not (state.rejected and state.downstream_entered)


def embedded_nul_requests_that_complete_are_422(state: HttpNulState) -> bool:
    if not state.response_sent or not scenario_has_nul(state.scenario):
        return True
    return state.response_status == 422


def nul_rejections_preserve_cors_and_security_headers(state: HttpNulState) -> bool:
    if not state.response_sent or state.response_status != 422:
        return True
    return state.response_security_headers and state.response_cors_headers


def chunked_json_replay_is_ordered_and_complete(state: HttpNulState) -> bool:
    if state.downstream_chunks != state.client_chunks[: len(state.downstream_chunks)]:
        return False
    if (
        state.scenario == "json-clean-chunked"
        and state.response_sent
        and state.response_status == 200
    ):
        return state.downstream_chunks == state.client_chunks
    return True


def deep_json_scan_is_never_truncated(state: HttpNulState) -> bool:
    return not state.scan_truncated


def fmt_http(state: HttpNulState) -> str:
    return (
        f"phase={state.phase}, scenario={state.scenario}, scanFound={state.scan_found_nul}, "
        f"scanTruncated={state.scan_truncated}, rejected={state.rejected}, replay={state.replay_index}/"
        f"{len(state.client_chunks)}, downstreamChunks={len(state.downstream_chunks)}, "
        f"dbNul={state.db_param_has_nul}, status={state.response_status}, "
        f"security={state.response_security_headers}, cors={state.response_cors_headers}"
    )


def _http_check(invariant: str, predicate, mutation: HttpMutation = "none"):
    return bfs_check(
        model=HTTP_MODEL if mutation == "none" else f"{HTTP_MODEL}/{mutation}",
        invariant=invariant,
        initial=(HTTP_INITIAL,),
        successors=lambda state: http_steps(state, mutation),
        holds=predicate,
    )


# ── Signed tamper-evident ledger compaction ────────────────────────────────


LEDGER_MAX_ENTRIES = 3
LEDGER_KEEP_ENTRIES = 2
LEDGER_MAX_SEQ = 6
LEDGER_GENESIS_HASH = "h0:0"


@dataclass(frozen=True)
class LedgerEntry:
    seq: int
    prev: str
    digest: str
    body: int


@dataclass(frozen=True)
class LedgerCompactionState:
    entries: tuple[LedgerEntry, ...]
    base_seq: int
    base_hash: str
    base_signer: str
    base_signature_valid: bool
    next_seq: int
    corruption: str
    compactions: int
    unauthenticated_compactions: int
    unverified_compactions: int
    discontinuous_compactions: int


LEDGER_INITIAL = LedgerCompactionState(
    entries=(),
    base_seq=0,
    base_hash=LEDGER_GENESIS_HASH,
    base_signer="none",
    base_signature_valid=False,
    next_seq=1,
    corruption="none",
    compactions=0,
    unauthenticated_compactions=0,
    unverified_compactions=0,
    discontinuous_compactions=0,
)


def model_entry_digest(seq: int, body: int) -> str:
    return f"h{seq}:{body}"


def ledger_head(entries: tuple[LedgerEntry, ...], base_seq: int, base_hash: str) -> tuple[int, str]:
    if not entries:
        return base_seq, base_hash
    return entries[-1].seq, entries[-1].digest


def ledger_verify(state: LedgerCompactionState) -> bool:
    if state.base_seq and (state.base_signer != "seat" or not state.base_signature_valid):
        return False
    prev_seq = state.base_seq
    prev_hash = state.base_hash
    for entry in state.entries:
        if entry.seq != prev_seq + 1:
            return False
        if entry.prev != prev_hash:
            return False
        if entry.digest != model_entry_digest(entry.seq, entry.body):
            return False
        prev_seq = entry.seq
        prev_hash = entry.digest
    return True


def replace_entry(entries: tuple[LedgerEntry, ...], index: int, entry: LedgerEntry) -> tuple[LedgerEntry, ...]:
    items = list(entries)
    items[index] = entry
    return tuple(items)


def compacted_prefix(state: LedgerCompactionState, mutation: LedgerMutation):
    retained = state.entries[-LEDGER_KEEP_ENTRIES:]
    dropped = state.entries[len(state.entries) - LEDGER_KEEP_ENTRIES - 1]
    if mutation == "base-discontinuity":
        base_seq, base_hash = ledger_head(state.entries, state.base_seq, state.base_hash)
    else:
        base_seq, base_hash = dropped.seq, dropped.digest
    return retained, dropped, base_seq, base_hash


def append_ledger_entry(
    state: LedgerCompactionState,
    key: str,
    mutation: LedgerMutation,
) -> tuple[str, LedgerCompactionState]:
    entries = state.entries
    base_seq = state.base_seq
    base_hash = state.base_hash
    base_signer = state.base_signer
    base_signature_valid = state.base_signature_valid
    compactions = state.compactions
    unauthenticated = state.unauthenticated_compactions
    unverified = state.unverified_compactions
    discontinuous = state.discontinuous_compactions
    needs_compaction = len(entries) + 1 > LEDGER_MAX_ENTRIES
    action = "append chained ledger entry"

    if needs_compaction:
        if key == "missing" and mutation != "missing-signer-compacts":
            return "append refuses compaction because the seat signer is missing", state
        verified = ledger_verify(state)
        accepts_wrong_base = mutation == "wrong-signer-base-accepted" and state.corruption == "base-signer"
        if not verified and mutation != "broken-chain-compacts" and not accepts_wrong_base:
            return "append refuses compaction because the existing chain and base do not verify", state
        if mutation == "overlimit-without-compaction":
            action = "mutation: append crosses the ledger bound without compaction"
        else:
            retained, dropped, next_base_seq, next_base_hash = compacted_prefix(state, mutation)
            entries = retained
            base_seq = next_base_seq
            base_hash = next_base_hash
            base_signer = "seat" if key == "seat" else "none"
            base_signature_valid = key == "seat"
            compactions += 1
            if key != "seat" or accepts_wrong_base:
                unauthenticated = 1
            if not verified:
                unverified = 1
            if mutation == "base-discontinuity" or base_seq != dropped.seq or base_hash != dropped.digest:
                discontinuous = 1
            if key == "seat" and verified and mutation != "base-discontinuity":
                action = "verify chain and base, sign the dropped-prefix base with this seat key, compact, then append"
            elif key == "seat":
                action = "mutation: accept untrusted chain or base evidence, then compact and append"
            else:
                action = "mutation: compact without the seat signer before append"

    _prev_seq, prev_hash = ledger_head(entries, base_seq, base_hash)
    seq = state.next_seq
    entry = LedgerEntry(seq=seq, prev=prev_hash, digest=model_entry_digest(seq, 0), body=0)
    return action, replace(
        state,
        entries=entries + (entry,),
        base_seq=base_seq,
        base_hash=base_hash,
        base_signer=base_signer,
        base_signature_valid=base_signature_valid,
        next_seq=seq + 1,
        compactions=compactions,
        unauthenticated_compactions=unauthenticated,
        unverified_compactions=unverified,
        discontinuous_compactions=discontinuous,
    )


def ledger_steps(state: LedgerCompactionState, mutation: LedgerMutation) -> Iterable[tuple[str, LedgerCompactionState]]:
    if state.corruption == "none":
        if state.entries:
            index = len(state.entries) - 1
            entry = state.entries[index]
            forged = replace(entry, body=1)
            yield "storage adversary rewrites entry content without recomputing its hash", replace(
                state,
                entries=replace_entry(state.entries, index, forged),
                corruption="entry-hash",
            )
            broken = replace(entry, prev="corrupted-prev")
            yield "storage adversary breaks a previous-hash link", replace(
                state,
                entries=replace_entry(state.entries, index, broken),
                corruption="prev-link",
            )
        if state.base_seq:
            yield "storage adversary replaces the compaction-base signer", replace(
                state,
                base_signer="other",
                corruption="base-signer",
            )
            yield "storage adversary corrupts the compaction-base signature", replace(
                state,
                base_signature_valid=False,
                corruption="base-signature",
            )

    if state.next_seq <= LEDGER_MAX_SEQ:
        needs_compaction = len(state.entries) + 1 > LEDGER_MAX_ENTRIES
        keys = ("seat", "missing") if needs_compaction else ("seat",)
        for key in keys:
            yield append_ledger_entry(state, key, mutation)


def chained_entries_stay_within_the_compaction_bound(state: LedgerCompactionState) -> bool:
    return len(state.entries) <= LEDGER_MAX_ENTRIES


def corruption_free_files_verify_as_one_continuous_chain(state: LedgerCompactionState) -> bool:
    if state.corruption != "none":
        return True
    return ledger_verify(state)


def compaction_never_uses_a_missing_or_wrong_seat_signer(state: LedgerCompactionState) -> bool:
    return state.unauthenticated_compactions == 0


def compaction_never_accepts_an_unverified_chain(state: LedgerCompactionState) -> bool:
    return state.unverified_compactions == 0


def compaction_base_preserves_prefix_continuity(state: LedgerCompactionState) -> bool:
    return state.discontinuous_compactions == 0


def fmt_ledger(state: LedgerCompactionState) -> str:
    entries = ",".join(str(entry.seq) for entry in state.entries) or "none"
    return (
        f"entries={entries}, base=(seq={state.base_seq}, signer={state.base_signer}, valid={state.base_signature_valid}), "
        f"nextSeq={state.next_seq}, corruption={state.corruption}, "
        f"compactions={state.compactions}, unauthCompact={state.unauthenticated_compactions}, "
        f"unverifiedCompact={state.unverified_compactions}, discontinuous={state.discontinuous_compactions}"
    )


def _ledger_check(invariant: str, predicate, mutation: LedgerMutation = "none"):
    return bfs_check(
        model=LEDGER_MODEL if mutation == "none" else f"{LEDGER_MODEL}/{mutation}",
        invariant=invariant,
        initial=(LEDGER_INITIAL,),
        successors=lambda state: ledger_steps(state, mutation),
        holds=predicate,
    )


# ── Conservative revocation overflow and bounded member cache ──────────────


REV_GROUPS = ("g1", "g2")
REV_KEYS = ("alice@g1", "alice@g2", "bob@g1")
REV_MAX_EXACT = 1
REV_MAX_OVERFLOW_CONVERSATIONS = 1
CACHE_MAX_GROUPS = 1
INVALIDATION_MAX_GROUPS = 1
EPOCH_CAP = 3


@dataclass(frozen=True)
class RevocationCacheState:
    exact: tuple[str, ...]
    overflow_conversations: tuple[str, ...]
    overflow_all: bool
    ever_revoked: frozenset[str]
    cleared: frozenset[str]
    unproven_clears: frozenset[str]
    forced_refreshes: frozenset[str]
    next_add: int
    cache: tuple[tuple[str, tuple[str, ...], int], ...]
    invalidations: tuple[tuple[str, int], ...]
    next_epoch: int
    max_epoch: int
    epoch_reused: bool


REVOCATION_INITIAL = RevocationCacheState(
    exact=(),
    overflow_conversations=(),
    overflow_all=False,
    ever_revoked=frozenset(),
    cleared=frozenset(),
    unproven_clears=frozenset(),
    forced_refreshes=frozenset(),
    next_add=0,
    cache=(),
    invalidations=(),
    next_epoch=0,
    max_epoch=0,
    epoch_reused=False,
)


def key_group(key: str) -> str:
    return key.split("@", 1)[1]


def revocation_has(state: RevocationCacheState, key: str) -> bool:
    return (
        state.overflow_all
        or key_group(key) in state.overflow_conversations
        or key in state.exact
    )


def cache_epoch(state: RevocationCacheState, group: str) -> int:
    for name, epoch in state.invalidations:
        if name == group:
            return epoch
    return 0


def without_cache_group(cache: tuple[tuple[str, tuple[str, ...], int], ...], group: str):
    return tuple(item for item in cache if item[0] != group)


def add_revocation(state: RevocationCacheState, mutation: RevocationMutation) -> tuple[str, RevocationCacheState]:
    key = REV_KEYS[state.next_add]
    exact = list(state.exact)
    overflow = list(state.overflow_conversations)
    overflow_all = state.overflow_all
    if key not in exact:
        while len(exact) >= REV_MAX_EXACT:
            evicted = exact.pop(0)
            conversation = key_group(evicted)
            if mutation != "overflow-evicts-silently" and not overflow_all and conversation not in overflow:
                if len(overflow) >= REV_MAX_OVERFLOW_CONVERSATIONS:
                    overflow_all = True
                    overflow = []
                else:
                    overflow.append(conversation)
        exact.append(key)
    return f"persist revocation for {key} within the bounded exact store", replace(
        state,
        exact=tuple(exact),
        overflow_conversations=tuple(overflow),
        overflow_all=overflow_all,
        ever_revoked=state.ever_revoked | {key},
        next_add=state.next_add + 1,
    )


def revocation_steps(state: RevocationCacheState, mutation: RevocationMutation) -> Iterable[tuple[str, RevocationCacheState]]:
    if state.next_add < len(REV_KEYS):
        yield add_revocation(state, mutation)
        return

    for key in sorted(state.ever_revoked):
        if key in state.cleared:
            continue
        for proof in ("fresh-present", "fresh-absent", "stale-present"):
            if proof == "stale-present" and mutation != "revalidate-skips-forced-refresh":
                continue
            was_revoked = revocation_has(state, key)
            forced = set(state.forced_refreshes)
            if was_revoked and mutation != "revalidate-skips-forced-refresh":
                forced.add(key)
            exact = list(state.exact)
            cleared = set(state.cleared)
            unproven = set(state.unproven_clears)
            accepts = proof == "fresh-present"
            if proof == "fresh-absent" and mutation == "absent-rejoin-clears":
                accepts = True
                unproven.add(key)
            if proof == "stale-present" and mutation == "revalidate-skips-forced-refresh":
                accepts = True
                unproven.add(key)
            if accepts:
                cleared.add(key)
                if key in exact:
                    exact.remove(key)
                label = f"{proof} revalidation clears {key} only after a forced fresh membership proof"
                if proof != "fresh-present":
                    label = f"mutation: {proof} revalidation clears {key} without a fresh present proof"
            else:
                label = f"{proof} revalidation keeps {key} revoked"
            yield label, replace(
                state,
                exact=tuple(exact),
                cleared=frozenset(cleared),
                unproven_clears=frozenset(unproven),
                forced_refreshes=frozenset(forced),
            )

    for group in REV_GROUPS:
        members = ("alice",)
        epoch = cache_epoch(state, group)
        cache = [item for item in state.cache if item[0] != group]
        cache.append((group, members, epoch))
        if mutation != "cache-eviction-unbounded":
            while len(cache) > CACHE_MAX_GROUPS:
                cache.pop(0)
        yield f"refresh group member cache for {group}", replace(
            state,
            cache=tuple(cache),
        )

        if state.next_epoch < EPOCH_CAP:
            if mutation == "epoch-recycled-on-invalidation":
                new_epoch = state.next_epoch
            else:
                new_epoch = state.next_epoch + 1
            invalidations = [(name, value) for name, value in state.invalidations if name != group]
            invalidations.append((group, new_epoch))
            while len(invalidations) > INVALIDATION_MAX_GROUPS:
                invalidations.pop(0)
            cache_after_invalidation = state.cache if mutation == "invalidate-keeps-cache" else without_cache_group(state.cache, group)
            epoch_reused = state.epoch_reused or new_epoch <= state.max_epoch
            yield f"invalidate {group} and allocate global member-cache epoch {new_epoch}", replace(
                state,
                cache=cache_after_invalidation,
                invalidations=tuple(invalidations),
                next_epoch=new_epoch,
                max_epoch=max(state.max_epoch, new_epoch),
                epoch_reused=epoch_reused,
            )


def evicted_revocations_never_look_unrevoked_without_fresh_rejoin(state: RevocationCacheState) -> bool:
    for key in state.ever_revoked - state.cleared:
        if not revocation_has(state, key):
            return False
    return True


def revocation_clearing_never_uses_absent_or_stale_membership_proof(state: RevocationCacheState) -> bool:
    return not state.unproven_clears


def every_cleared_revocation_was_refreshed_first(state: RevocationCacheState) -> bool:
    return state.cleared <= state.forced_refreshes


def revocation_and_cache_indexes_stay_bounded(state: RevocationCacheState) -> bool:
    return (
        len(state.exact) <= REV_MAX_EXACT
        and len(state.overflow_conversations) <= REV_MAX_OVERFLOW_CONVERSATIONS
        and len(state.cache) <= CACHE_MAX_GROUPS
        and len(state.invalidations) <= INVALIDATION_MAX_GROUPS
    )


def group_member_cache_epochs_are_strictly_monotone(state: RevocationCacheState) -> bool:
    return not state.epoch_reused and state.next_epoch == state.max_epoch


def invalidated_group_cache_entries_cannot_be_stale(state: RevocationCacheState) -> bool:
    for group, _members, write_epoch in state.cache:
        if cache_epoch(state, group) > write_epoch:
            return False
    return True


def fmt_revocation(state: RevocationCacheState) -> str:
    return (
        f"exact={list(state.exact)}, overflow={list(state.overflow_conversations)}, overflowAll={state.overflow_all}, "
        f"cleared={sorted(state.cleared)}, unproven={sorted(state.unproven_clears)}, cache={len(state.cache)}, "
        f"invalidations={list(state.invalidations)}, epoch={state.next_epoch}, epochReused={state.epoch_reused}"
    )


def _revocation_check(invariant: str, predicate, mutation: RevocationMutation = "none"):
    return bfs_check(
        model=REVOCATION_MODEL if mutation == "none" else f"{REVOCATION_MODEL}/{mutation}",
        invariant=invariant,
        initial=(REVOCATION_INITIAL,),
        successors=lambda state: revocation_steps(state, mutation),
        holds=predicate,
    )


# ── Harness registration ───────────────────────────────────────────────────


HTTP_SPECS = (
    ("embedded NUL never reaches a PostgreSQL text parameter", nul_never_reaches_postgresql_text_parameters),
    ("a rejected embedded-NUL request never enters the downstream route", rejected_requests_never_enter_downstream),
    ("every completed embedded-NUL request is a 422 rejection", embedded_nul_requests_that_complete_are_422),
    ("embedded-NUL 422 responses preserve CORS and security headers", nul_rejections_preserve_cors_and_security_headers),
    ("valid chunked JSON replay is ordered and complete", chunked_json_replay_is_ordered_and_complete),
    ("the iterative deep-JSON scan is never truncated", deep_json_scan_is_never_truncated),
)

LEDGER_SPECS = (
    ("chained ledger entries stay within the compaction bound", chained_entries_stay_within_the_compaction_bound),
    ("corruption-free ledger files verify as one continuous chain", corruption_free_files_verify_as_one_continuous_chain),
    ("compaction never uses a missing or wrong seat signer", compaction_never_uses_a_missing_or_wrong_seat_signer),
    ("compaction never accepts an unverified chain", compaction_never_accepts_an_unverified_chain),
    ("a compaction base preserves prefix continuity", compaction_base_preserves_prefix_continuity),
)

REVOCATION_SPECS = (
    ("evicted revocations never look unrevoked without fresh rejoin proof", evicted_revocations_never_look_unrevoked_without_fresh_rejoin),
    ("revocation clearing never uses absent or stale membership proof", revocation_clearing_never_uses_absent_or_stale_membership_proof),
    ("every cleared revocation was force-refreshed first", every_cleared_revocation_was_refreshed_first),
    ("revocation overflow, member cache, and invalidation indexes stay bounded", revocation_and_cache_indexes_stay_bounded),
    ("group member cache epochs are strictly monotone", group_member_cache_epochs_are_strictly_monotone),
    ("an invalidated group cannot retain a stale cache entry", invalidated_group_cache_entries_cannot_be_stale),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [
            (_http_check(name, predicate), fmt_http, "proved")
            for name, predicate in HTTP_SPECS
        ]
        checks.extend(
            (_ledger_check(name, predicate), fmt_ledger, "proved")
            for name, predicate in LEDGER_SPECS
        )
        checks.extend(
            (_revocation_check(name, predicate), fmt_revocation, "proved")
            for name, predicate in REVOCATION_SPECS
        )
        return checks

    http_variants = (
        (
            "transport-precheck-skipped",
            "mutation skipping the path/query NUL precheck lets NUL reach PostgreSQL",
            nul_never_reaches_postgresql_text_parameters,
        ),
        (
            "json-precheck-skipped",
            "mutation skipping the escaped-NUL JSON precheck lets NUL reach PostgreSQL",
            nul_never_reaches_postgresql_text_parameters,
        ),
        (
            "recursive-depth-capped",
            "mutation truncating deep JSON scanning leaves the nested NUL unscanned",
            deep_json_scan_is_never_truncated,
        ),
        (
            "rejection-continues-downstream",
            "mutation continuing after a NUL rejection enters the downstream route",
            rejected_requests_never_enter_downstream,
        ),
        (
            "rejection-drops-security-headers",
            "mutation dropping security headers leaves a NUL 422 without the baseline protections",
            nul_rejections_preserve_cors_and_security_headers,
        ),
        (
            "rejection-drops-cors-headers",
            "mutation dropping CORS headers leaves a NUL 422 without the cors protection",
            nul_rejections_preserve_cors_and_security_headers,
        ),
        (
            "replay-drops-chunk",
            "mutation dropping a replay chunk completes a valid request with an incomplete body",
            chunked_json_replay_is_ordered_and_complete,
        ),
    )
    ledger_variants = (
        (
            "missing-signer-compacts",
            "mutation compacting without the seat signer creates an unauthenticated base",
            compaction_never_uses_a_missing_or_wrong_seat_signer,
        ),
        (
            "wrong-signer-base-accepted",
            "mutation accepting a wrong-signed base compacts untrusted signer evidence",
            compaction_never_uses_a_missing_or_wrong_seat_signer,
        ),
        (
            "broken-chain-compacts",
            "mutation compacting an unverified chain hides the corruption boundary",
            compaction_never_accepts_an_unverified_chain,
        ),
        (
            "overlimit-without-compaction",
            "mutation appending over the bound leaves an uncompacted ledger",
            chained_entries_stay_within_the_compaction_bound,
        ),
        (
            "base-discontinuity",
            "mutation anchoring the wrong compaction boundary breaks prefix continuity",
            compaction_base_preserves_prefix_continuity,
        ),
    )
    revocation_variants = (
        (
            "overflow-evicts-silently",
            "mutation silently evicting an exact revocation makes it look unrevoked",
            evicted_revocations_never_look_unrevoked_without_fresh_rejoin,
        ),
        (
            "absent-rejoin-clears",
            "mutation accepting an absent rejoin proof clears a revocation unsafely",
            revocation_clearing_never_uses_absent_or_stale_membership_proof,
        ),
        (
            "revalidate-skips-forced-refresh",
            "mutation trusting stale membership clears a revocation without a forced refresh",
            every_cleared_revocation_was_refreshed_first,
        ),
        (
            "invalidate-keeps-cache",
            "mutation keeping cache across invalidation leaves a stale group entry",
            invalidated_group_cache_entries_cannot_be_stale,
        ),
        (
            "epoch-recycled-on-invalidation",
            "mutation recycling an invalidation epoch breaks monotone global generations",
            group_member_cache_epochs_are_strictly_monotone,
        ),
        (
            "cache-eviction-unbounded",
            "mutation disabling cold-group eviction grows the member cache past its bound",
            revocation_and_cache_indexes_stay_bounded,
        ),
    )

    checks = []
    for mutation, invariant, predicate in http_variants:
        checks.append((_http_check(invariant, predicate, mutation), fmt_http, "counterexample"))
    for mutation, invariant, predicate in ledger_variants:
        checks.append((_ledger_check(invariant, predicate, mutation), fmt_ledger, "counterexample"))
    for mutation, invariant, predicate in revocation_variants:
        checks.append((_revocation_check(invariant, predicate, mutation), fmt_revocation, "counterexample"))
    return checks
