"""Wave 166A model103 member Wave 164D discovery consent and local-server boundary facts.
Terminal production-boundary facts anchored to production source at the
Wave 165B baseline 6,291 PROVED.
Mutations remove exactly the guarded facts; every mutation must therefore
produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants
from model67util import boundary_cases

MODEL = 'wave166a-member164d-discovery-consent-server-boundary'

CASE_ORDER = (
    'pairing-device-label-nonstring-rejected',
    'pairing-device-label-empty-after-trim-rejected',
    'pairing-device-label-codepoint-cap',
    'pairing-device-label-control-and-hidden-unicode-rejected',
    'pairing-device-label-visible-text-required',
    'pairing-artifact-versioned-before-latest-numeric',
    'pairing-artifact-unsafe-file-skipped-before-hash',
    'pairing-artifact-hash-exact-size-eof-closed',
    'group-id-closed-grammar',
    'group-env-invalid-fails-before-use',
    'group-env-priority-over-hub-and-create',
    'group-hub-invalid-fails-before-use',
    'group-hub-priority-over-peer-create-and-none',
    'group-room-id-invisible-control-length-rejected-before-encoding',
    'group-seat-peers-nonok-close-null-and-shape',
    'group-hub-response-validated-before-id-use',
    'scan-cache-default-ttl-five-minutes',
    'scan-cache-invalid-ttl-fails-closed',
    'scan-cache-clones-items-across-boundary',
    'scan-cache-same-generation-shares-inflight',
    'scan-cache-stale-generation-restarts-after-settle',
    'scan-cache-current-generation-publishes-snapshot',
    'scan-cache-fresh-hit-skips-new-scan',
    'scan-cache-stale-read-returns-old-and-refreshes',
    'scan-cache-invalidate-generation-clears-snapshot',
    'detected-catalog-closed-assistant-set',
    'detected-windows-dir-key-normalized',
    'detected-dedupe-requires-absolute-preserves-first',
    'detected-windows-search-semicolon-and-install-dirs',
    'detected-posix-search-expanded-path-system-bins',
    'detected-executable-regular-file-xok-posix',
    'detected-windows-executable-names-fallback-lowercase',
    'detected-results-no-path-fixed-public-shape',
    'discover-version-semver-strict-bounded',
    'discover-checked-at-calendar-validated-fallback',
    'discover-report-fixed-order-first-duplicate',
    'discover-positive-timeout-fallback-floor',
    'discover-unresolved-slots-fail-closed',
    'discover-scan-version-share-probe-budget',
    'discover-probe-spawn-filtered-env-no-shell',
    'discover-output-cap-terminates-close-settles',
    'known-magpie-rows-capped-shaped',
    'known-magpie-model-normalized-provider-null',
    'known-magpie-key-normalized-closed-length',
    'known-magpie-gateway-loopback-shape-only',
    'known-magpie-gateway-octet-port-bounded',
    'known-magpie-managed-cli-promoted-no-duplicate',
    'known-magpie-duplicate-keys-filtered-before-return',
    'known-discovered-text-redacted-before-path-drop',
    'server-json-strict-utf8-before-parse',
    'server-body-entry-bounds-before-routing',
    'server-owner-write-exact-loopback-owner',
    'server-discover-cache-fresh-inflight-sanitized',
    'server-pair-label-validated-before-pair',
    'server-pair-success-summary-no-paths-capability',
    'server-install-metadata-no-path-structured-404',
    'server-page-csp-hashed-script-no-framing',
    'seat-create-via-closed-before-input-use',
    'seat-create-agent-key-bounded-before-hub',
    'seat-create-hub-before-agent-lookup',
    'seat-create-local-existing-late-group-durable',
    'seat-create-fresh-keys-before-hub-grant',
    'seat-create-save-failure-compensates-only-new',
    'seat-mode-durable-before-restart-paused-no-restart',
    'seat-pause-persists-before-stop',
    'seat-resume-clears-before-start',
    'seat-delete-hub-failure-keeps-local',
    'consent-expiry-invalid-timestamp-fallsback-created-ttl',
    'consent-approve-revoked-expired-before-claim',
    'consent-action-tamper-hash-account-before-execute',
    'consent-action-attempt-durable-exception-uncertain',
    'consent-receipt-persisted-before-revocation-send',
    'consent-refresh-preserves-result-persist-before-send',
    'consent-crash-recovery-original-hash-single-receipt',
    'consent-expire-approved-transition-before-notify-count',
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
    'pairing-device-label-nonstring-rejected': ('W166A model103 boundary for device label validation rejects non-string input before trimming or measuring it: the anchored production guard preserves the modeled boundary', ('guard:pairing-device-label-nonstring-rejected', 'boundary:closed'), ('guard-broken:pairing-device-label-nonstring-rejected', 'risk:boundary-broken')),
    'pairing-device-label-empty-after-trim-rejected': ('W166A model103 boundary for device label validation rejects whitespace-only input after trimming: the anchored production guard preserves the modeled boundary', ('guard:pairing-device-label-empty-after-trim-rejected', 'boundary:closed'), ('guard-broken:pairing-device-label-empty-after-trim-rejected', 'risk:boundary-broken')),
    'pairing-device-label-codepoint-cap': ('W166A model103 boundary for device labels are limited to twenty-four Unicode code points rather than UTF-16 units: the anchored production guard preserves the modeled boundary', ('guard:pairing-device-label-codepoint-cap', 'boundary:closed'), ('guard-broken:pairing-device-label-codepoint-cap', 'risk:boundary-broken')),
    'pairing-device-label-control-and-hidden-unicode-rejected': ('W166A model103 boundary for device labels reject ASCII controls and invisible Unicode while still allowing meaningful joiners: the anchored production guard preserves the modeled boundary', ('guard:pairing-device-label-control-and-hidden-unicode-rejected', 'boundary:closed'), ('guard-broken:pairing-device-label-control-and-hidden-unicode-rejected', 'risk:boundary-broken')),
    'pairing-device-label-visible-text-required': ('W166A model103 boundary for device labels made only of joiners whitespace or invisible text are rejected and valid labels return the trimmed original: the anchored production guard preserves the modeled boundary', ('guard:pairing-device-label-visible-text-required', 'boundary:closed'), ('guard-broken:pairing-device-label-visible-text-required', 'risk:boundary-broken')),
    'pairing-artifact-versioned-before-latest-numeric': ('W166A model103 boundary for versioned install artifacts sort in numeric-aware descending order and are considered before the latest alias: the anchored production guard preserves the modeled boundary', ('guard:pairing-artifact-versioned-before-latest-numeric', 'boundary:closed'), ('guard-broken:pairing-artifact-versioned-before-latest-numeric', 'risk:boundary-broken')),
    'pairing-artifact-unsafe-file-skipped-before-hash': ('W166A model103 boundary for empty non-file symlinked and oversize install artifacts are skipped before hashing or publication: the anchored production guard preserves the modeled boundary', ('guard:pairing-artifact-unsafe-file-skipped-before-hash', 'boundary:closed'), ('guard-broken:pairing-artifact-unsafe-file-skipped-before-hash', 'risk:boundary-broken')),
    'pairing-artifact-hash-exact-size-eof-closed': ('W166A model103 boundary for artifact hashing uses no-follow open when the platform supports it validates the opened handle as a bounded regular file requires exact size plus EOF and closes the handle: the anchored production guard preserves the modeled boundary', ('guard:pairing-artifact-hash-exact-size-eof-closed', 'boundary:closed'), ('guard-broken:pairing-artifact-hash-exact-size-eof-closed', 'risk:boundary-broken')),
    'group-id-closed-grammar': ('W166A model103 boundary for XMTP group ids use the closed alphanumeric-first transport grammar with a one-hundred-twenty-eight-character bound: the anchored production guard preserves the modeled boundary', ('guard:group-id-closed-grammar', 'boundary:closed'), ('guard-broken:group-id-closed-grammar', 'risk:boundary-broken')),
    'group-env-invalid-fails-before-use': ('W166A model103 boundary for malformed environment XMTP group ids fail closed before any group selection: the anchored production guard preserves the modeled boundary', ('guard:group-env-invalid-fails-before-use', 'boundary:closed'), ('guard-broken:group-env-invalid-fails-before-use', 'risk:boundary-broken')),
    'group-env-priority-over-hub-and-create': ('W166A model103 boundary for a valid environment group id is selected before Hub state or peer-driven creation: the anchored production guard preserves the modeled boundary', ('guard:group-env-priority-over-hub-and-create', 'boundary:closed'), ('guard-broken:group-env-priority-over-hub-and-create', 'risk:boundary-broken')),
    'group-hub-invalid-fails-before-use': ('W166A model103 boundary for malformed Hub XMTP group ids fail closed instead of falling through to group creation: the anchored production guard preserves the modeled boundary', ('guard:group-hub-invalid-fails-before-use', 'boundary:closed'), ('guard-broken:group-hub-invalid-fails-before-use', 'risk:boundary-broken')),
    'group-hub-priority-over-peer-create-and-none': ('W166A model103 boundary for a valid Hub group id wins over peer-driven creation while peers alone create and empty input yields none: the anchored production guard preserves the modeled boundary', ('guard:group-hub-priority-over-peer-create-and-none', 'boundary:closed'), ('guard-broken:group-hub-priority-over-peer-create-and-none', 'risk:boundary-broken')),
    'group-room-id-invisible-control-length-rejected-before-encoding': ('W166A model103 boundary for Hub room ids reject invisible format characters line or paragraph separators controls surrogates empty text and overlong text before percent encoding: the anchored production guard preserves the modeled boundary', ('guard:group-room-id-invisible-control-length-rejected-before-encoding', 'boundary:closed'), ('guard-broken:group-room-id-invisible-control-length-rejected-before-encoding', 'risk:boundary-broken')),
    'group-seat-peers-nonok-close-null-and-shape': ('W166A model103 boundary for seat peer fetching closes non-OK bodies and returns null unless every row carries string XMTP address and display name fields: the anchored production guard preserves the modeled boundary', ('guard:group-seat-peers-nonok-close-null-and-shape', 'boundary:closed'), ('guard-broken:group-seat-peers-nonok-close-null-and-shape', 'risk:boundary-broken')),
    'group-hub-response-validated-before-id-use': ('W166A model103 boundary for Hub group lookup throws for transport failure or malformed room JSON and accepts only null or a grammar-valid group id: the anchored production guard preserves the modeled boundary', ('guard:group-hub-response-validated-before-id-use', 'boundary:closed'), ('guard-broken:group-hub-response-validated-before-id-use', 'risk:boundary-broken')),
    'scan-cache-default-ttl-five-minutes': ('W166A model103 boundary for agent scan snapshots default to the five-minute cache lifetime: the anchored production guard preserves the modeled boundary', ('guard:scan-cache-default-ttl-five-minutes', 'boundary:closed'), ('guard-broken:scan-cache-default-ttl-five-minutes', 'risk:boundary-broken')),
    'scan-cache-invalid-ttl-fails-closed': ('W166A model103 boundary for non-finite or negative agent scan TTL values fail closed at cache construction: the anchored production guard preserves the modeled boundary', ('guard:scan-cache-invalid-ttl-fails-closed', 'boundary:closed'), ('guard-broken:scan-cache-invalid-ttl-fails-closed', 'risk:boundary-broken')),
    'scan-cache-clones-items-across-boundary': ('W166A model103 boundary for agent scan cache shallow-clones every row across input and output boundaries so top-level caller edits do not write back: the anchored production guard preserves the modeled boundary', ('guard:scan-cache-clones-items-across-boundary', 'boundary:closed'), ('guard-broken:scan-cache-clones-items-across-boundary', 'risk:boundary-broken')),
    'scan-cache-same-generation-shares-inflight': ('W166A model103 boundary for reads in the same scan generation share the existing in-flight scan and receive cloned results: the anchored production guard preserves the modeled boundary', ('guard:scan-cache-same-generation-shares-inflight', 'boundary:closed'), ('guard-broken:scan-cache-same-generation-shares-inflight', 'risk:boundary-broken')),
    'scan-cache-stale-generation-restarts-after-settle': ('W166A model103 boundary for a scan from a stale generation waits for settlement then starts a fresh scan rather than publishing old work: the anchored production guard preserves the modeled boundary', ('guard:scan-cache-stale-generation-restarts-after-settle', 'boundary:closed'), ('guard-broken:scan-cache-stale-generation-restarts-after-settle', 'risk:boundary-broken')),
    'scan-cache-current-generation-publishes-snapshot': ('W166A model103 boundary for only a scan still in the current generation publishes its snapshot completion time and agent count: the anchored production guard preserves the modeled boundary', ('guard:scan-cache-current-generation-publishes-snapshot', 'boundary:closed'), ('guard-broken:scan-cache-current-generation-publishes-snapshot', 'risk:boundary-broken')),
    'scan-cache-fresh-hit-skips-new-scan': ('W166A model103 boundary for a fresh cached snapshot is returned without starting another scan: the anchored production guard preserves the modeled boundary', ('guard:scan-cache-fresh-hit-skips-new-scan', 'boundary:closed'), ('guard-broken:scan-cache-fresh-hit-skips-new-scan', 'risk:boundary-broken')),
    'scan-cache-stale-read-returns-old-and-refreshes': ('W166A model103 boundary for stale reads refresh in the background while returning the prior cloned snapshot: the anchored production guard preserves the modeled boundary', ('guard:scan-cache-stale-read-returns-old-and-refreshes', 'boundary:closed'), ('guard-broken:scan-cache-stale-read-returns-old-and-refreshes', 'risk:boundary-broken')),
    'scan-cache-invalidate-generation-clears-snapshot': ('W166A model103 boundary for invalidation advances the scan generation and clears the snapshot while publication remains guarded by the current generation: the anchored production guard preserves the modeled boundary', ('guard:scan-cache-invalidate-generation-clears-snapshot', 'boundary:closed'), ('guard-broken:scan-cache-invalidate-generation-clears-snapshot', 'risk:boundary-broken')),
    'detected-catalog-closed-assistant-set': ('W166A model103 boundary for assistant detection is limited to the closed catalog of Claude Codex Gemini Cursor Devin OpenCode and Goose: the anchored production guard preserves the modeled boundary', ('guard:detected-catalog-closed-assistant-set', 'boundary:closed'), ('guard-broken:detected-catalog-closed-assistant-set', 'risk:boundary-broken')),
    'detected-windows-dir-key-normalized': ('W166A model103 boundary for Windows search-directory dedupe normalizes separators trims trailing separators and compares case-insensitively: the anchored production guard preserves the modeled boundary', ('guard:detected-windows-dir-key-normalized', 'boundary:closed'), ('guard-broken:detected-windows-dir-key-normalized', 'risk:boundary-broken')),
    'detected-dedupe-requires-absolute-preserves-first': ('W166A model103 boundary for search-directory dedupe drops empty and relative paths and preserves only the first absolute occurrence: the anchored production guard preserves the modeled boundary', ('guard:detected-dedupe-requires-absolute-preserves-first', 'boundary:closed'), ('guard-broken:detected-dedupe-requires-absolute-preserves-first', 'risk:boundary-broken')),
    'detected-windows-search-semicolon-and-install-dirs': ('W166A model103 boundary for Windows assistant search keeps semicolon PATH semantics and adds bounded user and system install locations: the anchored production guard preserves the modeled boundary', ('guard:detected-windows-search-semicolon-and-install-dirs', 'boundary:closed'), ('guard-broken:detected-windows-search-semicolon-and-install-dirs', 'risk:boundary-broken')),
    'detected-posix-search-expanded-path-system-bins': ('W166A model103 boundary for POSIX assistant search starts from the expanded PATH and appends only fixed system binary directories: the anchored production guard preserves the modeled boundary', ('guard:detected-posix-search-expanded-path-system-bins', 'boundary:closed'), ('guard-broken:detected-posix-search-expanded-path-system-bins', 'risk:boundary-broken')),
    'detected-executable-regular-file-xok-posix': ('W166A model103 boundary for executable detection requires a regular file and checks the execute bit on POSIX without running the file: the anchored production guard preserves the modeled boundary', ('guard:detected-executable-regular-file-xok-posix', 'boundary:closed'), ('guard-broken:detected-executable-regular-file-xok-posix', 'risk:boundary-broken')),
    'detected-windows-executable-names-fallback-lowercase': ('W166A model103 boundary for Windows executable probing includes the bare command plus lowercase PATHEXT fallbacks while POSIX keeps the exact command: the anchored production guard preserves the modeled boundary', ('guard:detected-windows-executable-names-fallback-lowercase', 'boundary:closed'), ('guard-broken:detected-windows-executable-names-fallback-lowercase', 'risk:boundary-broken')),
    'detected-results-no-path-fixed-public-shape': ('W166A model103 boundary for assistant detection results expose only catalog identity detection state command name engine and summary rather than filesystem paths: the anchored production guard preserves the modeled boundary', ('guard:detected-results-no-path-fixed-public-shape', 'boundary:closed'), ('guard-broken:detected-results-no-path-fixed-public-shape', 'risk:boundary-broken')),
    'discover-version-semver-strict-bounded': ('W166A model103 boundary for assistant versions are extracted only as strict bounded semantic versions from capped probe output: the anchored production guard preserves the modeled boundary', ('guard:discover-version-semver-strict-bounded', 'boundary:closed'), ('guard-broken:discover-version-semver-strict-bounded', 'risk:boundary-broken')),
    'discover-checked-at-calendar-validated-fallback': ('W166A model103 boundary for discovery checkedAt text must be strict calendar-valid UTC ISO input with a validated fallback and epoch last resort: the anchored production guard preserves the modeled boundary', ('guard:discover-checked-at-calendar-validated-fallback', 'boundary:closed'), ('guard-broken:discover-checked-at-calendar-validated-fallback', 'risk:boundary-broken')),
    'discover-report-fixed-order-first-duplicate': ('W166A model103 boundary for assistant discovery reports rebuild rows in fixed catalog order and keep only the first valid duplicate id: the anchored production guard preserves the modeled boundary', ('guard:discover-report-fixed-order-first-duplicate', 'boundary:closed'), ('guard-broken:discover-report-fixed-order-first-duplicate', 'risk:boundary-broken')),
    'discover-positive-timeout-fallback-floor': ('W166A model103 boundary for discovery timeout overrides must be positive finite numbers and are floored before use: the anchored production guard preserves the modeled boundary', ('guard:discover-positive-timeout-fallback-floor', 'boundary:closed'), ('guard-broken:discover-positive-timeout-fallback-floor', 'risk:boundary-broken')),
    'discover-unresolved-slots-fail-closed': ('W166A model103 boundary for assistant slots unresolved after the total discovery deadline are reported as not installed: the anchored production guard preserves the modeled boundary', ('guard:discover-unresolved-slots-fail-closed', 'boundary:closed'), ('guard-broken:discover-unresolved-slots-fail-closed', 'risk:boundary-broken')),
    'discover-scan-version-share-probe-budget': ('W166A model103 boundary for each assistant scan and version probe shares one monotonic probe budget: the anchored production guard preserves the modeled boundary', ('guard:discover-scan-version-share-probe-budget', 'boundary:closed'), ('guard-broken:discover-scan-version-share-probe-budget', 'risk:boundary-broken')),
    'discover-probe-spawn-filtered-env-no-shell': ('W166A model103 boundary for version probes spawn directly with the filtered child environment no shell POSIX detached process control and no stdin or stderr pipe: the anchored production guard preserves the modeled boundary', ('guard:discover-probe-spawn-filtered-env-no-shell', 'boundary:closed'), ('guard-broken:discover-probe-spawn-filtered-env-no-shell', 'risk:boundary-broken')),
    'discover-output-cap-terminates-close-settles': ('W166A model103 boundary for oversized version output terminates the probe while close settles with the bounded captured text or null: the anchored production guard preserves the modeled boundary', ('guard:discover-output-cap-terminates-close-settles', 'boundary:closed'), ('guard-broken:discover-output-cap-terminates-close-settles', 'risk:boundary-broken')),
    'known-magpie-rows-capped-shaped': ('W166A model103 boundary for Magpie row parsing caps rows and line length and requires the closed name model config-path shape: the anchored production guard preserves the modeled boundary', ('guard:known-magpie-rows-capped-shaped', 'boundary:closed'), ('guard-broken:known-magpie-rows-capped-shaped', 'risk:boundary-broken')),
    'known-magpie-model-normalized-provider-null': ('W166A model103 boundary for Magpie model text strips source and context decorations and normalizes provider empty dash or overlong values to unmanaged null: the anchored production guard preserves the modeled boundary', ('guard:known-magpie-model-normalized-provider-null', 'boundary:closed'), ('guard-broken:known-magpie-model-normalized-provider-null', 'risk:boundary-broken')),
    'known-magpie-key-normalized-closed-length': ('W166A model103 boundary for Magpie generated keys are lowercase hyphen-normalized nonempty and length-closed: the anchored production guard preserves the modeled boundary', ('guard:known-magpie-key-normalized-closed-length', 'boundary:closed'), ('guard-broken:known-magpie-key-normalized-closed-length', 'risk:boundary-broken')),
    'known-magpie-gateway-loopback-shape-only': ('W166A model103 boundary for Magpie gateway text is accepted only in closed localhost bare or bracketed IPv6 loopback or 127 IPv4 forms without whitespace or URL delimiters: the anchored production guard preserves the modeled boundary', ('guard:known-magpie-gateway-loopback-shape-only', 'boundary:closed'), ('guard-broken:known-magpie-gateway-loopback-shape-only', 'risk:boundary-broken')),
    'known-magpie-gateway-octet-port-bounded': ('W166A model103 boundary for Magpie gateway IPv4 octets and TCP ports are range checked before constructing the loopback /v1 URL: the anchored production guard preserves the modeled boundary', ('guard:known-magpie-gateway-octet-port-bounded', 'boundary:closed'), ('guard-broken:known-magpie-gateway-octet-port-bounded', 'risk:boundary-broken')),
    'known-magpie-managed-cli-promoted-no-duplicate': ('W166A model103 boundary for a Magpie-managed detected CLI agent is promoted to likely-ready and suppresses a duplicate gateway row: the anchored production guard preserves the modeled boundary', ('guard:known-magpie-managed-cli-promoted-no-duplicate', 'boundary:closed'), ('guard-broken:known-magpie-managed-cli-promoted-no-duplicate', 'risk:boundary-broken')),
    'known-magpie-duplicate-keys-filtered-before-return': ('W166A model103 boundary for duplicate generated Magpie keys are filtered before the local-agent list returns: the anchored production guard preserves the modeled boundary', ('guard:known-magpie-duplicate-keys-filtered-before-return', 'boundary:closed'), ('guard-broken:known-magpie-duplicate-keys-filtered-before-return', 'risk:boundary-broken')),
    'known-discovered-text-redacted-before-path-drop': ('W166A model103 boundary for discovered text is secret-redacted before display cleaning and values still carrying absolute POSIX tilde Windows or UNC paths are dropped whole: the anchored production guard preserves the modeled boundary', ('guard:known-discovered-text-redacted-before-path-drop', 'boundary:closed'), ('guard-broken:known-discovered-text-redacted-before-path-drop', 'risk:boundary-broken')),
    'server-json-strict-utf8-before-parse': ('W166A model103 boundary for helper JSON bodies are decoded with fatal UTF-8 before parsing so malformed bytes become bad_json instead of replacement text: the anchored production guard preserves the modeled boundary', ('guard:server-json-strict-utf8-before-parse', 'boundary:closed'), ('guard-broken:server-json-strict-utf8-before-parse', 'risk:boundary-broken')),
    'server-body-entry-bounds-before-routing': ('W166A model103 boundary for oversize bodies bodies on bodyless methods and transfer encoding are rejected before route dispatch: the anchored production guard preserves the modeled boundary', ('guard:server-body-entry-bounds-before-routing', 'boundary:closed'), ('guard-broken:server-body-entry-bounds-before-routing', 'risk:boundary-broken')),
    'server-owner-write-exact-loopback-owner': ('W166A model103 boundary for owner-write requests require the explicit owner header and either no browser origin or an exactly same-origin loopback origin: the anchored production guard preserves the modeled boundary', ('guard:server-owner-write-exact-loopback-owner', 'boundary:closed'), ('guard-broken:server-owner-write-exact-loopback-owner', 'risk:boundary-broken')),
    'server-discover-cache-fresh-inflight-sanitized': ('W166A model103 boundary for discovery responses use a strict short cache share in-flight probes and sanitize cross-boundary results before publication: the anchored production guard preserves the modeled boundary', ('guard:server-discover-cache-fresh-inflight-sanitized', 'boundary:closed'), ('guard-broken:server-discover-cache-fresh-inflight-sanitized', 'risk:boundary-broken')),
    'server-pair-label-validated-before-pair': ('W166A model103 boundary for pairing validates an optional device label before pairing state or the pair callback can use it: the anchored production guard preserves the modeled boundary', ('guard:server-pair-label-validated-before-pair', 'boundary:closed'), ('guard-broken:server-pair-label-validated-before-pair', 'risk:boundary-broken')),
    'server-pair-success-summary-no-paths-capability': ('W166A model103 boundary for successful pairing clears bootstrap state emits assistant summaries without filesystem paths and issues a fresh local capability: the anchored production guard preserves the modeled boundary', ('guard:server-pair-success-summary-no-paths-capability', 'boundary:closed'), ('guard-broken:server-pair-success-summary-no-paths-capability', 'risk:boundary-broken')),
    'server-install-metadata-no-path-structured-404': ('W166A model103 boundary for the install endpoint emits pathless version digest size and platform metadata and returns a structured 404 when no artifact exists: the anchored production guard preserves the modeled boundary', ('guard:server-install-metadata-no-path-structured-404', 'boundary:closed'), ('guard-broken:server-install-metadata-no-path-structured-404', 'risk:boundary-broken')),
    'server-page-csp-hashed-script-no-framing': ('W166A model103 boundary for the helper page CSP pins the exact inline script hash forbids framing and removes base-uri authority: the anchored production guard preserves the modeled boundary', ('guard:server-page-csp-hashed-script-no-framing', 'boundary:closed'), ('guard-broken:server-page-csp-hashed-script-no-framing', 'risk:boundary-broken')),
    'seat-create-via-closed-before-input-use': ('W166A model103 boundary for seat creation accepts exactly ticket or local issuance before trusting any other request field: the anchored production guard preserves the modeled boundary', ('guard:seat-create-via-closed-before-input-use', 'boundary:closed'), ('guard-broken:seat-create-via-closed-before-input-use', 'risk:boundary-broken')),
    'seat-create-agent-key-bounded-before-hub': ('W166A model103 boundary for seat agent keys are trimmed required bounded and control-free before Hub state is consulted: the anchored production guard preserves the modeled boundary', ('guard:seat-create-agent-key-bounded-before-hub', 'boundary:closed'), ('guard-broken:seat-create-agent-key-bounded-before-hub', 'risk:boundary-broken')),
    'seat-create-hub-before-agent-lookup': ('W166A model103 boundary for seat creation requires a paired Hub before local agent lookup or key generation: the anchored production guard preserves the modeled boundary', ('guard:seat-create-hub-before-agent-lookup', 'boundary:closed'), ('guard-broken:seat-create-hub-before-agent-lookup', 'risk:boundary-broken')),
    'seat-create-local-existing-late-group-durable': ('W166A model103 boundary for local idempotent seat creation matches the exact agent-room pair and durably writes back a late Hub group id: the anchored production guard preserves the modeled boundary', ('guard:seat-create-local-existing-late-group-durable', 'boundary:closed'), ('guard-broken:seat-create-local-existing-late-group-durable', 'risk:boundary-broken')),
    'seat-create-fresh-keys-before-hub-grant': ('W166A model103 boundary for every new seat generates fresh wallet and database keys and canonicalizes the address before requesting the Hub grant: the anchored production guard preserves the modeled boundary', ('guard:seat-create-fresh-keys-before-hub-grant', 'boundary:closed'), ('guard-broken:seat-create-fresh-keys-before-hub-grant', 'risk:boundary-broken')),
    'seat-create-save-failure-compensates-only-new': ('W166A model103 boundary for a failed durable seat save compensates by deleting the Hub grant only when no prior seat row existed: the anchored production guard preserves the modeled boundary', ('guard:seat-create-save-failure-compensates-only-new', 'boundary:closed'), ('guard-broken:seat-create-save-failure-compensates-only-new', 'risk:boundary-broken')),
    'seat-mode-durable-before-restart-paused-no-restart': ('W166A model103 boundary for response-mode changes are durable before restart and never restart paused or stopped seats: the anchored production guard preserves the modeled boundary', ('guard:seat-mode-durable-before-restart-paused-no-restart', 'boundary:closed'), ('guard-broken:seat-mode-durable-before-restart-paused-no-restart', 'risk:boundary-broken')),
    'seat-pause-persists-before-stop': ('W166A model103 boundary for the initial pause transition writes the paused timestamp and source durably before stopping the member process: the anchored production guard preserves the modeled boundary', ('guard:seat-pause-persists-before-stop', 'boundary:closed'), ('guard-broken:seat-pause-persists-before-stop', 'risk:boundary-broken')),
    'seat-resume-clears-before-start': ('W166A model103 boundary for when pause fields are present resume clears both fields durably before starting the member process: the anchored production guard preserves the modeled boundary', ('guard:seat-resume-clears-before-start', 'boundary:closed'), ('guard-broken:seat-resume-clears-before-start', 'risk:boundary-broken')),
    'seat-delete-hub-failure-keeps-local': ('W166A model103 boundary for a non-missing Hub delete failure throws before local removal so the seat record remains retryable: the anchored production guard preserves the modeled boundary', ('guard:seat-delete-hub-failure-keeps-local', 'boundary:closed'), ('guard-broken:seat-delete-hub-failure-keeps-local', 'risk:boundary-broken')),
    'consent-expiry-invalid-timestamp-fallsback-created-ttl': ('W166A model103 boundary for an unparsable consent expiry uses created time plus the kind TTL as its fallback clock: the anchored production guard preserves the modeled boundary', ('guard:consent-expiry-invalid-timestamp-fallsback-created-ttl', 'boundary:closed'), ('guard-broken:consent-expiry-invalid-timestamp-fallsback-created-ttl', 'risk:boundary-broken')),
    'consent-approve-revoked-expired-before-claim': ('W166A model103 boundary for approval checks requester revocation and expiry while the row is still pending before claiming approval: the anchored production guard preserves the modeled boundary', ('guard:consent-approve-revoked-expired-before-claim', 'boundary:closed'), ('guard-broken:consent-approve-revoked-expired-before-claim', 'risk:boundary-broken')),
    'consent-action-tamper-hash-account-before-execute': ('W166A model103 boundary for approved action execution refuses altered parameter hashes or account bindings before connector execution: the anchored production guard preserves the modeled boundary', ('guard:consent-action-tamper-hash-account-before-execute', 'boundary:closed'), ('guard-broken:consent-action-tamper-hash-account-before-execute', 'risk:boundary-broken')),
    'consent-action-attempt-durable-exception-uncertain': ('W166A model103 boundary for action execution first persists its attempt and connector exceptions become uncertain rather than replayable failure: the anchored production guard preserves the modeled boundary', ('guard:consent-action-attempt-durable-exception-uncertain', 'boundary:closed'), ('guard-broken:consent-action-attempt-durable-exception-uncertain', 'risk:boundary-broken')),
    'consent-receipt-persisted-before-revocation-send': ('W166A model103 boundary for action receipts are durable in outbox before the post-write revocation check and before any network send: the anchored production guard preserves the modeled boundary', ('guard:consent-receipt-persisted-before-revocation-send', 'boundary:closed'), ('guard-broken:consent-receipt-persisted-before-revocation-send', 'risk:boundary-broken')),
    'consent-refresh-preserves-result-persist-before-send': ('W166A model103 boundary for outbox grant refresh preserves the immutable result fields and persists the refreshed receipt before sending it: the anchored production guard preserves the modeled boundary', ('guard:consent-refresh-preserves-result-persist-before-send', 'boundary:closed'), ('guard-broken:consent-refresh-preserves-result-persist-before-send', 'risk:boundary-broken')),
    'consent-crash-recovery-original-hash-single-receipt': ('W166A model103 boundary for crash recovery skips rows that already have receipts and signs at most one uncertain receipt bound to the approved parameter hash: the anchored production guard preserves the modeled boundary', ('guard:consent-crash-recovery-original-hash-single-receipt', 'boundary:closed'), ('guard-broken:consent-crash-recovery-original-hash-single-receipt', 'risk:boundary-broken')),
    'consent-expire-approved-transition-before-notify-count': ('W166A model103 boundary for approved consent expiry persists the terminal transition before optional notification and counts only rows observed expired: the anchored production guard preserves the modeled boundary', ('guard:consent-expire-approved-transition-before-notify-count', 'boundary:closed'), ('guard-broken:consent-expire-approved-transition-before-notify-count', 'risk:boundary-broken')),
})

def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)

def fmt(s: S) -> str:
    return f"wave166a-member164d-discovery-consent-server-boundary[{s.case}, facts={s.facts}, outcome={s.outcome}]"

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
        action='commit the modeled Wave 166A model103 member discovery consent server boundary',
    )
