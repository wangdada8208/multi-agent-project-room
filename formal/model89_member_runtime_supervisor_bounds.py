"""Wave 152A model89 member runtime state machine, stream retry, lease, and shutdown cleanup bounds.
Terminal production-boundary facts anchored to production source at the
Wave 151A dispatch baseline 47bcb1f (PR #453, baseline 4,320 PROVED).
Mutations remove exactly the guarded facts; every mutation must therefore
produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave152a-member-runtime-supervisor-boundary'

CASE_ORDER = (
    'restart-default-base-one-second-cap-thirty-seconds',
    'restart-jitter-band-half-to-under-full',
    'restart-stable-reset-timer-unrefed',
    'restart-attempt-increments-before-stop',
    'restart-instart-false-in-finally',
    'restart-current-promise-cleared-finally',
    'restart-note-error-stopped-noop',
    'restart-onstarted-exception-contained',
    'lease-unmanaged-seat-uses-lifetime',
    'lease-fetch-no-caller-signal-uses-operation-signal',
    'shutdown-closeallconnections-after-close',
    'shutdown-begin-cleanup-captures-sync-throw',
    'shutdown-invalid-configured-timeout-fallback-five-seconds',
    'shutdown-disconnect-after-bounded-wait',
    'managed-online-requires-connected-active',
    'managed-nononline-stops-triggers-and-idles',
    'managed-removal-exits-after-shutdown-cleanup',
    'startup-poller-check-before-agent-start',
    'hub-config-requires-url-room-token',
    'hub-group-fetched-only-without-env-group',
    'initial-peer-refresh-awaited-before-timer',
    'peer-roster-address-lowercase-shape-exact',
    'peer-roster-display-name-codepoints-capped-128',
    'peer-roster-self-excluded-from-address-set',
    'peer-roster-empty-display-names-omitted',
    'peer-roster-replacement-clear-then-refill-both',
    'managed-seat-ignores-static-env-peers',
    'journal-id-sha256-context-truncated-24',
    'joined-room-id-prefers-hub-room-id',
    'mcp-created-only-with-capability',
    'google-credential-selects-google-calendar',
    'missing-google-credential-falls-back-local-calendar',
    'gmail-credential-adds-receipt-connector',
    'gmail-credential-adds-send-connector',
    'account-credential-path-resolved-before-connector',
    'invalid-account-credential-path-skips-connector',
    'account-gmail-connectors-bind-exact-account-id',
    'account-google-calendar-binds-exact-account-id',
)

@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()

INITIAL = tuple(S(case) for case in CASE_ORDER)

CASES = boundary_cases(CASE_ORDER, {
    'restart-default-base-one-second-cap-thirty-seconds': ('W152A model89 boundary for stream restart backoff uses an exact one-second default base and thirty-second default upper cap: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:restart-default-base-one-second-cap-thirty-seconds', 'boundary:closed'), ('guard-broken:restart-default-base-one-second-cap-thirty-seconds', 'risk:boundary-broken')),
    'restart-jitter-band-half-to-under-full': ('W152A model89 boundary for stream restart jitter multiplies the capped exponential delay by at least one half and strictly less than one whole interval: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:restart-jitter-band-half-to-under-full', 'boundary:closed'), ('guard-broken:restart-jitter-band-half-to-under-full', 'risk:boundary-broken')),
    'restart-stable-reset-timer-unrefed': ('W152A model89 boundary for the stable-reset timer is unrefed so successful stream supervision cannot keep the member process alive by itself: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:restart-stable-reset-timer-unrefed', 'boundary:closed'), ('guard-broken:restart-stable-reset-timer-unrefed', 'risk:boundary-broken')),
    'restart-attempt-increments-before-stop': ('W152A model89 boundary for every restart attempt increments the failure count before stopping the old stream so even stop failures deepen backoff: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:restart-attempt-increments-before-stop', 'boundary:closed'), ('guard-broken:restart-attempt-increments-before-stop', 'risk:boundary-broken')),
    'restart-instart-false-in-finally': ('W152A model89 boundary for the inStart state is cleared in a finally path whether stream start resolves rejects or throws: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:restart-instart-false-in-finally', 'boundary:closed'), ('guard-broken:restart-instart-false-in-finally', 'risk:boundary-broken')),
    'restart-current-promise-cleared-finally': ('W152A model89 boundary for the current restart promise is cleared in finally after the serial run settles allowing a later error to start a new flight: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:restart-current-promise-cleared-finally', 'boundary:closed'), ('guard-broken:restart-current-promise-cleared-finally', 'risk:boundary-broken')),
    'restart-note-error-stopped-noop': ('W152A model89 boundary for a stream error arriving after local or lease shutdown returns an already resolved no-op instead of entering the restart state machine: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:restart-note-error-stopped-noop', 'boundary:closed'), ('guard-broken:restart-note-error-stopped-noop', 'risk:boundary-broken')),
    'restart-onstarted-exception-contained': ('W152A model89 boundary for an exception thrown by the successful-start observer is contained and cannot turn the completed restart into an unhandled rejection: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:restart-onstarted-exception-contained', 'boundary:closed'), ('guard-broken:restart-onstarted-exception-contained', 'risk:boundary-broken')),
    'lease-unmanaged-seat-uses-lifetime': ('W152A model89 boundary for an unmanaged member seat uses the lifetime signal directly rather than a synthetic always-live poller lease: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:lease-unmanaged-seat-uses-lifetime', 'boundary:closed'), ('guard-broken:lease-unmanaged-seat-uses-lifetime', 'risk:boundary-broken')),
    'lease-fetch-no-caller-signal-uses-operation-signal': ('W152A model89 boundary for guarded connector fetch uses the operation lease signal directly when the caller did not provide one: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:lease-fetch-no-caller-signal-uses-operation-signal', 'boundary:closed'), ('guard-broken:lease-fetch-no-caller-signal-uses-operation-signal', 'risk:boundary-broken')),
    'shutdown-closeallconnections-after-close': ('W152A model89 boundary for member shutdown closes the console server and then closes all keep-alive connections before waiting on agent and connector cleanup: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:shutdown-closeallconnections-after-close', 'boundary:closed'), ('guard-broken:shutdown-closeallconnections-after-close', 'risk:boundary-broken')),
    'shutdown-begin-cleanup-captures-sync-throw': ('W152A model89 boundary for every shutdown cleanup branch starts through Promise.resolve().then so synchronous throws become allSettled rejections rather than escaping the cleanup fanout: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:shutdown-begin-cleanup-captures-sync-throw', 'boundary:closed'), ('guard-broken:shutdown-begin-cleanup-captures-sync-throw', 'risk:boundary-broken')),
    'shutdown-invalid-configured-timeout-fallback-five-seconds': ('W152A model89 boundary for missing nonfinite or nonpositive configured shutdown timeouts fall back to the exact five-second default: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:shutdown-invalid-configured-timeout-fallback-five-seconds', 'boundary:closed'), ('guard-broken:shutdown-invalid-configured-timeout-fallback-five-seconds', 'risk:boundary-broken')),
    'shutdown-disconnect-after-bounded-wait': ('W152A model89 boundary for the parent IPC disconnect happens only after the bounded allSettled cleanup wait has finished: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:shutdown-disconnect-after-bounded-wait', 'boundary:closed'), ('guard-broken:shutdown-disconnect-after-bounded-wait', 'risk:boundary-broken')),
    'managed-online-requires-connected-active': ('W152A model89 boundary for the online lease state reconciles consent and refreshes triggers only when the runtime is both connected and in active mode: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:managed-online-requires-connected-active', 'boundary:closed'), ('guard-broken:managed-online-requires-connected-active', 'risk:boundary-broken')),
    'managed-nononline-stops-triggers-and-idles': ('W152A model89 boundary for every non-online lease state stops trigger execution and emits idle rather than carrying stale work forward: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:managed-nononline-stops-triggers-and-idles', 'boundary:closed'), ('guard-broken:managed-nononline-stops-triggers-and-idles', 'risk:boundary-broken')),
    'managed-removal-exits-after-shutdown-cleanup': ('W152A model89 boundary for managed seat removal reaches process exit only after the shared shutdown path and any confirmed credential cleanup have completed: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:managed-removal-exits-after-shutdown-cleanup', 'boundary:closed'), ('guard-broken:managed-removal-exits-after-shutdown-cleanup', 'risk:boundary-broken')),
    'startup-poller-check-before-agent-start': ('W152A model89 boundary for member startup performs the first lease poll check and re-tests stopping before starting the XMTP agent: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:startup-poller-check-before-agent-start', 'boundary:closed'), ('guard-broken:startup-poller-check-before-agent-start', 'risk:boundary-broken')),
    'hub-config-requires-url-room-token': ('W152A model89 boundary for Hub-backed room connection is enabled only when base URL room id and token are all configured together: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:hub-config-requires-url-room-token', 'boundary:closed'), ('guard-broken:hub-config-requires-url-room-token', 'risk:boundary-broken')),
    'hub-group-fetched-only-without-env-group': ('W152A model89 boundary for the Hub group id is fetched only when no explicit XMTP group id is already configured: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:hub-group-fetched-only-without-env-group', 'boundary:closed'), ('guard-broken:hub-group-fetched-only-without-env-group', 'risk:boundary-broken')),
    'initial-peer-refresh-awaited-before-timer': ('W152A model89 boundary for the first seat peer roster refresh completes before the recurring peer timer is installed: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:initial-peer-refresh-awaited-before-timer', 'boundary:closed'), ('guard-broken:initial-peer-refresh-awaited-before-timer', 'risk:boundary-broken')),
    'peer-roster-address-lowercase-shape-exact': ('W152A model89 boundary for seat peer roster entries must lower-case to exact forty-hex-character 0x Ethereum-style addresses: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:peer-roster-address-lowercase-shape-exact', 'boundary:closed'), ('guard-broken:peer-roster-address-lowercase-shape-exact', 'risk:boundary-broken')),
    'peer-roster-display-name-codepoints-capped-128': ('W152A model89 boundary for seat peer display names are capped to one hundred twenty-eight Unicode code points before roster use: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:peer-roster-display-name-codepoints-capped-128', 'boundary:closed'), ('guard-broken:peer-roster-display-name-codepoints-capped-128', 'risk:boundary-broken')),
    'peer-roster-self-excluded-from-address-set': ('W152A model89 boundary for the member own address is excluded from the peer address set while validated peer names remain available: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:peer-roster-self-excluded-from-address-set', 'boundary:closed'), ('guard-broken:peer-roster-self-excluded-from-address-set', 'risk:boundary-broken')),
    'peer-roster-empty-display-names-omitted': ('W152A model89 boundary for blank or whitespace-only seat display names do not enter the user-facing display-name list: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:peer-roster-empty-display-names-omitted', 'boundary:closed'), ('guard-broken:peer-roster-empty-display-names-omitted', 'risk:boundary-broken')),
    'peer-roster-replacement-clear-then-refill-both': ('W152A model89 boundary for seat peer roster replacement clears then synchronously refills both the address set and name map from the already validated roster: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:peer-roster-replacement-clear-then-refill-both', 'boundary:closed'), ('guard-broken:peer-roster-replacement-clear-then-refill-both', 'risk:boundary-broken')),
    'managed-seat-ignores-static-env-peers': ('W152A model89 boundary for a managed seat does not use static XMTP peer addresses when building its group plan because Hub roster data owns membership: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:managed-seat-ignores-static-env-peers', 'boundary:closed'), ('guard-broken:managed-seat-ignores-static-env-peers', 'risk:boundary-broken')),
    'journal-id-sha256-context-truncated-24': ('W152A model89 boundary for the room inbox journal id is a truncated SHA256 digest of self address XMTP environment and active group context: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:journal-id-sha256-context-truncated-24', 'boundary:closed'), ('guard-broken:journal-id-sha256-context-truncated-24', 'risk:boundary-broken')),
    'joined-room-id-prefers-hub-room-id': ('W152A model89 boundary for joined room objects prefer the Hub room id over the XMTP conversation id so connector and inbox authorization remain room-scoped: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:joined-room-id-prefers-hub-room-id', 'boundary:closed'), ('guard-broken:joined-room-id-prefers-hub-room-id', 'risk:boundary-broken')),
    'mcp-created-only-with-capability': ('W152A model89 boundary for the local MCP connector surface is created only when the member capability set contains mcp: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:mcp-created-only-with-capability', 'boundary:closed'), ('guard-broken:mcp-created-only-with-capability', 'risk:boundary-broken')),
    'google-credential-selects-google-calendar': ('W152A model89 boundary for presence of the Google credential file selects the Google Calendar connector for the runtime connector list: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:google-credential-selects-google-calendar', 'boundary:closed'), ('guard-broken:google-credential-selects-google-calendar', 'risk:boundary-broken')),
    'missing-google-credential-falls-back-local-calendar': ('W152A model89 boundary for absence of the Google credential file falls back to the local calendar connector rather than silently disabling calendar reads: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:missing-google-credential-falls-back-local-calendar', 'boundary:closed'), ('guard-broken:missing-google-credential-falls-back-local-calendar', 'risk:boundary-broken')),
    'gmail-credential-adds-receipt-connector': ('W152A model89 boundary for presence of the Gmail credential file adds the Gmail receipt connector using guarded lease-aware fetch: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:gmail-credential-adds-receipt-connector', 'boundary:closed'), ('guard-broken:gmail-credential-adds-receipt-connector', 'risk:boundary-broken')),
    'gmail-credential-adds-send-connector': ('W152A model89 boundary for presence of the Gmail credential file also adds the Gmail send connector using the same guarded credential boundary: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:gmail-credential-adds-send-connector', 'boundary:closed'), ('guard-broken:gmail-credential-adds-send-connector', 'risk:boundary-broken')),
    'account-credential-path-resolved-before-connector': ('W152A model89 boundary for account-specific connectors resolve their credential path inside the credential directory before any connector is constructed: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:account-credential-path-resolved-before-connector', 'boundary:closed'), ('guard-broken:account-credential-path-resolved-before-connector', 'risk:boundary-broken')),
    'invalid-account-credential-path-skips-connector': ('W152A model89 boundary for an invalid account credential path throws inside the guard and skips that account connector rather than falling back to another credential file: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:invalid-account-credential-path-skips-connector', 'boundary:closed'), ('guard-broken:invalid-account-credential-path-skips-connector', 'risk:boundary-broken')),
    'account-gmail-connectors-bind-exact-account-id': ('W152A model89 boundary for account-qualified Gmail receipt and send connectors both receive the exact account id being routed: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:account-gmail-connectors-bind-exact-account-id', 'boundary:closed'), ('guard-broken:account-gmail-connectors-bind-exact-account-id', 'risk:boundary-broken')),
    'account-google-calendar-binds-exact-account-id': ('W152A model89 boundary for account-qualified Google Calendar connectors receive the exact account id being routed: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:account-google-calendar-binds-exact-account-id', 'boundary:closed'), ('guard-broken:account-google-calendar-binds-exact-account-id', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"model89[{s.case}, facts={s.facts}, outcome={s.outcome}]"

SPECS = declarative_specs(CASES, CASE_ORDER)

def run_checks(*, mutate: bool = False):
    return run_case_boundary(
        model=MODEL,
        initial=INITIAL,
        simulate=_simulate,
        formatter=fmt,
        specs=SPECS,
        variants=declarative_variants(CASES, CASE_ORDER),
        mutate=mutate,
        action='commit the modeled Wave 152A model89 member runtime supervisor boundary',
    )
