"""Model 59 — Wave 109C landing zero-WASM and explicit XMTP prewarm bounds.

Grounding: ``frontend/src/App.tsx`` lazy-loads LandingPage and the locked-room
status path lazy-loads the XMTP unlock UI. ``frontend/src/pages/landing/*``
contains presentational landing modules only. ``frontend/src/xmtp/
xmtpLocalIdentity.ts`` dynamically imports the XMTP browser SDK and explicitly
prewarms ``bindings_wasm_bg.wasm``; ``xmtpModulePrewarm.ts`` suppresses passive
prewarm under constrained networks, while an unlock submit always starts it.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable

from modelcheck import bfs_check

MODEL = "wave109c-landing-locked-room-zero-wasm-explicit-prewarm-boundary"
GRAPH_CASES = ("landing-closure", "entry-bundle", "locked-lazy", "direct-assets", "landing-components")
PREWARM_CASES = ("intent-none", "focus-fast", "type-empty", "submit-constrained", "failure-retry")
CASES = GRAPH_CASES + PREWARM_CASES
LANDING = frozenset({"LandingPage", "Hero", "ScenePreview", "AgentKinds", "SafetyGrid", "TemplateGrid"})

@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    modules: frozenset[str] = frozenset()
    static_edge: bool = False
    direct_wasm: bool = False
    prewarm_starts: int = 0
    wasm_fetches: int = 0
    sdk_loads: int = 0
    cached_inflight: bool = False
    retry_after_failure: bool = False
    events: tuple[str, ...] = ()

INITIAL = tuple(S(c) for c in CASES)


def steps(s: S, mutation: str) -> Iterable[tuple[str, S]]:
    if s.terminal: return
    if s.case in GRAPH_CASES:
        modules = set()
        if s.case == "landing-closure":
            modules |= LANDING
            if mutation == "landing-imports-wasm": modules.add("bindings_wasm_bg")
            if mutation == "landing-imports-identity": modules.add("xmtpLocalIdentity")
            if mutation == "landing-imports-prewarm": modules.add("xmtpModulePrewarm")
        elif s.case == "entry-bundle":
            modules = {"entry", "router", "shell"}
            if mutation == "static-entry-landing": modules.add("LandingPage")
        elif s.case == "locked-lazy":
            modules = {"RoomPage", "RoomStatusCard"}
        elif s.case == "direct-assets":
            if mutation == "direct-wasm-asset": modules.add("bindings_wasm_bg.wasm")
        else:
            modules |= LANDING
        yield "walk the first-screen static module and asset boundary", replace(
            s, terminal=True, modules=frozenset(modules), static_edge=mutation == "static-entry-landing",
            direct_wasm="bindings_wasm_bg.wasm" in modules or "bindings_wasm_bg" in modules,
            events=("static-graph-walked",))
        return

    starts = fetches = loads = 0
    cached = retry = False
    ev: list[str] = []
    if s.case == "intent-none":
        if mutation == "eager-render": starts = fetches = loads = 1; ev.append("mutation-eager-render")
    elif s.case == "focus-fast":
        starts = fetches = loads = 1; cached = True; ev.append("explicit-focus-prewarm")
    elif s.case == "type-empty":
        if mutation == "focus-ignores-network": starts = fetches = loads = 1; ev.append("mutation-passive-prewarm")
    elif s.case == "submit-constrained":
        if mutation != "submit-not-start": starts = fetches = loads = 1; ev.append("submit-prewarm")
        if mutation == "duplicate-fetch" and starts: fetches = 2; ev.append("mutation-duplicate-fetch")
    else:
        if mutation == "failure-stuck": starts, cached, retry = 1, True, False; ev.append("mutation-failure-stuck")
        else: starts, fetches, loads, retry = 2, 2, 2, True; ev.extend(("first-prewarm-failed", "retry-prewarm"))
    yield "evaluate user intent network state and explicit XMTP prewarm", replace(
        s, terminal=True, prewarm_starts=starts, wasm_fetches=fetches, sdk_loads=loads,
        cached_inflight=cached, retry_after_failure=retry, events=tuple(ev))


def fmt(s: S) -> str:
    return f"zero-wasm[{s.case}, modules={len(s.modules)}, wasm={s.direct_wasm}, starts={s.prewarm_starts}, fetches={s.wasm_fetches}]"


def landing_has_no_wasm(s: S) -> bool: return not s.terminal or s.case != "landing-closure" or "bindings_wasm_bg" not in s.modules

def landing_has_no_identity_module(s: S) -> bool: return not s.terminal or s.case != "landing-closure" or "xmtpLocalIdentity" not in s.modules

def landing_has_no_prewarm_module(s: S) -> bool: return not s.terminal or s.case != "landing-closure" or "xmtpModulePrewarm" not in s.modules

def entry_does_not_statically_include_landing(s: S) -> bool: return not s.terminal or s.case != "entry-bundle" or "LandingPage" not in s.modules

def first_screen_has_no_direct_wasm_asset(s: S) -> bool: return not s.terminal or s.case != "direct-assets" or not s.direct_wasm

def render_without_intent_starts_nothing(s: S) -> bool: return not s.terminal or s.case != "intent-none" or (s.prewarm_starts == 0 and s.wasm_fetches == 0)

def fast_focus_starts_single_cached_prewarm(s: S) -> bool: return not s.terminal or s.case != "focus-fast" or (s.prewarm_starts == 1 and s.wasm_fetches == 1 and s.sdk_loads == 1 and s.cached_inflight)

def passive_empty_or_constrained_input_does_not_prewarm(s: S) -> bool: return not s.terminal or s.case != "type-empty" or s.prewarm_starts == 0

def submit_always_prewarms_once(s: S) -> bool: return not s.terminal or s.case != "submit-constrained" or (s.prewarm_starts == 1 and s.wasm_fetches == 1 and s.sdk_loads == 1)

def failure_clears_inflight_for_retry(s: S) -> bool: return not s.terminal or s.case != "failure-retry" or (s.retry_after_failure and not s.cached_inflight and s.wasm_fetches == 2)

SPECS = (
    ("the landing static closure contains no XMTP WASM module", landing_has_no_wasm),
    ("the landing static closure contains no XMTP identity module", landing_has_no_identity_module),
    ("the landing static closure contains no XMTP prewarm module", landing_has_no_prewarm_module),
    ("the entry bundle does not statically include the landing page", entry_does_not_statically_include_landing),
    ("the first screen has no direct WASM asset", first_screen_has_no_direct_wasm_asset),
    ("rendering without user intent starts no WASM prewarm", render_without_intent_starts_nothing),
    ("fast explicit focus starts one cached SDK and WASM prewarm", fast_focus_starts_single_cached_prewarm),
    ("passive empty or constrained input does not prewarm", passive_empty_or_constrained_input_does_not_prewarm),
    ("unlock submit always prewarms exactly once even under constraints", submit_always_prewarms_once),
    ("failed prewarm clears the cached in-flight promise for retry", failure_clears_inflight_for_retry),
)


def _check(name, pred, mutation="none"):
    return bfs_check(model=MODEL if mutation == "none" else f"{MODEL}/{mutation}", invariant=name,
        initial=INITIAL, successors=lambda s: steps(s, mutation), holds=pred)


def run_checks(*, mutate: bool = False):
    if not mutate: return [(_check(n, p), fmt, "proved") for n, p in SPECS]
    variants = (
        ("landing-imports-wasm", "mutation statically importing WASM from landing breaks the zero-WASM boundary", landing_has_no_wasm),
        ("landing-imports-identity", "mutation statically importing XMTP identity from landing pulls the SDK into first screen", landing_has_no_identity_module),
        ("landing-imports-prewarm", "mutation statically importing prewarm from landing widens first-screen code", landing_has_no_prewarm_module),
        ("static-entry-landing", "mutation statically importing landing into the entry defeats lazy first-screen splitting", entry_does_not_statically_include_landing),
        ("direct-wasm-asset", "mutation emitting a direct WASM asset on first screen violates the zero-WASM boundary", first_screen_has_no_direct_wasm_asset),
        ("eager-render", "mutation prewarming on render pays WASM cost before user intent", render_without_intent_starts_nothing),
        ("duplicate-fetch", "mutation duplicating prewarm fetches defeats in-flight dedupe", submit_always_prewarms_once),
        ("focus-ignores-network", "mutation ignoring network or empty-input constraints prewarms passively", passive_empty_or_constrained_input_does_not_prewarm),
        ("submit-not-start", "mutation suppressing submit prewarm makes unlock pay avoidable latency", submit_always_prewarms_once),
        ("failure-stuck", "mutation retaining a failed in-flight promise prevents all future retry", failure_clears_inflight_for_retry),
    )
    return [(_check(inv, pred, mutation), fmt, "counterexample") for mutation, inv, pred in variants]
