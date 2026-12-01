"""Model 8 — multi-assistant workstream heartbeat folding, privacy and display bounds.

Grounding (current real code):
- The worker reporter drops a same-fingerprint heartbeat inside a 12 second
  same-phase window, advances per-seat sequence numbers only for accepted work,
  and serializes only the fixed heartbeat body:
  workers/xmtp-member/src/helper/workstreamHeartbeatReporter.ts:216-264 and
  workers/xmtp-member/src/workstreamHeartbeat.ts:220-287.
- The Hub fingerprint excludes epoch/seq, folds a newer consecutive matching
  heartbeat into ``collapsed_heartbeats``, treats exact retries as duplicates,
  and rejects stale/conflicting ordering:
  backend/app/activity/workstream.py:337-402 and 663-702.
- Heartbeat records are ephemeral.  After their TTL the read path falls back to
  the base work-state lane, whose own expired rows read as idle:
  backend/app/activity/workstream.py:328-334, 604-660 and 765-809.
- Artifact labels are fixed category copy, unknown event keys are dropped at
  the worker boundary, task titles are always null, and the frontend parser
  rejects secret-like text/non-null titles:
  workers/xmtp-member/src/workstreamHeartbeat.ts:153-218,
  backend/app/activity/workstream.py:152-223 and 825-845, and
  frontend/src/lib/domain/assistantWorkstream.ts:80-240.
- The rhythm strip filters idle lanes and renders at most three lane cards,
  with the remainder represented by one overflow button:
  frontend/src/components/room/AssistantWorkstream.tsx:11-67.

Finite scope: one seat lane with two semantic heartbeat fingerprints, at most
four accepted sequence numbers, one exact transport retry, asynchronous network
reordering, the same-phase window boundary, and one TTL expiry boundary.  The
privacy model uses boolean labels for secret/plaintext carriage rather than
modeling strings.  The display model enumerates zero to five active lanes and
zero to two idle lanes; five active lanes are enough to exceed the three-card
screen bound.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable

from modelcheck import bfs_check

MAX_ACCEPTED = 4
MAX_VISIBLE_LANES = 3

Post = tuple[int, str, str]  # sequence, semantic fingerprint, public work state
BackendRecord = tuple[int, str, str, int]  # sequence, fingerprint, work state, collapsed count


@dataclass(frozen=True)
class LaneState:
    phase: int  # 0 inside same-phase window, 1 after the window, 2 after TTL expiry
    latest_seq: int
    last_fingerprint: str | None
    network: tuple[Post, ...]
    delivered: tuple[Post, ...]
    backend: BackendRecord | None
    duplicate_retry_inflight: bool
    duplicate_retry_used: bool
    dedupe_error: bool
    folding_error: bool
    ordering_error: bool
    expiry_error: bool


LANE_INITIAL = LaneState(
    phase=0,
    latest_seq=0,
    last_fingerprint=None,
    network=(),
    delivered=(),
    backend=None,
    duplicate_retry_inflight=False,
    duplicate_retry_used=False,
    dedupe_error=False,
    folding_error=False,
    ordering_error=False,
    expiry_error=False,
)


def fingerprint_for(choice: str) -> tuple[str, str]:
    if choice == "same":
        return "fp-editing", "working"
    return "fp-blocked", "blocked"


def lane_successors(state: LaneState, *, mutate: bool = False) -> Iterable[tuple[str, LaneState]]:
    # The same-phase window and the TTL clock are monotone phase boundaries.
    if state.phase == 0:
        yield "12 second same-phase window closes", replace(state, phase=1)
    if state.phase < 2:
        yield "15 minute heartbeat TTL expires", replace(
            state,
            phase=2,
            expiry_error=state.expiry_error or (mutate and state.backend is not None),
        )

    # Worker-side acceptance.  A repeated same fingerprint inside the window
    # is folded before it can become a POST.  Crossing the window deliberately
    # allows a refresh so the Hub can aggregate it instead of hiding progress.
    if state.latest_seq < MAX_ACCEPTED and state.phase < 2:
        for choice in ("same", "different"):
            fingerprint, work_state = fingerprint_for(choice)
            same_window_repeat = (
                state.phase == 0
                and state.last_fingerprint == fingerprint
            )
            if same_window_repeat and not mutate:
                yield "same-phase heartbeat is deduplicated by the worker before any POST", replace(
                    state,
                    last_fingerprint=fingerprint,
                )
                continue
            seq = state.latest_seq + 1
            post = (seq, fingerprint, work_state)
            yield f"worker accepts {fingerprint} as seq{seq} and starts one whitelisted POST", replace(
                state,
                latest_seq=seq,
                last_fingerprint=fingerprint,
                network=state.network + (post,),
                dedupe_error=state.dedupe_error or same_window_repeat,
            )

    # A reliable transport retry may repeat the newest exact body.  It must be
    # idempotent at the Hub because it carries the same epoch/seq pair.
    newest = state.delivered[-1] if state.delivered else None
    if (
        newest is not None
        and not state.duplicate_retry_inflight
        and not state.duplicate_retry_used
        and state.phase < 2
    ):
        yield "transport retries the newest exact heartbeat once", replace(
            state,
            network=state.network + (newest,),
            duplicate_retry_inflight=True,
            duplicate_retry_used=True,
        )

    # The network may reorder distinct posts.  The Hub merge is the modeled
    # atomic compare-and-fold operation for one seat lane.
    for index, post in enumerate(state.network):
        seq, fingerprint, work_state = post
        network = state.network[:index] + state.network[index + 1:]
        duplicate_retry_inflight = False if state.duplicate_retry_inflight and post == newest else state.duplicate_retry_inflight
        folding_error = state.folding_error
        ordering_error = state.ordering_error
        backend = state.backend
        if mutate:
            # Mutation target: arrival order wins, retries are not idempotent,
            # and semantic folding is removed.
            if backend is not None:
                if seq < backend[0]:
                    ordering_error = True
                elif seq == backend[0]:
                    folding_error = True
                elif fingerprint == backend[1]:
                    folding_error = True
            backend = (seq, fingerprint, work_state, 1)
            action = "mutation: Hub accepts heartbeat in arrival order without compare-and-fold"
        else:
            if backend is None or seq > backend[0]:
                collapsed = backend[3] + 1 if backend is not None and backend[1] == fingerprint else 1
                backend = (seq, fingerprint, work_state, collapsed)
                action = "Hub compare-and-fold accepts the newer heartbeat"
            elif seq == backend[0] and fingerprint == backend[1]:
                action = "Hub treats the exact retry as an idempotent duplicate"
            else:
                action = "Hub rejects the stale or conflicting heartbeat without overwriting the newer lane"
        yield action, replace(
            state,
            network=network,
            delivered=state.delivered + (post,),
            backend=backend,
            duplicate_retry_inflight=duplicate_retry_inflight,
            folding_error=folding_error,
            ordering_error=ordering_error,
            expiry_error=state.expiry_error,
        )


def live_backend(state: LaneState) -> BackendRecord | None:
    if state.phase == 2:
        return None
    return state.backend


def folding_and_dedupe_boundary(state: LaneState) -> bool:
    return not state.dedupe_error and not state.folding_error


def ordering_boundary(state: LaneState) -> bool:
    return not state.ordering_error


def expired_state_decays_to_idle(state: LaneState) -> bool:
    if state.phase != 2:
        return True
    return live_backend(state) is None and not state.expiry_error


def fmt_lane(state: LaneState) -> str:
    return (
        f"phase={state.phase}, latestSeq={state.latest_seq}, lastFingerprint={state.last_fingerprint}, "
        f"network={state.network}, delivered={state.delivered}, backend={state.backend}, "
        f"dedupeError={state.dedupe_error}, foldingError={state.folding_error}, orderingError={state.ordering_error}, "
        f"expiryError={state.expiry_error}"
    )


# ---------------------------------------------------------------------------
# Zero-plaintext heartbeat dataflow
# ---------------------------------------------------------------------------

PrivacyState = tuple[
    str,   # idle/input/post/hub/feed/ui pipeline stage
    bool,  # untrusted event carried plaintext or secret-shaped input
    bool,  # POST body carries plaintext/secret or an unwhitelisted body key
    bool,  # Hub accepted plaintext/secret
    bool,  # Hub emitted a non-null active task title
    bool,  # frontend displayed secret-like metadata
]

PRIVACY_INITIAL: PrivacyState = ("idle", False, False, False, False, False)


def privacy_successors(state: PrivacyState, *, mutate: bool = False) -> Iterable[tuple[str, PrivacyState]]:
    stage, untrusted, post_bad, hub_bad, task_title, ui_bad = state
    if stage == "idle":
        yield "untrusted worker event carries a secret-shaped filename and free-text message", (
            "input", True, post_bad, hub_bad, task_title, ui_bad,
        )
        return
    if stage == "input":
        if mutate:
            yield "mutation: worker forwards the raw artifact label and message key", (
                "post", untrusted, True, hub_bad, task_title, ui_bad,
            )
        else:
            yield "worker drops unknown keys and replaces artifact labels with fixed category copy", (
                "post", untrusted, False, hub_bad, task_title, ui_bad,
            )
        return
    if stage == "post":
        if mutate and post_bad:
            yield "mutation: Hub schema accepts the unwhitelisted secret-carrying body", (
                "hub", untrusted, post_bad, True, task_title, ui_bad,
            )
        else:
            yield "Hub strict schema and secret-text validators reject poison before storage", (
                "hub", untrusted, post_bad, False, task_title, ui_bad,
            )
        return
    if stage == "hub":
        if mutate:
            yield "mutation: Hub copies the A2A task query into active_task.title", (
                "feed", untrusted, post_bad, hub_bad, True, ui_bad,
            )
        else:
            yield "Hub emits active_task.title=null because no safe title column exists", (
                "feed", untrusted, post_bad, hub_bad, False, ui_bad,
            )
        return
    if stage == "feed":
        if mutate and (hub_bad or task_title):
            yield "mutation: frontend displays the poisoned metadata row", (
                "ui", untrusted, post_bad, hub_bad, task_title, True,
            )
        else:
            yield "frontend parser rejects secret-like text and non-null task titles", (
                "ui", untrusted, post_bad, hub_bad, task_title, False,
            )


def heartbeat_posts_and_hub_carry_no_plaintext_or_secret(state: PrivacyState) -> bool:
    return not state[2] and not state[3]


def workstream_frontend_never_displays_task_or_secret_text(state: PrivacyState) -> bool:
    return not state[4] and not state[5]


def fmt_privacy(state: PrivacyState) -> str:
    names = ("stage", "untrustedInput", "postBad", "hubBad", "taskTitle", "uiBad")
    return "{" + ", ".join(f"{name}={value}" for name, value in zip(names, state)) + "}"


# ---------------------------------------------------------------------------
# Bounded room rhythm-strip projection
# ---------------------------------------------------------------------------

DisplayState = tuple[
    str,       # phase: choose-active/choose-idle/projected
    int,       # active non-idle lane count
    int,       # idle lane count
    int,       # rendered lane cards
    int,       # hidden active count represented by the overflow button
]

DISPLAY_INITIAL: DisplayState = ("choose-active", 0, 0, 0, 0)


def display_successors(state: DisplayState, *, mutate: bool = False) -> Iterable[tuple[str, DisplayState]]:
    phase, active, idle, rendered, hidden = state
    if phase == "choose-active":
        for count in range(6):
            yield f"room has {count} active non-idle assistant lanes", (
                "choose-idle", count, idle, rendered, hidden,
            )
        return
    if phase == "choose-idle":
        for count in range(3):
            yield f"room also has {count} idle assistant lanes hidden from the rhythm strip", (
                "project", active, count, rendered, hidden,
            )
        return
    if mutate:
        next_rendered = active
        next_hidden = 0
        action = "mutation: rhythm strip removes MAX_VISIBLE_LANES slicing"
    else:
        next_rendered = min(active, MAX_VISIBLE_LANES)
        next_hidden = max(0, active - MAX_VISIBLE_LANES)
        action = "rhythm strip filters idle lanes, renders at most three cards, and aggregates the rest"
    yield action, ("projected", active, idle, next_rendered, next_hidden)


def room_display_is_bounded_and_lossless(state: DisplayState) -> bool:
    phase, active, _idle, rendered, hidden = state
    if phase != "projected":
        return True
    return rendered <= MAX_VISIBLE_LANES and rendered + hidden == active


def fmt_display(state: DisplayState) -> str:
    phase, active, idle, rendered, hidden = state
    return f"phase={phase}, active={active}, idle={idle}, renderedCards={rendered}, hidden={hidden}"


def run_checks(*, mutate: bool = False):
    checks = []
    lane_specs = [
        (
            "same-phase heartbeats fold without duplicate POSTs, exact retries stay idempotent, and newer repeats increment one aggregate",
            folding_and_dedupe_boundary,
        ),
        (
            "stale or conflicting heartbeat ordering never overwrites the newer seat lane",
            ordering_boundary,
        ),
        (
            "expired heartbeat metadata decays out of the live projection instead of resurrecting assistant activity",
            expired_state_decays_to_idle,
        ),
    ]
    for name, predicate in lane_specs:
        result = bfs_check(
            model="workstream-heartbeat-aggregation",
            invariant=name,
            initial=(LANE_INITIAL,),
            successors=lambda s: lane_successors(s, mutate=mutate),
            holds=predicate,
        )
        checks.append((result, fmt_lane, "counterexample" if mutate else "proved"))

    privacy_specs = [
        (
            "workstream POST bodies and Hub state never carry plaintext, secrets, or unwhitelisted event keys",
            heartbeat_posts_and_hub_carry_no_plaintext_or_secret,
        ),
        (
            "workstream frontend never displays task plaintext or secret-shaped metadata",
            workstream_frontend_never_displays_task_or_secret_text,
        ),
    ]
    for name, predicate in privacy_specs:
        result = bfs_check(
            model="workstream-heartbeat-zero-plaintext",
            invariant=name,
            initial=(PRIVACY_INITIAL,),
            successors=lambda s: privacy_successors(s, mutate=mutate),
            holds=predicate,
        )
        checks.append((result, fmt_privacy, "counterexample" if mutate else "proved"))

    display = bfs_check(
        model="workstream-rhythm-display-bound",
        invariant="one room renders at most three assistant lane cards while preserving the hidden count",
        initial=(DISPLAY_INITIAL,),
        successors=lambda s: display_successors(s, mutate=mutate),
        holds=room_display_is_bounded_and_lossless,
    )
    checks.append((display, fmt_display, "counterexample" if mutate else "proved"))
    return checks
