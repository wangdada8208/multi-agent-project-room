"""Model 66 — Wave 121D member cancellation and secure state-write cleanup boundary.

The cases are terminal production-boundary facts anchored to the merged
production source. Mutations remove or reorder exactly the guarded facts;
every mutation must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants

MODEL = 'wave121d-member-cancellation-state-write-cleanup-boundary'

CASE_ORDER = ('cloud-poll-stop-checked-before-network',
 'cloud-poll-stop-checked-after-network',
 'cloud-token-callback-stop-recheck',
 'cloud-token-adoption-before-state-transition',
 'cloud-removed-terminal-before-callback',
 'cloud-unknown-stale-unavailable-no-verify',
 'cloud-paused-or-online-exact-state',
 'cloud-checknow-coalesces-inflight',
 'cloud-stop-aborts-suspends-clears',
 'checkpoint-verifies-ledger-before-write',
 'checkpoint-secure-write-before-upload',
 'checkpoint-upload-gated-and-newer',
 'checkpoint-authorization-signal-dynamic',
 'checkpoint-upload-signal-combines-lifetime-seat',
 'checkpoint-response-closed-before-seq-advance',
 'startmember-passes-current-seat-signal',
 'secure-write-cleanup-before-new-temp',
 'secure-cleanup-name-shape-exact',
 'secure-cleanup-file-or-symlink-only',
 'secure-cleanup-age-threshold-exact')


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASE_ORDER)


CASES = {'cloud-poll-stop-checked-before-network': {'invariant': 'cloud seat polling checks the stopped '
                                                         'flag before starting a network poll',
                                            'mutation': 'cloud-poll-stop-checked-before-network-boundary-broken',
                                            'mutation_why': 'mutation breaks the anchored '
                                                            'boundary: cloud seat polling checks '
                                                            'the stopped flag before starting a '
                                                            'network poll',
                                            'expect': {'facts': ('stop-called',
                                                                 'tick-entry-check',
                                                                 'network-skipped')},
                                            'normal': {'facts': ('stop-called',
                                                                 'tick-entry-check',
                                                                 'network-skipped'),
                                                       'events': ('cloud-poll-stop-checked-before-network-ok',)},
                                            'mutant': {'facts': ('stop-called',
                                                                 'network-starts',
                                                                 'late-state-write'),
                                                       'events': ('mutation-cloud-poll-stop-checked-before-network',)}},
 'cloud-poll-stop-checked-after-network': {'invariant': 'cloud seat polling rechecks stop after '
                                                        'the network await before trusting the '
                                                        'result',
                                           'mutation': 'cloud-poll-stop-checked-after-network-boundary-broken',
                                           'mutation_why': 'mutation breaks the anchored boundary: '
                                                           'cloud seat polling rechecks stop after '
                                                           'the network await before trusting the '
                                                           'result',
                                           'expect': {'facts': ('network-returns',
                                                                'stopped',
                                                                'return-before-state')},
                                           'normal': {'facts': ('network-returns',
                                                                'stopped',
                                                                'return-before-state'),
                                                      'events': ('cloud-poll-stop-checked-after-network-ok',)},
                                           'mutant': {'facts': ('network-returns',
                                                                'stopped',
                                                                'state-applied'),
                                                      'events': ('mutation-cloud-poll-stop-checked-after-network',)}},
 'cloud-token-callback-stop-recheck': {'invariant': 'token renewal callbacks are rechecked for '
                                                    'cancellation before the renewed token is '
                                                    'adopted',
                                       'mutation': 'cloud-token-callback-stop-recheck-boundary-broken',
                                       'mutation_why': 'mutation breaks the anchored boundary: '
                                                       'token renewal callbacks are rechecked for '
                                                       'cancellation before the renewed token is '
                                                       'adopted',
                                       'expect': {'facts': ('token-renewed',
                                                            'callback-await',
                                                            'stopped',
                                                            'no-token-adopted-no-online')},
                                       'normal': {'facts': ('token-renewed',
                                                            'callback-await',
                                                            'stopped',
                                                            'no-token-adopted-no-online'),
                                                  'events': ('cloud-token-callback-stop-recheck-ok',)},
                                       'mutant': {'facts': ('token-renewed',
                                                            'callback-await',
                                                            'stopped',
                                                            'token-adopted-online'),
                                                  'events': ('mutation-cloud-token-callback-stop-recheck',)}},
 'cloud-token-adoption-before-state-transition': {'invariant': 'a live poller adopts the renewed '
                                                               'token before applying the seat '
                                                               'state transition',
                                                  'mutation': 'cloud-token-adoption-before-state-transition-boundary-broken',
                                                  'mutation_why': 'mutation breaks the anchored '
                                                                  'boundary: a live poller adopts '
                                                                  'the renewed token before '
                                                                  'applying the seat state '
                                                                  'transition',
                                                  'expect': {'facts': ('not-stopped',
                                                                       'adopt-token',
                                                                       'apply-state')},
                                                  'normal': {'facts': ('not-stopped',
                                                                       'adopt-token',
                                                                       'apply-state'),
                                                             'events': ('cloud-token-adoption-before-state-transition-ok',)},
                                                  'mutant': {'facts': ('not-stopped',
                                                                       'apply-state',
                                                                       'old-token-next-poll'),
                                                             'events': ('mutation-cloud-token-adoption-before-state-transition',)}},
 'cloud-removed-terminal-before-callback': {'invariant': 'confirmed removal marks the lease '
                                                         'revoked stops polling and clears the '
                                                         'timer before the removal callback',
                                            'mutation': 'cloud-removed-terminal-before-callback-boundary-broken',
                                            'mutation_why': 'mutation breaks the anchored '
                                                            'boundary: confirmed removal marks the '
                                                            'lease revoked stops polling and '
                                                            'clears the timer before the removal '
                                                            'callback',
                                            'expect': {'facts': ('removed',
                                                                 'lease-revoked',
                                                                 'stopped:true',
                                                                 'clear-timer',
                                                                 'on-removed')},
                                            'normal': {'facts': ('removed',
                                                                 'lease-revoked',
                                                                 'stopped:true',
                                                                 'clear-timer',
                                                                 'on-removed'),
                                                       'events': ('cloud-removed-terminal-before-callback-ok',)},
                                            'mutant': {'facts': ('removed',
                                                                 'on-removed',
                                                                 'poller-still-live',
                                                                 'resurrected'),
                                                       'events': ('mutation-cloud-removed-terminal-before-callback',)}},
 'cloud-unknown-stale-unavailable-no-verify': {'invariant': 'unknown cloud poll results only '
                                                            'expose stale leases as unavailable '
                                                            'and never verify the seat',
                                               'mutation': 'cloud-unknown-stale-unavailable-no-verify-boundary-broken',
                                               'mutation_why': 'mutation breaks the anchored '
                                                               'boundary: unknown cloud poll '
                                                               'results only expose stale leases '
                                                               'as unavailable and never verify '
                                                               'the seat',
                                               'expect': {'facts': ('unknown',
                                                                    'lease-stale',
                                                                    'publish-unavailable',
                                                                    'return-before-verify')},
                                               'normal': {'facts': ('unknown',
                                                                    'lease-stale',
                                                                    'publish-unavailable',
                                                                    'return-before-verify'),
                                                          'events': ('cloud-unknown-stale-unavailable-no-verify-ok',)},
                                               'mutant': {'facts': ('unknown',
                                                                    'verify-online',
                                                                    'availability-restored'),
                                                          'events': ('mutation-cloud-unknown-stale-unavailable-no-verify',)}},
 'cloud-paused-or-online-exact-state': {'invariant': 'paused responses suspend the lease while '
                                                     'other valid responses verify activity',
                                        'mutation': 'cloud-paused-or-online-exact-state-boundary-broken',
                                        'mutation_why': 'mutation breaks the anchored boundary: '
                                                        'paused responses suspend the lease while '
                                                        'other valid responses verify activity',
                                        'expect': {'facts': ('paused', 'suspend-paused')},
                                        'normal': {'facts': ('paused', 'suspend-paused'),
                                                   'events': ('cloud-paused-or-online-exact-state-ok',)},
                                        'mutant': {'facts': ('paused',
                                                             'verify-online',
                                                             'work-continues'),
                                                   'events': ('mutation-cloud-paused-or-online-exact-state',)}},
 'cloud-checknow-coalesces-inflight': {'invariant': 'manual and timer cloud checks reuse the '
                                                    'in-flight check promise',
                                       'mutation': 'cloud-checknow-coalesces-inflight-boundary-broken',
                                       'mutation_why': 'mutation breaks the anchored boundary: '
                                                       'manual and timer cloud checks reuse the '
                                                       'in-flight check promise',
                                       'expect': {'facts': ('check-inflight',
                                                            'second-checknow',
                                                            'same-promise',
                                                            'one-network-pass')},
                                       'normal': {'facts': ('check-inflight',
                                                            'second-checknow',
                                                            'same-promise',
                                                            'one-network-pass'),
                                                  'events': ('cloud-checknow-coalesces-inflight-ok',)},
                                       'mutant': {'facts': ('check-inflight',
                                                            'second-checknow',
                                                            'second-network-pass'),
                                                  'events': ('mutation-cloud-checknow-coalesces-inflight',)}},
 'cloud-stop-aborts-suspends-clears': {'invariant': 'stopping the cloud poller aborts network work '
                                                    'suspends availability and clears the interval',
                                       'mutation': 'cloud-stop-aborts-suspends-clears-boundary-broken',
                                       'mutation_why': 'mutation breaks the anchored boundary: '
                                                       'stopping the cloud poller aborts network '
                                                       'work suspends availability and clears the '
                                                       'interval',
                                       'expect': {'facts': ('stop',
                                                            'stopped:true',
                                                            'abort-lifetime',
                                                            'suspend-paused',
                                                            'clear-timer')},
                                       'normal': {'facts': ('stop',
                                                            'stopped:true',
                                                            'abort-lifetime',
                                                            'suspend-paused',
                                                            'clear-timer'),
                                                  'events': ('cloud-stop-aborts-suspends-clears-ok',)},
                                       'mutant': {'facts': ('stop',
                                                            'timer-live',
                                                            'network-unaborted',
                                                            'state-online'),
                                                  'events': ('mutation-cloud-stop-aborts-suspends-clears',)}},
 'checkpoint-verifies-ledger-before-write': {'invariant': 'checkpoint writing verifies the local '
                                                          'ledger and refuses untrusted heads '
                                                          'before any state write',
                                             'mutation': 'checkpoint-verifies-ledger-before-write-boundary-broken',
                                             'mutation_why': 'mutation breaks the anchored '
                                                             'boundary: checkpoint writing '
                                                             'verifies the local ledger and '
                                                             'refuses untrusted heads before any '
                                                             'state write',
                                             'expect': {'facts': ('verify-ledger',
                                                                  'bad-or-empty',
                                                                  'return-before-write')},
                                             'normal': {'facts': ('verify-ledger',
                                                                  'bad-or-empty',
                                                                  'return-before-write'),
                                                        'events': ('checkpoint-verifies-ledger-before-write-ok',)},
                                             'mutant': {'facts': ('bad-or-empty',
                                                                  'checkpoint-written',
                                                                  'corrupt-head-trusted'),
                                                        'events': ('mutation-checkpoint-verifies-ledger-before-write',)}},
 'checkpoint-secure-write-before-upload': {'invariant': 'checkpoint state is signed and securely '
                                                        'persisted before any Hub upload',
                                           'mutation': 'checkpoint-secure-write-before-upload-boundary-broken',
                                           'mutation_why': 'mutation breaks the anchored boundary: '
                                                           'checkpoint state is signed and '
                                                           'securely persisted before any Hub '
                                                           'upload',
                                           'expect': {'facts': ('sign-checkpoint',
                                                                'write-json-secure',
                                                                'hub-upload')},
                                           'normal': {'facts': ('sign-checkpoint',
                                                                'write-json-secure',
                                                                'hub-upload'),
                                                      'events': ('checkpoint-secure-write-before-upload-ok',)},
                                           'mutant': {'facts': ('hub-upload',
                                                                'write-json-secure',
                                                                'crash',
                                                                'hub-ahead-of-local'),
                                                      'events': ('mutation-checkpoint-secure-write-before-upload',)}},
 'checkpoint-upload-gated-and-newer': {'invariant': 'checkpoint upload requires cloud seat hub '
                                                    'room token and a newer head sequence',
                                       'mutation': 'checkpoint-upload-gated-and-newer-boundary-broken',
                                       'mutation_why': 'mutation breaks the anchored boundary: '
                                                       'checkpoint upload requires cloud seat hub '
                                                       'room token and a newer head sequence',
                                       'expect': {'facts': ('cloud-seat-present',
                                                            'hub-room-token-present',
                                                            'head-seq-newer',
                                                            'upload')},
                                       'normal': {'facts': ('cloud-seat-present',
                                                            'hub-room-token-present',
                                                            'head-seq-newer',
                                                            'upload'),
                                                  'events': ('checkpoint-upload-gated-and-newer-ok',)},
                                       'mutant': {'facts': ('missing-config-or-same-seq',
                                                            'duplicate-or-unauthenticated-upload'),
                                                  'events': ('mutation-checkpoint-upload-gated-and-newer',)}},
 'checkpoint-authorization-signal-dynamic': {'invariant': 'checkpoint upload reads the current '
                                                          'seat authorization signal at upload '
                                                          'time rather than capturing a stale '
                                                          'controller',
                                             'mutation': 'checkpoint-authorization-signal-dynamic-boundary-broken',
                                             'mutation_why': 'mutation breaks the anchored '
                                                             'boundary: checkpoint upload reads '
                                                             'the current seat authorization '
                                                             'signal at upload time rather than '
                                                             'capturing a stale controller',
                                             'expect': {'facts': ('upload-time',
                                                                  'authorizationSignal-called',
                                                                  'current-signal-used')},
                                             'normal': {'facts': ('upload-time',
                                                                  'authorizationSignal-called',
                                                                  'current-signal-used'),
                                                        'events': ('checkpoint-authorization-signal-dynamic-ok',)},
                                             'mutant': {'facts': ('startup-captured-signal',
                                                                  'old-seat-authorization-used'),
                                                        'events': ('mutation-checkpoint-authorization-signal-dynamic',)}},
 'checkpoint-upload-signal-combines-lifetime-seat': {'invariant': 'checkpoint upload aborts when '
                                                                  'either process lifetime or '
                                                                  'current seat authorization '
                                                                  'aborts',
                                                     'mutation': 'checkpoint-upload-signal-combines-lifetime-seat-boundary-broken',
                                                     'mutation_why': 'mutation breaks the anchored '
                                                                     'boundary: checkpoint upload '
                                                                     'aborts when either process '
                                                                     'lifetime or current seat '
                                                                     'authorization aborts',
                                                     'expect': {'facts': ('lifetime-or-authorization-abort',
                                                                          'combined-signal',
                                                                          'fetch-cancelled')},
                                                     'normal': {'facts': ('lifetime-or-authorization-abort',
                                                                          'combined-signal',
                                                                          'fetch-cancelled'),
                                                                'events': ('checkpoint-upload-signal-combines-lifetime-seat-ok',)},
                                                     'mutant': {'facts': ('lifetime-only-signal',
                                                                          'seat-cancelled',
                                                                          'fetch-outlives-seat'),
                                                                'events': ('mutation-checkpoint-upload-signal-combines-lifetime-seat',)}},
 'checkpoint-response-closed-before-seq-advance': {'invariant': 'checkpoint response bodies are '
                                                                'closed and only successful '
                                                                'responses advance the dedupe '
                                                                'watermark',
                                                   'mutation': 'checkpoint-response-closed-before-seq-advance-boundary-broken',
                                                   'mutation_why': 'mutation breaks the anchored '
                                                                   'boundary: checkpoint response '
                                                                   'bodies are closed and only '
                                                                   'successful responses advance '
                                                                   'the dedupe watermark',
                                                   'expect': {'facts': ('response',
                                                                        'close-body',
                                                                        'res-ok',
                                                                        'advance-seq')},
                                                   'normal': {'facts': ('response',
                                                                        'close-body',
                                                                        'res-ok',
                                                                        'advance-seq'),
                                                              'events': ('checkpoint-response-closed-before-seq-advance-ok',)},
                                                   'mutant': {'facts': ('response',
                                                                        'res-not-ok',
                                                                        'advance-seq',
                                                                        'checkpoint-lost'),
                                                              'events': ('mutation-checkpoint-response-closed-before-seq-advance',)}},
 'startmember-passes-current-seat-signal': {'invariant': 'member startup wires the checkpoint '
                                                         'writer to the live seat signal provider',
                                            'mutation': 'startmember-passes-current-seat-signal-boundary-broken',
                                            'mutation_why': 'mutation breaks the anchored '
                                                            'boundary: member startup wires the '
                                                            'checkpoint writer to the live seat '
                                                            'signal provider',
                                            'expect': {'facts': ('checkpoint-writer',
                                                                 'authorizationSignal:seatSignal',
                                                                 'current-seat-cancellation')},
                                            'normal': {'facts': ('checkpoint-writer',
                                                                 'authorizationSignal:seatSignal',
                                                                 'current-seat-cancellation'),
                                                       'events': ('startmember-passes-current-seat-signal-ok',)},
                                            'mutant': {'facts': ('checkpoint-writer',
                                                                 'no-authorizationSignal',
                                                                 'upload-outlives-seat-removal'),
                                                       'events': ('mutation-startmember-passes-current-seat-signal',)}},
 'secure-write-cleanup-before-new-temp': {'invariant': 'secure writes reclaim stale crash '
                                                       'leftovers before creating the next '
                                                       'temporary file',
                                          'mutation': 'secure-write-cleanup-before-new-temp-boundary-broken',
                                          'mutation_why': 'mutation breaks the anchored boundary: '
                                                          'secure writes reclaim stale crash '
                                                          'leftovers before creating the next '
                                                          'temporary file',
                                          'expect': {'facts': ('prepare-dir',
                                                               'cleanup-stale-temps',
                                                               'create-random-temp')},
                                          'normal': {'facts': ('prepare-dir',
                                                               'cleanup-stale-temps',
                                                               'create-random-temp'),
                                                     'events': ('secure-write-cleanup-before-new-temp-ok',)},
                                          'mutant': {'facts': ('create-random-temp',
                                                               'cleanup-stale-temps',
                                                               'active-temp-deleted'),
                                                     'events': ('mutation-secure-write-cleanup-before-new-temp',)}},
 'secure-cleanup-name-shape-exact': {'invariant': 'secure-write cleanup only considers temp names '
                                                  'for the same target basename and .tmp suffix',
                                     'mutation': 'secure-cleanup-name-shape-exact-boundary-broken',
                                     'mutation_why': 'mutation breaks the anchored boundary: '
                                                     'secure-write cleanup only considers temp '
                                                     'names for the same target basename and .tmp '
                                                     'suffix',
                                     'expect': {'facts': ('name-scan',
                                                          'same-basename-prefix',
                                                          'tmp-suffix',
                                                          'candidate')},
                                     'normal': {'facts': ('name-scan',
                                                          'same-basename-prefix',
                                                          'tmp-suffix',
                                                          'candidate'),
                                                'events': ('secure-cleanup-name-shape-exact-ok',)},
                                     'mutant': {'facts': ('other-target-or-suffix',
                                                          'candidate',
                                                          'wrong-file-deleted'),
                                                'events': ('mutation-secure-cleanup-name-shape-exact',)}},
 'secure-cleanup-file-or-symlink-only': {'invariant': 'secure-write cleanup removes only regular '
                                                      'files or symlinks and ignores other '
                                                      'directory entries',
                                         'mutation': 'secure-cleanup-file-or-symlink-only-boundary-broken',
                                         'mutation_why': 'mutation breaks the anchored boundary: '
                                                         'secure-write cleanup removes only '
                                                         'regular files or symlinks and ignores '
                                                         'other directory entries',
                                         'expect': {'facts': ('lstat',
                                                              'file-or-symlink',
                                                              'candidate')},
                                         'normal': {'facts': ('lstat',
                                                              'file-or-symlink',
                                                              'candidate'),
                                                    'events': ('secure-cleanup-file-or-symlink-only-ok',)},
                                         'mutant': {'facts': ('directory-or-device',
                                                              'candidate',
                                                              'removed'),
                                                    'events': ('mutation-secure-cleanup-file-or-symlink-only',)}},
 'secure-cleanup-age-threshold-exact': {'invariant': 'secure-write cleanup removes crash temp '
                                                     'files only at or beyond the twenty-four-hour '
                                                     'threshold',
                                        'mutation': 'secure-cleanup-age-threshold-exact-boundary-broken',
                                        'mutation_why': 'mutation breaks the anchored boundary: '
                                                        'secure-write cleanup removes crash temp '
                                                        'files only at or beyond the '
                                                        'twenty-four-hour threshold',
                                        'expect': {'facts': ('age>=24h', 'remove-best-effort')},
                                        'normal': {'facts': ('age>=24h', 'remove-best-effort'),
                                                   'events': ('secure-cleanup-age-threshold-exact-ok',)},
                                        'mutant': {'facts': ('age<24h',
                                                             'remove',
                                                             'fresh-writer-state-lost'),
                                                   'events': ('mutation-secure-cleanup-age-threshold-exact',)}}}


def _simulate(case: str, mutation: str) -> dict:
    return declarative_outcome(CASES, case, mutation)


def fmt(s: S) -> str:
    return f"model66[{s.case}, facts={s.facts}, outcome={s.outcome}]"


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
        action="commit the modeled Wave 121D production boundary",
    )
