"""Wave 153A model90 member engine environment, install artifact, pairing wire, and seat roster bounds.
Terminal production-boundary facts anchored to production source at the
Wave 152A dispatch baseline f58bd60 (PR #455, baseline 4,438 PROVED).
Mutations remove exactly the guarded facts; every mutation must therefore
produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave153a-member150d-engines-pairing-boundary'

CASE_ORDER = (
    'env-value-hard-cap-4096',
    'env-control-chars-closed',
    'env-required-trimmed-through-bounded',
    'env-optional-trimmed-through-bounded',
    'env-absolute-path-required',
    'engine-timeout-default-two-minutes',
    'engine-timeout-max-fifteen-minutes',
    'engine-timeout-strict-positive-integer',
    'legacy-http-model-credentials-paired',
    'unknown-engine-kind-fails-startup',
    'bwrap-dir-list-capped-32',
    'bwrap-dir-list-absolute-only',
    'cli-kind-bin-sandbox-absolute',
    'cli-output-copy-clamps-chunk',
    'cli-spawn-never-shell-detached',
    'cli-output-cap-normalized',
    'cli-abort-sigterm-then-sigkill',
    'gemini-sandbox-mkdir-private',
    'gemini-truncated-output-fails-closed',
    'device-label-max24-codepoints',
    'device-label-control-rejected',
    'artifact-default-max-512mib',
    'artifact-maxbytes-invalid-fallback-capped',
    'artifact-open-readonly-nofollow',
    'artifact-stat-file-nonempty-within-cap',
    'artifact-hash-read-exact-size',
    'artifact-handle-closed-finally',
    'artifact-version-sort-numeric-desc',
    'artifact-symlink-and-oversize-skipped',
    'personal-probe-error-isolated-fallback',
    'personal-binary-first-hit-stops',
    'personal-config-probe-error-false',
    'personal-version-probe-error-no-leak',
    'personal-version-sanitized-only-version-flag',
    'personal-probe-failed-without-output',
    'personal-detection-evidence-marker-composition',
    'seat-wire-text-control-bounded',
    'seat-agent-key-validated-before-hub',
    'seat-local-room-validated-before-hub-write',
    'seat-ticket-validated-before-hub-write',
    'seat-address-generated-server-side-lowercase',
    'seat-hub-success-before-durable-write',
    'seat-rejoin-stops-previous-before-key-swap',
    'seat-save-failure-compensates-only-new-seat',
    'seat-peer-roster-rejects-control-names',
    'seat-peer-roster-rejects-nonstring-entry',
    'seat-peer-roster-atomic-build-before-replacement',
    'seat-peer-null-refresh-preserves-roster',
    'seat-peer-refresh-overlap-guard-finally-reset',
    'seat-peer-display-name-cap-after-control-check',
    'hub-wire-control-string-bounded',
    'hub-seat-id-list-capped-shaped',
    'hub-pair-response-bounded-fields',
    'hub-rooms-capped-bounded',
    'hub-seat-grant-critical-fields-bounded',
    'hub-allowed-senders-capped-addresses',
    'hub-heartbeat-seat-lists-strict',
    'hub-heartbeat-cursor-bounded',
    'hub-heartbeat-rooms-capped-versioned',
    'hub-response-schema-invalid-fails-closed',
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
    'env-value-hard-cap-4096': ('W153A model90 boundary for engine environment values are hard capped at four thousand ninety-six characters: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:env-value-hard-cap-4096', 'boundary:closed'), ('guard-broken:env-value-hard-cap-4096', 'risk:boundary-broken')),
    'env-control-chars-closed': ('W153A model90 boundary for engine environment values reject Unicode control and surrogate characters: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:env-control-chars-closed', 'boundary:closed'), ('guard-broken:env-control-chars-closed', 'risk:boundary-broken')),
    'env-required-trimmed-through-bounded': ('W153A model90 boundary for required engine environment values are trimmed and passed through the bounded validator: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:env-required-trimmed-through-bounded', 'boundary:closed'), ('guard-broken:env-required-trimmed-through-bounded', 'risk:boundary-broken')),
    'env-optional-trimmed-through-bounded': ('W153A model90 boundary for optional engine environment values are trimmed and passed through the bounded validator: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:env-optional-trimmed-through-bounded', 'boundary:closed'), ('guard-broken:env-optional-trimmed-through-bounded', 'risk:boundary-broken')),
    'env-absolute-path-required': ('W153A model90 boundary for engine binary and sandbox path values must be absolute: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:env-absolute-path-required', 'boundary:closed'), ('guard-broken:env-absolute-path-required', 'risk:boundary-broken')),
    'engine-timeout-default-two-minutes': ('W153A model90 boundary for engine timeout defaults to exactly one hundred twenty seconds: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:engine-timeout-default-two-minutes', 'boundary:closed'), ('guard-broken:engine-timeout-default-two-minutes', 'risk:boundary-broken')),
    'engine-timeout-max-fifteen-minutes': ('W153A model90 boundary for engine timeout is capped at exactly fifteen minutes: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:engine-timeout-max-fifteen-minutes', 'boundary:closed'), ('guard-broken:engine-timeout-max-fifteen-minutes', 'risk:boundary-broken')),
    'engine-timeout-strict-positive-integer': ('W153A model90 boundary for engine timeout requires a positive integer within the configured maximum: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:engine-timeout-strict-positive-integer', 'boundary:closed'), ('guard-broken:engine-timeout-strict-positive-integer', 'risk:boundary-broken')),
    'legacy-http-model-credentials-paired': ('W153A model90 boundary for legacy HTTP model URL and API key must be configured together: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:legacy-http-model-credentials-paired', 'boundary:closed'), ('guard-broken:legacy-http-model-credentials-paired', 'risk:boundary-broken')),
    'unknown-engine-kind-fails-startup': ('W153A model90 boundary for unknown engine kinds fail startup instead of silently disabling replies: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:unknown-engine-kind-fails-startup', 'boundary:closed'), ('guard-broken:unknown-engine-kind-fails-startup', 'risk:boundary-broken')),
    'bwrap-dir-list-capped-32': ('W153A model90 boundary for bubblewrap directory lists are capped at thirty-two entries: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:bwrap-dir-list-capped-32', 'boundary:closed'), ('guard-broken:bwrap-dir-list-capped-32', 'risk:boundary-broken')),
    'bwrap-dir-list-absolute-only': ('W153A model90 boundary for bubblewrap directory list entries must all be absolute paths: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:bwrap-dir-list-absolute-only', 'boundary:closed'), ('guard-broken:bwrap-dir-list-absolute-only', 'risk:boundary-broken')),
    'cli-kind-bin-sandbox-absolute': ('W153A model90 boundary for CLI engine kinds require absolute binary and sandbox paths: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:cli-kind-bin-sandbox-absolute', 'boundary:closed'), ('guard-broken:cli-kind-bin-sandbox-absolute', 'risk:boundary-broken')),
    'cli-output-copy-clamps-chunk': ('W153A model90 boundary for CLI output chunk copying clamps remaining room to the chunk and never negative: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:cli-output-copy-clamps-chunk', 'boundary:closed'), ('guard-broken:cli-output-copy-clamps-chunk', 'risk:boundary-broken')),
    'cli-spawn-never-shell-detached': ('W153A model90 boundary for CLI child processes spawn without a shell and detached on non-Windows platforms: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:cli-spawn-never-shell-detached', 'boundary:closed'), ('guard-broken:cli-spawn-never-shell-detached', 'risk:boundary-broken')),
    'cli-output-cap-normalized': ('W153A model90 boundary for CLI output byte caps are normalized before data handlers are attached: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:cli-output-cap-normalized', 'boundary:closed'), ('guard-broken:cli-output-cap-normalized', 'risk:boundary-broken')),
    'cli-abort-sigterm-then-sigkill': ('W153A model90 boundary for CLI cancellation escalates from SIGTERM to a bounded SIGKILL timer: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:cli-abort-sigterm-then-sigkill', 'boundary:closed'), ('guard-broken:cli-abort-sigterm-then-sigkill', 'risk:boundary-broken')),
    'gemini-sandbox-mkdir-private': ('W153A model90 boundary for Gemini CLI uses the configured sandbox or system temp and creates sandboxes with private permissions: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:gemini-sandbox-mkdir-private', 'boundary:closed'), ('guard-broken:gemini-sandbox-mkdir-private', 'risk:boundary-broken')),
    'gemini-truncated-output-fails-closed': ('W153A model90 boundary for truncated Gemini CLI output fails closed as missing output: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:gemini-truncated-output-fails-closed', 'boundary:closed'), ('guard-broken:gemini-truncated-output-fails-closed', 'risk:boundary-broken')),
    'device-label-max24-codepoints': ('W153A model90 boundary for device labels are capped at twenty-four Unicode code points: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:device-label-max24-codepoints', 'boundary:closed'), ('guard-broken:device-label-max24-codepoints', 'risk:boundary-broken')),
    'device-label-control-rejected': ('W153A model90 boundary for device labels containing control characters are rejected: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:device-label-control-rejected', 'boundary:closed'), ('guard-broken:device-label-control-rejected', 'risk:boundary-broken')),
    'artifact-default-max-512mib': ('W153A model90 boundary for install artifact hashing has a default five hundred twelve mebibyte ceiling: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:artifact-default-max-512mib', 'boundary:closed'), ('guard-broken:artifact-default-max-512mib', 'risk:boundary-broken')),
    'artifact-maxbytes-invalid-fallback-capped': ('W153A model90 boundary for invalid artifact byte limits fall back to the default and custom limits remain capped: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:artifact-maxbytes-invalid-fallback-capped', 'boundary:closed'), ('guard-broken:artifact-maxbytes-invalid-fallback-capped', 'risk:boundary-broken')),
    'artifact-open-readonly-nofollow': ('W153A model90 boundary for install artifacts open read-only with O_NOFOLLOW when the platform supports it: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:artifact-open-readonly-nofollow', 'boundary:closed'), ('guard-broken:artifact-open-readonly-nofollow', 'risk:boundary-broken')),
    'artifact-stat-file-nonempty-within-cap': ('W153A model90 boundary for artifact file stats require a nonempty regular file within the byte cap: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:artifact-stat-file-nonempty-within-cap', 'boundary:closed'), ('guard-broken:artifact-stat-file-nonempty-within-cap', 'risk:boundary-broken')),
    'artifact-hash-read-exact-size': ('W153A model90 boundary for artifact hashing requires exactly the statted size with no trailing byte: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:artifact-hash-read-exact-size', 'boundary:closed'), ('guard-broken:artifact-hash-read-exact-size', 'risk:boundary-broken')),
    'artifact-handle-closed-finally': ('W153A model90 boundary for artifact file handles close in a finally path: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:artifact-handle-closed-finally', 'boundary:closed'), ('guard-broken:artifact-handle-closed-finally', 'risk:boundary-broken')),
    'artifact-version-sort-numeric-desc': ('W153A model90 boundary for versioned install artifacts sort by numeric-aware descending version order: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:artifact-version-sort-numeric-desc', 'boundary:closed'), ('guard-broken:artifact-version-sort-numeric-desc', 'risk:boundary-broken')),
    'artifact-symlink-and-oversize-skipped': ('W153A model90 boundary for symlink and oversize install artifacts are skipped before hashing: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:artifact-symlink-and-oversize-skipped', 'boundary:closed'), ('guard-broken:artifact-symlink-and-oversize-skipped', 'risk:boundary-broken')),
    'personal-probe-error-isolated-fallback': ('W153A model90 boundary for personal agent probe errors are isolated and converted to the probe fallback: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:personal-probe-error-isolated-fallback', 'boundary:closed'), ('guard-broken:personal-probe-error-isolated-fallback', 'risk:boundary-broken')),
    'personal-binary-first-hit-stops': ('W153A model90 boundary for personal agent binary probing keeps the first found binary and stops scanning: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:personal-binary-first-hit-stops', 'boundary:closed'), ('guard-broken:personal-binary-first-hit-stops', 'risk:boundary-broken')),
    'personal-config-probe-error-false': ('W153A model90 boundary for personal agent config existence probe errors fall back to false: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:personal-config-probe-error-false', 'boundary:closed'), ('guard-broken:personal-config-probe-error-false', 'risk:boundary-broken')),
    'personal-version-probe-error-no-leak': ('W153A model90 boundary for personal agent version probe errors become null without propagating exception text: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:personal-version-probe-error-no-leak', 'boundary:closed'), ('guard-broken:personal-version-probe-error-no-leak', 'risk:boundary-broken')),
    'personal-version-sanitized-only-version-flag': ('W153A model90 boundary for personal agent versions are sanitized only for explicit --version probes: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:personal-version-sanitized-only-version-flag', 'boundary:closed'), ('guard-broken:personal-version-sanitized-only-version-flag', 'risk:boundary-broken')),
    'personal-probe-failed-without-output': ('W153A model90 boundary for personal agent verification probes fail closed when they produce no output: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:personal-probe-failed-without-output', 'boundary:closed'), ('guard-broken:personal-probe-failed-without-output', 'risk:boundary-broken')),
    'personal-detection-evidence-marker-composition': ('W153A model90 boundary for personal agent detection composes binary config and required evidence markers exactly: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:personal-detection-evidence-marker-composition', 'boundary:closed'), ('guard-broken:personal-detection-evidence-marker-composition', 'risk:boundary-broken')),
    'seat-wire-text-control-bounded': ('W153A model90 boundary for seat route wire text rejects control characters beyond its length cap: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:seat-wire-text-control-bounded', 'boundary:closed'), ('guard-broken:seat-wire-text-control-bounded', 'risk:boundary-broken')),
    'seat-agent-key-validated-before-hub': ('W153A model90 boundary for seat agent keys are bounded and control-checked before Hub access: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:seat-agent-key-validated-before-hub', 'boundary:closed'), ('guard-broken:seat-agent-key-validated-before-hub', 'risk:boundary-broken')),
    'seat-local-room-validated-before-hub-write': ('W153A model90 boundary for local seat room ids are bounded and control-checked before any Hub write: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:seat-local-room-validated-before-hub-write', 'boundary:closed'), ('guard-broken:seat-local-room-validated-before-hub-write', 'risk:boundary-broken')),
    'seat-ticket-validated-before-hub-write': ('W153A model90 boundary for seat tickets are bounded and control-checked before any Hub write: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:seat-ticket-validated-before-hub-write', 'boundary:closed'), ('guard-broken:seat-ticket-validated-before-hub-write', 'risk:boundary-broken')),
    'seat-address-generated-server-side-lowercase': ('W153A model90 boundary for seat XMTP addresses are generated server-side and canonicalized lowercase: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:seat-address-generated-server-side-lowercase', 'boundary:closed'), ('guard-broken:seat-address-generated-server-side-lowercase', 'risk:boundary-broken')),
    'seat-hub-success-before-durable-write': ('W153A model90 boundary for seat creation waits for Hub success before writing the durable local record: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:seat-hub-success-before-durable-write', 'boundary:closed'), ('guard-broken:seat-hub-success-before-durable-write', 'risk:boundary-broken')),
    'seat-rejoin-stops-previous-before-key-swap': ('W153A model90 boundary for same-seat rejoin stops the previous process before replacing keys: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:seat-rejoin-stops-previous-before-key-swap', 'boundary:closed'), ('guard-broken:seat-rejoin-stops-previous-before-key-swap', 'risk:boundary-broken')),
    'seat-save-failure-compensates-only-new-seat': ('W153A model90 boundary for seat save failure compensates with Hub deletion only for a brand-new seat: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:seat-save-failure-compensates-only-new-seat', 'boundary:closed'), ('guard-broken:seat-save-failure-compensates-only-new-seat', 'risk:boundary-broken')),
    'seat-peer-roster-rejects-control-names': ('W153A model90 boundary for seat peer display names with control or surrogate characters reject the whole roster: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:seat-peer-roster-rejects-control-names', 'boundary:closed'), ('guard-broken:seat-peer-roster-rejects-control-names', 'risk:boundary-broken')),
    'seat-peer-roster-rejects-nonstring-entry': ('W153A model90 boundary for seat peer entries with non-string addresses or names reject the whole roster: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:seat-peer-roster-rejects-nonstring-entry', 'boundary:closed'), ('guard-broken:seat-peer-roster-rejects-nonstring-entry', 'risk:boundary-broken')),
    'seat-peer-roster-atomic-build-before-replacement': ('W153A model90 boundary for seat peer rosters are fully built and named before replacing the live collections: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:seat-peer-roster-atomic-build-before-replacement', 'boundary:closed'), ('guard-broken:seat-peer-roster-atomic-build-before-replacement', 'risk:boundary-broken')),
    'seat-peer-null-refresh-preserves-roster': ('W153A model90 boundary for a null seat peer refresh preserves the previous roster: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:seat-peer-null-refresh-preserves-roster', 'boundary:closed'), ('guard-broken:seat-peer-null-refresh-preserves-roster', 'risk:boundary-broken')),
    'seat-peer-refresh-overlap-guard-finally-reset': ('W153A model90 boundary for seat peer refresh uses an overlap guard that resets in finally: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:seat-peer-refresh-overlap-guard-finally-reset', 'boundary:closed'), ('guard-broken:seat-peer-refresh-overlap-guard-finally-reset', 'risk:boundary-broken')),
    'seat-peer-display-name-cap-after-control-check': ('W153A model90 boundary for seat peer display names are codepoint capped only after the control check: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:seat-peer-display-name-cap-after-control-check', 'boundary:closed'), ('guard-broken:seat-peer-display-name-cap-after-control-check', 'risk:boundary-broken')),
    'hub-wire-control-string-bounded': ('W153A model90 boundary for Hub wire strings require string type bounded length and no control characters: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:hub-wire-control-string-bounded', 'boundary:closed'), ('guard-broken:hub-wire-control-string-bounded', 'risk:boundary-broken')),
    'hub-seat-id-list-capped-shaped': ('W153A model90 boundary for Hub seat id lists are capped and every entry must match the wire seat id shape: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:hub-seat-id-list-capped-shaped', 'boundary:closed'), ('guard-broken:hub-seat-id-list-capped-shaped', 'risk:boundary-broken')),
    'hub-pair-response-bounded-fields': ('W153A model90 boundary for Hub pair responses bound helper owner token and display-name fields: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:hub-pair-response-bounded-fields', 'boundary:closed'), ('guard-broken:hub-pair-response-bounded-fields', 'risk:boundary-broken')),
    'hub-rooms-capped-bounded': ('W153A model90 boundary for Hub room lists are count capped with bounded room ids and names: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:hub-rooms-capped-bounded', 'boundary:closed'), ('guard-broken:hub-rooms-capped-bounded', 'risk:boundary-broken')),
    'hub-seat-grant-critical-fields-bounded': ('W153A model90 boundary for Hub seat grant critical identifiers names and tokens are shape or length bounded: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:hub-seat-grant-critical-fields-bounded', 'boundary:closed'), ('guard-broken:hub-seat-grant-critical-fields-bounded', 'risk:boundary-broken')),
    'hub-allowed-senders-capped-addresses': ('W153A model90 boundary for Hub seat grant allowed sender lists are capped and contain only wire-shaped XMTP addresses: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:hub-allowed-senders-capped-addresses', 'boundary:closed'), ('guard-broken:hub-allowed-senders-capped-addresses', 'risk:boundary-broken')),
    'hub-heartbeat-seat-lists-strict': ('W153A model90 boundary for Hub heartbeat stop and pause seat lists both use strict seat id validation: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:hub-heartbeat-seat-lists-strict', 'boundary:closed'), ('guard-broken:hub-heartbeat-seat-lists-strict', 'risk:boundary-broken')),
    'hub-heartbeat-cursor-bounded': ('W153A model90 boundary for Hub heartbeat revocation cursors are nullable bounded wire strings: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:hub-heartbeat-cursor-bounded', 'boundary:closed'), ('guard-broken:hub-heartbeat-cursor-bounded', 'risk:boundary-broken')),
    'hub-heartbeat-rooms-capped-versioned': ('W153A model90 boundary for Hub heartbeat rooms are count capped with bounded ids and int32 nonnegative versions: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:hub-heartbeat-rooms-capped-versioned', 'boundary:closed'), ('guard-broken:hub-heartbeat-rooms-capped-versioned', 'risk:boundary-broken')),
    'hub-response-schema-invalid-fails-closed': ('W153A model90 boundary for invalid Hub response schemas fail closed as a bad response: the anchored production guard fails closed so the modeled boundary stays closed', ('guard:hub-response-schema-invalid-fails-closed', 'boundary:closed'), ('guard-broken:hub-response-schema-invalid-fails-closed', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"model90[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action='commit the modeled Wave 153A model90 member engine pairing boundary',
    )
