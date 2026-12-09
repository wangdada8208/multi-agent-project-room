"""Model 66 — Wave 112C frontend auth recovery, XMTP unlock, and permissions boundary.

The cases are terminal production-boundary facts anchored to the merged
production source.  Mutations remove or reorder exactly the guarded facts;
every mutation must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants

MODEL = 'wave112c-frontend-auth-unlock-permissions-boundary'

CASE_ORDER = ('login-safe-next-internal-room-preserved',
 'login-safe-next-protocol-relative-rejected',
 'login-safe-next-login-loop-rejected',
 'login-google-empty-credential-no-api',
 'login-google-success-session-before-safe-next',
 'login-provider-email-disabled-method-fallback',
 'login-gis-script-singleton-timeout-reset',
 'login-otp-nfkc-digits-only',
 'login-otp-full-paste-starts-zero',
 'login-otp-ime-keydown-ignored',
 'login-submit-reentry-blocked-before-network',
 'login-wrong-password-inline-field-focus',
 'unlock-existing-vault-unlocks-not-creates',
 'unlock-new-password-min10-before-write',
 'unlock-invalid-legacy-key-no-overwrite',
 'unlock-interrupted-migration-fails-closed',
 'unlock-vault-write-readback-before-migration-finish',
 'unlock-local-open-bounded-3s',
 'unlock-inflight-attempt-reused',
 'unlock-handoff-timeout-cancels-20s',
 'unlock-slow-handoff-recovery-hint-8s',
 'unlock-cancel-generation-cancels-handoff',
 'unlock-reset-exact-word-and-ime-guard',
 'unlock-first-draft-encrypted-then-cleared',
 'unlock-diagnostics-stage-time-network-only',
 'permissions-plain-room-removal-direct',
 'permissions-encrypted-valid-address-direct',
 'permissions-encrypted-missing-address-needs-confirm',
 'permissions-hub-delete-before-group-settlement',
 'permissions-removal-failure-retry-visible',
 'permissions-role-change-confirm-cancel-focus',
 'invite-summary-tail-only',
 'invite-full-hidden-until-explicit-reveal')


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASE_ORDER)


CASES = {'login-safe-next-internal-room-preserved': {'invariant': 'login preserves an internal room next '
                                                          'path through authentication',
                                             'mutation': 'login-safe-next-internal-room-preserved-boundary-broken',
                                             'mutation_why': 'mutation breaks the anchored '
                                                             'boundary: login preserves an '
                                                             'internal room next path through '
                                                             'authentication',
                                             'expect': {'facts': ('next:/rooms/room',
                                                                  'navigate-replace:true')},
                                             'normal': {'facts': ('next:/rooms/room',
                                                                  'navigate-replace:true'),
                                                        'events': ('login-safe-next-internal-room-preserved-ok',)},
                                             'mutant': {'facts': ('next:/home',
                                                                  'invite-target-lost'),
                                                        'events': ('mutation-login-safe-next-internal-room-preserved',)}},
 'login-safe-next-protocol-relative-rejected': {'invariant': 'login rejects protocol-relative next '
                                                             'URLs',
                                                'mutation': 'login-safe-next-protocol-relative-rejected-boundary-broken',
                                                'mutation_why': 'mutation breaks the anchored '
                                                                'boundary: login rejects '
                                                                'protocol-relative next URLs',
                                                'expect': {'facts': ('raw://evil.example',
                                                                     'next:/home',
                                                                     'no-external-navigation')},
                                                'normal': {'facts': ('raw://evil.example',
                                                                     'next:/home',
                                                                     'no-external-navigation'),
                                                           'events': ('login-safe-next-protocol-relative-rejected-ok',)},
                                                'mutant': {'facts': ('raw://evil.example',
                                                                     'next://evil.example',
                                                                     'external-navigation'),
                                                           'events': ('mutation-login-safe-next-protocol-relative-rejected',)}},
 'login-safe-next-login-loop-rejected': {'invariant': 'login rejects next paths that loop back '
                                                      'into login',
                                         'mutation': 'login-safe-next-login-loop-rejected-boundary-broken',
                                         'mutation_why': 'mutation breaks the anchored boundary: '
                                                         'login rejects next paths that loop back '
                                                         'into login',
                                         'expect': {'facts': ('raw:/login?next=x', 'next:/home')},
                                         'normal': {'facts': ('raw:/login?next=x', 'next:/home'),
                                                    'events': ('login-safe-next-login-loop-rejected-ok',)},
                                         'mutant': {'facts': ('raw:/login?next=x',
                                                              'next:/login?next=x',
                                                              'loop'),
                                                    'events': ('mutation-login-safe-next-login-loop-rejected',)}},
 'login-google-empty-credential-no-api': {'invariant': 'an empty Google credential fails locally '
                                                       'without a login API call',
                                          'mutation': 'login-google-empty-credential-no-api-boundary-broken',
                                          'mutation_why': 'mutation breaks the anchored boundary: '
                                                          'an empty Google credential fails '
                                                          'locally without a login API call',
                                          'expect': {'facts': ('credential:empty',
                                                               'local-error',
                                                               'api-calls:0')},
                                          'normal': {'facts': ('credential:empty',
                                                               'local-error',
                                                               'api-calls:0'),
                                                     'events': ('login-google-empty-credential-no-api-ok',)},
                                          'mutant': {'facts': ('credential:empty',
                                                               'login-api-called'),
                                                     'events': ('mutation-login-google-empty-credential-no-api',)}},
 'login-google-success-session-before-safe-next': {'invariant': 'Google login stores the session '
                                                                'before replacing navigation to '
                                                                'the safe next path',
                                                   'mutation': 'login-google-success-session-before-safe-next-boundary-broken',
                                                   'mutation_why': 'mutation breaks the anchored '
                                                                   'boundary: Google login stores '
                                                                   'the session before replacing '
                                                                   'navigation to the safe next '
                                                                   'path',
                                                   'expect': {'facts': ('login-success',
                                                                        'set-session',
                                                                        'navigate-safe-next-replace')},
                                                   'normal': {'facts': ('login-success',
                                                                        'set-session',
                                                                        'navigate-safe-next-replace'),
                                                              'events': ('login-google-success-session-before-safe-next-ok',)},
                                                   'mutant': {'facts': ('navigate-before-session',
                                                                        'session-lost-on-reload'),
                                                              'events': ('mutation-login-google-success-session-before-safe-next',)}},
 'login-provider-email-disabled-method-fallback': {'invariant': 'provider discovery moves '
                                                                'email-only flows to password or '
                                                                'username when email is disabled',
                                                   'mutation': 'login-provider-email-disabled-method-fallback-boundary-broken',
                                                   'mutation_why': 'mutation breaks the anchored '
                                                                   'boundary: provider discovery '
                                                                   'moves email-only flows to '
                                                                   'password or username when '
                                                                   'email is disabled',
                                                   'expect': {'facts': ('email-disabled',
                                                                        'login-method-password',
                                                                        'register-method-username')},
                                                   'normal': {'facts': ('email-disabled',
                                                                        'login-method-password',
                                                                        'register-method-username'),
                                                              'events': ('login-provider-email-disabled-method-fallback-ok',)},
                                                   'mutant': {'facts': ('email-disabled',
                                                                        'email-code-still-default',
                                                                        'dead-end'),
                                                              'events': ('mutation-login-provider-email-disabled-method-fallback',)}},
 'login-gis-script-singleton-timeout-reset': {'invariant': 'Google Identity script loading is '
                                                           'singleton bounded and retriable after '
                                                           'failure',
                                              'mutation': 'login-gis-script-singleton-timeout-reset-boundary-broken',
                                              'mutation_why': 'mutation breaks the anchored '
                                                              'boundary: Google Identity script '
                                                              'loading is singleton bounded and '
                                                              'retriable after failure',
                                              'expect': {'facts': ('one-load-promise',
                                                                   'timeout:8000',
                                                                   'failure-resets-promise')},
                                              'normal': {'facts': ('one-load-promise',
                                                                   'timeout:8000',
                                                                   'failure-resets-promise'),
                                                         'events': ('login-gis-script-singleton-timeout-reset-ok',)},
                                              'mutant': {'facts': ('new-script-every-render',
                                                                   'unbounded-wait'),
                                                         'events': ('mutation-login-gis-script-singleton-timeout-reset',)}},
 'login-otp-nfkc-digits-only': {'invariant': 'OTP input normalizes full-width digits and drops '
                                             'non-digits',
                                'mutation': 'login-otp-nfkc-digits-only-boundary-broken',
                                'mutation_why': 'mutation breaks the anchored boundary: OTP input '
                                                'normalizes full-width digits and drops non-digits',
                                'expect': {'facts': ('nfkc-normalize', 'digits-only', '6-slots')},
                                'normal': {'facts': ('nfkc-normalize', 'digits-only', '6-slots'),
                                           'events': ('login-otp-nfkc-digits-only-ok',)},
                                'mutant': {'facts': ('raw-input-trusted',
                                                     'unicode-control-or-letters-accepted'),
                                           'events': ('mutation-login-otp-nfkc-digits-only',)}},
 'login-otp-full-paste-starts-zero': {'invariant': 'a complete OTP paste replaces the code from '
                                                   'slot zero regardless of target slot',
                                      'mutation': 'login-otp-full-paste-starts-zero-boundary-broken',
                                      'mutation_why': 'mutation breaks the anchored boundary: a '
                                                      'complete OTP paste replaces the code from '
                                                      'slot zero regardless of target slot',
                                      'expect': {'facts': ('paste-6-at-slot-3',
                                                           'start:0',
                                                           'slots-exact')},
                                      'normal': {'facts': ('paste-6-at-slot-3',
                                                           'start:0',
                                                           'slots-exact'),
                                                 'events': ('login-otp-full-paste-starts-zero-ok',)},
                                      'mutant': {'facts': ('paste-6-at-slot-3',
                                                           'start:3',
                                                           'digits-truncated'),
                                                 'events': ('mutation-login-otp-full-paste-starts-zero',)}},
 'login-otp-ime-keydown-ignored': {'invariant': 'OTP key handling ignores IME composition events',
                                   'mutation': 'login-otp-ime-keydown-ignored-boundary-broken',
                                   'mutation_why': 'mutation breaks the anchored boundary: OTP key '
                                                   'handling ignores IME composition events',
                                   'expect': {'facts': ('ime-composing',
                                                        'keydown-ignored',
                                                        'slot-preserved')},
                                   'normal': {'facts': ('ime-composing',
                                                        'keydown-ignored',
                                                        'slot-preserved'),
                                              'events': ('login-otp-ime-keydown-ignored-ok',)},
                                   'mutant': {'facts': ('ime-composing',
                                                        'backspace-processed',
                                                        'slot-corrupted'),
                                              'events': ('mutation-login-otp-ime-keydown-ignored',)}},
 'login-submit-reentry-blocked-before-network': {'invariant': 'a submitting login form ignores '
                                                              're-entry before validation or '
                                                              'another network request',
                                                 'mutation': 'login-submit-reentry-blocked-before-network-boundary-broken',
                                                 'mutation_why': 'mutation breaks the anchored '
                                                                 'boundary: a submitting login '
                                                                 'form ignores re-entry before '
                                                                 'validation or another network '
                                                                 'request',
                                                 'expect': {'facts': ('submitting:true',
                                                                      'return-before-validate',
                                                                      'network-calls:1')},
                                                 'normal': {'facts': ('submitting:true',
                                                                      'return-before-validate',
                                                                      'network-calls:1'),
                                                            'events': ('login-submit-reentry-blocked-before-network-ok',)},
                                                 'mutant': {'facts': ('submitting:true',
                                                                      'second-submit',
                                                                      'network-calls:2'),
                                                            'events': ('mutation-login-submit-reentry-blocked-before-network',)}},
 'login-wrong-password-inline-field-focus': {'invariant': 'wrong password errors attach to the '
                                                          'password field and move focus there',
                                             'mutation': 'login-wrong-password-inline-field-focus-boundary-broken',
                                             'mutation_why': 'mutation breaks the anchored '
                                                             'boundary: wrong password errors '
                                                             'attach to the password field and '
                                                             'move focus there',
                                             'expect': {'facts': ('wrong-password',
                                                                  'field-error:password',
                                                                  'focus-password',
                                                                  'top-error:empty')},
                                             'normal': {'facts': ('wrong-password',
                                                                  'field-error:password',
                                                                  'focus-password',
                                                                  'top-error:empty'),
                                                        'events': ('login-wrong-password-inline-field-focus-ok',)},
                                             'mutant': {'facts': ('wrong-password',
                                                                  'top-error-only',
                                                                  'focus-lost'),
                                                        'events': ('mutation-login-wrong-password-inline-field-focus',)}},
 'unlock-existing-vault-unlocks-not-creates': {'invariant': 'an existing vault is unlocked rather '
                                                            'than replaced',
                                               'mutation': 'unlock-existing-vault-unlocks-not-creates-boundary-broken',
                                               'mutation_why': 'mutation breaks the anchored '
                                                               'boundary: an existing vault is '
                                                               'unlocked rather than replaced',
                                               'expect': {'facts': ('vault-present',
                                                                    'unlock-existing',
                                                                    'no-new-key')},
                                               'normal': {'facts': ('vault-present',
                                                                    'unlock-existing',
                                                                    'no-new-key'),
                                                          'events': ('unlock-existing-vault-unlocks-not-creates-ok',)},
                                               'mutant': {'facts': ('vault-present',
                                                                    'generate-new-key',
                                                                    'old-messages-unreadable'),
                                                          'events': ('mutation-unlock-existing-vault-unlocks-not-creates',)}},
 'unlock-new-password-min10-before-write': {'invariant': 'new vault passphrases require ten '
                                                         'characters before key or storage '
                                                         'mutation',
                                            'mutation': 'unlock-new-password-min10-before-write-boundary-broken',
                                            'mutation_why': 'mutation breaks the anchored '
                                                            'boundary: new vault passphrases '
                                                            'require ten characters before key or '
                                                            'storage mutation',
                                            'expect': {'facts': ('password-length<10',
                                                                 'reject-before-generate',
                                                                 'storage-writes:0')},
                                            'normal': {'facts': ('password-length<10',
                                                                 'reject-before-generate',
                                                                 'storage-writes:0'),
                                                       'events': ('unlock-new-password-min10-before-write-ok',)},
                                            'mutant': {'facts': ('password-length<10',
                                                                 'vault-written'),
                                                       'events': ('mutation-unlock-new-password-min10-before-write',)}},
 'unlock-invalid-legacy-key-no-overwrite': {'invariant': 'an invalid legacy XMTP key is rejected '
                                                         'before overwriting identity storage',
                                            'mutation': 'unlock-invalid-legacy-key-no-overwrite-boundary-broken',
                                            'mutation_why': 'mutation breaks the anchored '
                                                            'boundary: an invalid legacy XMTP key '
                                                            'is rejected before overwriting '
                                                            'identity storage',
                                            'expect': {'facts': ('legacy-invalid',
                                                                 'reject-invalid-legacy',
                                                                 'storage-writes:0')},
                                            'normal': {'facts': ('legacy-invalid',
                                                                 'reject-invalid-legacy',
                                                                 'storage-writes:0'),
                                                       'events': ('unlock-invalid-legacy-key-no-overwrite-ok',)},
                                            'mutant': {'facts': ('legacy-invalid',
                                                                 'replace-identity',
                                                                 'old-key-lost'),
                                                       'events': ('mutation-unlock-invalid-legacy-key-no-overwrite',)}},
 'unlock-interrupted-migration-fails-closed': {'invariant': 'an interrupted legacy migration '
                                                            'without the original key fails closed',
                                               'mutation': 'unlock-interrupted-migration-fails-closed-boundary-broken',
                                               'mutation_why': 'mutation breaks the anchored '
                                                               'boundary: an interrupted legacy '
                                                               'migration without the original key '
                                                               'fails closed',
                                               'expect': {'facts': ('migration-marked',
                                                                    'legacy-missing',
                                                                    'reject-interrupted',
                                                                    'no-random-replacement')},
                                               'normal': {'facts': ('migration-marked',
                                                                    'legacy-missing',
                                                                    'reject-interrupted',
                                                                    'no-random-replacement'),
                                                          'events': ('unlock-interrupted-migration-fails-closed-ok',)},
                                               'mutant': {'facts': ('migration-marked',
                                                                    'legacy-missing',
                                                                    'random-new-identity'),
                                                          'events': ('mutation-unlock-interrupted-migration-fails-closed',)}},
 'unlock-vault-write-readback-before-migration-finish': {'invariant': 'vault creation verifies '
                                                                      'exact storage readback '
                                                                      'before finishing legacy '
                                                                      'migration',
                                                         'mutation': 'unlock-vault-write-readback-before-migration-finish-boundary-broken',
                                                         'mutation_why': 'mutation breaks the '
                                                                         'anchored boundary: vault '
                                                                         'creation verifies exact '
                                                                         'storage readback before '
                                                                         'finishing legacy '
                                                                         'migration',
                                                         'expect': {'facts': ('encrypt',
                                                                              'write-vault',
                                                                              'readback-exact',
                                                                              'finish-migration')},
                                                         'normal': {'facts': ('encrypt',
                                                                              'write-vault',
                                                                              'readback-exact',
                                                                              'finish-migration'),
                                                                    'events': ('unlock-vault-write-readback-before-migration-finish-ok',)},
                                                         'mutant': {'facts': ('write-vault',
                                                                              'no-readback',
                                                                              'finish-migration',
                                                                              'save-loss'),
                                                                    'events': ('mutation-unlock-vault-write-readback-before-migration-finish',)}},
 'unlock-local-open-bounded-3s': {'invariant': 'local vault opening is bounded by a three-second '
                                               'timeout',
                                  'mutation': 'unlock-local-open-bounded-3s-boundary-broken',
                                  'mutation_why': 'mutation breaks the anchored boundary: local '
                                                  'vault opening is bounded by a three-second '
                                                  'timeout',
                                  'expect': {'facts': ('local-open',
                                                       'race-timeout:3000',
                                                       'timer-cleared')},
                                  'normal': {'facts': ('local-open',
                                                       'race-timeout:3000',
                                                       'timer-cleared'),
                                             'events': ('unlock-local-open-bounded-3s-ok',)},
                                  'mutant': {'facts': ('local-open', 'hang-forever'),
                                             'events': ('mutation-unlock-local-open-bounded-3s',)}},
 'unlock-inflight-attempt-reused': {'invariant': 'a retry reuses the unsettled vault unlock '
                                                 'attempt instead of racing a second write',
                                    'mutation': 'unlock-inflight-attempt-reused-boundary-broken',
                                    'mutation_why': 'mutation breaks the anchored boundary: a '
                                                    'retry reuses the unsettled vault unlock '
                                                    'attempt instead of racing a second write',
                                    'expect': {'facts': ('attempt-inflight',
                                                         'retry',
                                                         'same-promise',
                                                         'vault-writes:1')},
                                    'normal': {'facts': ('attempt-inflight',
                                                         'retry',
                                                         'same-promise',
                                                         'vault-writes:1'),
                                               'events': ('unlock-inflight-attempt-reused-ok',)},
                                    'mutant': {'facts': ('attempt-inflight',
                                                         'retry',
                                                         'second-promise',
                                                         'vault-writes:2'),
                                               'events': ('mutation-unlock-inflight-attempt-reused',)}},
 'unlock-handoff-timeout-cancels-20s': {'invariant': 'a handoff timeout cancels the active room '
                                                     'connection at twenty seconds',
                                        'mutation': 'unlock-handoff-timeout-cancels-20s-boundary-broken',
                                        'mutation_why': 'mutation breaks the anchored boundary: a '
                                                        'handoff timeout cancels the active room '
                                                        'connection at twenty seconds',
                                        'expect': {'facts': ('handoff-active',
                                                             'timeout:20000',
                                                             'cancel-called',
                                                             'failed-state')},
                                        'normal': {'facts': ('handoff-active',
                                                             'timeout:20000',
                                                             'cancel-called',
                                                             'failed-state'),
                                                   'events': ('unlock-handoff-timeout-cancels-20s-ok',)},
                                        'mutant': {'facts': ('handoff-active',
                                                             'timeout',
                                                             'stream-leaks'),
                                                   'events': ('mutation-unlock-handoff-timeout-cancels-20s',)}},
 'unlock-slow-handoff-recovery-hint-8s': {'invariant': 'a slow handoff offers recovery after eight '
                                                       'seconds without cancelling early',
                                          'mutation': 'unlock-slow-handoff-recovery-hint-8s-boundary-broken',
                                          'mutation_why': 'mutation breaks the anchored boundary: '
                                                          'a slow handoff offers recovery after '
                                                          'eight seconds without cancelling early',
                                          'expect': {'facts': ('elapsed:8000',
                                                               'offer-recovery',
                                                               'handoff-still-active')},
                                          'normal': {'facts': ('elapsed:8000',
                                                               'offer-recovery',
                                                               'handoff-still-active'),
                                                     'events': ('unlock-slow-handoff-recovery-hint-8s-ok',)},
                                          'mutant': {'facts': ('elapsed:8000',
                                                               'cancel-immediately',
                                                               'or-no-recovery'),
                                                     'events': ('mutation-unlock-slow-handoff-recovery-hint-8s',)}},
 'unlock-cancel-generation-cancels-handoff': {'invariant': 'cancelling unlock increments the '
                                                           'attempt generation and cancels the '
                                                           'active handoff',
                                              'mutation': 'unlock-cancel-generation-cancels-handoff-boundary-broken',
                                              'mutation_why': 'mutation breaks the anchored '
                                                              'boundary: cancelling unlock '
                                                              'increments the attempt generation '
                                                              'and cancels the active handoff',
                                              'expect': {'facts': ('cancel',
                                                                   'generation+1',
                                                                   'active-handoff-cancelled',
                                                                   'state-idle')},
                                              'normal': {'facts': ('cancel',
                                                                   'generation+1',
                                                                   'active-handoff-cancelled',
                                                                   'state-idle'),
                                                         'events': ('unlock-cancel-generation-cancels-handoff-ok',)},
                                              'mutant': {'facts': ('cancel',
                                                                   'old-handoff-ready-later',
                                                                   'state-corrupted'),
                                                         'events': ('mutation-unlock-cancel-generation-cancels-handoff',)}},
 'unlock-reset-exact-word-and-ime-guard': {'invariant': 'destructive reset requires the exact '
                                                        'confirmation word and ignores IME Enter',
                                           'mutation': 'unlock-reset-exact-word-and-ime-guard-boundary-broken',
                                           'mutation_why': 'mutation breaks the anchored boundary: '
                                                           'destructive reset requires the exact '
                                                           'confirmation word and ignores IME '
                                                           'Enter',
                                           'expect': {'facts': ('confirm:重设-exact',
                                                                'ime-enter-ignored',
                                                                'manual-confirm-required')},
                                           'normal': {'facts': ('confirm:重设-exact',
                                                                'ime-enter-ignored',
                                                                'manual-confirm-required'),
                                                      'events': ('unlock-reset-exact-word-and-ime-guard-ok',)},
                                           'mutant': {'facts': ('confirm:any',
                                                                'ime-enter-reset',
                                                                'identity-destroyed'),
                                                      'events': ('mutation-unlock-reset-exact-word-and-ime-guard',)}},
 'unlock-first-draft-encrypted-then-cleared': {'invariant': 'the waiting first draft is encrypted '
                                                            'into the room draft store after '
                                                            'unlock and then cleared',
                                               'mutation': 'unlock-first-draft-encrypted-then-cleared-boundary-broken',
                                               'mutation_why': 'mutation breaks the anchored '
                                                               'boundary: the waiting first draft '
                                                               'is encrypted into the room draft '
                                                               'store after unlock and then '
                                                               'cleared',
                                               'expect': {'facts': ('unlock-key',
                                                                    'open-encrypted-draft',
                                                                    'save-ciphertext',
                                                                    'clear-waiting-draft')},
                                               'normal': {'facts': ('unlock-key',
                                                                    'open-encrypted-draft',
                                                                    'save-ciphertext',
                                                                    'clear-waiting-draft'),
                                                          'events': ('unlock-first-draft-encrypted-then-cleared-ok',)},
                                               'mutant': {'facts': ('waiting-draft',
                                                                    'hub-request-or-plaintext',
                                                                    'clear'),
                                                          'events': ('mutation-unlock-first-draft-encrypted-then-cleared',)}},
 'unlock-diagnostics-stage-time-network-only': {'invariant': 'unlock diagnostics contain only '
                                                             'stage timings and coarse network '
                                                             'state',
                                                'mutation': 'unlock-diagnostics-stage-time-network-only-boundary-broken',
                                                'mutation_why': 'mutation breaks the anchored '
                                                                'boundary: unlock diagnostics '
                                                                'contain only stage timings and '
                                                                'coarse network state',
                                                'expect': {'facts': ('copy-diagnostics',
                                                                     'stage-times',
                                                                     'coarse-network',
                                                                     'no-secrets-room-or-content')},
                                                'normal': {'facts': ('copy-diagnostics',
                                                                     'stage-times',
                                                                     'coarse-network',
                                                                     'no-secrets-room-or-content'),
                                                           'events': ('unlock-diagnostics-stage-time-network-only-ok',)},
                                                'mutant': {'facts': ('copy-diagnostics',
                                                                     'password-or-room-or-content-leaked'),
                                                           'events': ('mutation-unlock-diagnostics-stage-time-network-only',)}},
 'permissions-plain-room-removal-direct': {'invariant': 'plaintext room member removal does not '
                                                        'require encrypted-group confirmation',
                                           'mutation': 'permissions-plain-room-removal-direct-boundary-broken',
                                           'mutation_why': 'mutation breaks the anchored boundary: '
                                                           'plaintext room member removal does not '
                                                           'require encrypted-group confirmation',
                                           'expect': {'facts': ('transport:plaintext',
                                                                'plan:direct',
                                                                'no-group-step')},
                                           'normal': {'facts': ('transport:plaintext',
                                                                'plan:direct',
                                                                'no-group-step'),
                                                      'events': ('permissions-plain-room-removal-direct-ok',)},
                                           'mutant': {'facts': ('transport:plaintext',
                                                                'plan:needs-confirm',
                                                                'removal-blocked'),
                                                      'events': ('mutation-permissions-plain-room-removal-direct',)}},
 'permissions-encrypted-valid-address-direct': {'invariant': 'encrypted member removal with a '
                                                             'valid bound address is direct '
                                                             'hub-first revocation',
                                                'mutation': 'permissions-encrypted-valid-address-direct-boundary-broken',
                                                'mutation_why': 'mutation breaks the anchored '
                                                                'boundary: encrypted member '
                                                                'removal with a valid bound '
                                                                'address is direct hub-first '
                                                                'revocation',
                                                'expect': {'facts': ('transport:xmtp',
                                                                     'valid-address',
                                                                     'plan:direct',
                                                                     'hub-first')},
                                                'normal': {'facts': ('transport:xmtp',
                                                                     'valid-address',
                                                                     'plan:direct',
                                                                     'hub-first'),
                                                           'events': ('permissions-encrypted-valid-address-direct-ok',)},
                                                'mutant': {'facts': ('transport:xmtp',
                                                                     'valid-address',
                                                                     'plan:needs-confirm',
                                                                     'revocation-delayed'),
                                                           'events': ('mutation-permissions-encrypted-valid-address-direct',)}},
 'permissions-encrypted-missing-address-needs-confirm': {'invariant': 'encrypted removal without a '
                                                                      'valid bound address '
                                                                      'requires explicit risk '
                                                                      'confirmation',
                                                         'mutation': 'permissions-encrypted-missing-address-needs-confirm-boundary-broken',
                                                         'mutation_why': 'mutation breaks the '
                                                                         'anchored boundary: '
                                                                         'encrypted removal '
                                                                         'without a valid bound '
                                                                         'address requires '
                                                                         'explicit risk '
                                                                         'confirmation',
                                                         'expect': {'facts': ('transport:xmtp',
                                                                              'address-missing-or-invalid',
                                                                              'plan:needs-confirm')},
                                                         'normal': {'facts': ('transport:xmtp',
                                                                              'address-missing-or-invalid',
                                                                              'plan:needs-confirm'),
                                                                    'events': ('permissions-encrypted-missing-address-needs-confirm-ok',)},
                                                         'mutant': {'facts': ('transport:xmtp',
                                                                              'address-missing',
                                                                              'plan:direct',
                                                                              'unverified-group-access'),
                                                                    'events': ('mutation-permissions-encrypted-missing-address-needs-confirm',)}},
 'permissions-hub-delete-before-group-settlement': {'invariant': 'member removal terminates Hub '
                                                                 'authorization before encrypted '
                                                                 'group settlement',
                                                    'mutation': 'permissions-hub-delete-before-group-settlement-boundary-broken',
                                                    'mutation_why': 'mutation breaks the anchored '
                                                                    'boundary: member removal '
                                                                    'terminates Hub authorization '
                                                                    'before encrypted group '
                                                                    'settlement',
                                                    'expect': {'facts': ('hub-delete',
                                                                         'revoking-intent',
                                                                         'refresh',
                                                                         'settle-group')},
                                                    'normal': {'facts': ('hub-delete',
                                                                         'revoking-intent',
                                                                         'refresh',
                                                                         'settle-group'),
                                                               'events': ('permissions-hub-delete-before-group-settlement-ok',)},
                                                    'mutant': {'facts': ('settle-group',
                                                                         'hub-delete',
                                                                         'old-member-keeps-hub-access'),
                                                               'events': ('mutation-permissions-hub-delete-before-group-settlement',)}},
 'permissions-removal-failure-retry-visible': {'invariant': 'failed member removal keeps a visible '
                                                            'retry state and does not close '
                                                            'confirmation falsely',
                                               'mutation': 'permissions-removal-failure-retry-visible-boundary-broken',
                                               'mutation_why': 'mutation breaks the anchored '
                                                               'boundary: failed member removal '
                                                               'keeps a visible retry state and '
                                                               'does not close confirmation '
                                                               'falsely',
                                               'expect': {'facts': ('delete-fails',
                                                                    'state:retry',
                                                                    'error-visible',
                                                                    'confirmation-preserved')},
                                               'normal': {'facts': ('delete-fails',
                                                                    'state:retry',
                                                                    'error-visible',
                                                                    'confirmation-preserved'),
                                                          'events': ('permissions-removal-failure-retry-visible-ok',)},
                                               'mutant': {'facts': ('delete-fails',
                                                                    'state:done',
                                                                    'confirmation-closed'),
                                                          'events': ('mutation-permissions-removal-failure-retry-visible',)}},
 'permissions-role-change-confirm-cancel-focus': {'invariant': 'role changes require confirmation '
                                                               'and cancellation returns focus to '
                                                               'the role control',
                                                  'mutation': 'permissions-role-change-confirm-cancel-focus-boundary-broken',
                                                  'mutation_why': 'mutation breaks the anchored '
                                                                  'boundary: role changes require '
                                                                  'confirmation and cancellation '
                                                                  'returns focus to the role '
                                                                  'control',
                                                  'expect': {'facts': ('select-new-role',
                                                                       'confirm-inline',
                                                                       'cancel',
                                                                       'focus-role-select',
                                                                       'no-write')},
                                                  'normal': {'facts': ('select-new-role',
                                                                       'confirm-inline',
                                                                       'cancel',
                                                                       'focus-role-select',
                                                                       'no-write'),
                                                             'events': ('permissions-role-change-confirm-cancel-focus-ok',)},
                                                  'mutant': {'facts': ('select-new-role',
                                                                       'immediate-write',
                                                                       'focus-lost'),
                                                             'events': ('mutation-permissions-role-change-confirm-cancel-focus',)}},
 'invite-summary-tail-only': {'invariant': 'generated invite display exposes only host and token '
                                           'tail by default',
                              'mutation': 'invite-summary-tail-only-boundary-broken',
                              'mutation_why': 'mutation breaks the anchored boundary: generated '
                                              'invite display exposes only host and token tail by '
                                              'default',
                              'expect': {'facts': ('invite-generated',
                                                   'summary-host-tail4',
                                                   'full-token-hidden')},
                              'normal': {'facts': ('invite-generated',
                                                   'summary-host-tail4',
                                                   'full-token-hidden'),
                                         'events': ('invite-summary-tail-only-ok',)},
                              'mutant': {'facts': ('invite-generated',
                                                   'full-token-rendered-by-default'),
                                         'events': ('mutation-invite-summary-tail-only',)}},
 'invite-full-hidden-until-explicit-reveal': {'invariant': 'the full invite URL renders only after '
                                                           'the explicit reveal control and copy '
                                                           'remains a deliberate click',
                                              'mutation': 'invite-full-hidden-until-explicit-reveal-boundary-broken',
                                              'mutation_why': 'mutation breaks the anchored '
                                                              'boundary: the full invite URL '
                                                              'renders only after the explicit '
                                                              'reveal control and copy remains a '
                                                              'deliberate click',
                                              'expect': {'facts': ('full-url-hidden',
                                                                   'explicit-reveal',
                                                                   'copy-button-click')},
                                              'normal': {'facts': ('full-url-hidden',
                                                                   'explicit-reveal',
                                                                   'copy-button-click'),
                                                         'events': ('invite-full-hidden-until-explicit-reveal-ok',)},
                                              'mutant': {'facts': ('full-url-rendered-default',
                                                                   'clipboard-write-on-render'),
                                                         'events': ('mutation-invite-full-hidden-until-explicit-reveal',)}}}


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
        action="commit the modeled Wave 123A production boundary",
    )
