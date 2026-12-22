"""Model 66 — Wave 120D member diagnostics, subprocess, seat state, and encrypted inbox boundary.

The cases are terminal production-boundary facts anchored to the merged
production source.  Mutations remove or reorder exactly the guarded facts;
every mutation must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants

MODEL = 'wave120d-member-diagnostics-process-state-boundary'

CASE_ORDER = ('diagnostics-env-secret-values-exact-redaction',
 'diagnostics-pem-multiline-redacted',
 'diagnostics-url-query-values-redacted',
 'diagnostics-nested-error-causes-redacted',
 'diagnostics-object-sensitive-key-redacted-before-jsonl',
 'diagnostics-depth-and-array-truncated',
 'diagnostics-home-path-collapsed',
 'bridge-exec-base-env-whitelist',
 'bridge-exec-passthrough-valid-capped',
 'bridge-exec-secret-names-denied',
 'bridge-wake-key-never-crosses',
 'bridge-exec-exit-kills-process-group',
 'bridge-exec-output-utf8-byte-cap',
 'bridge-exec-abort-term-then-kill-group',
 'bridge-wake-url-policy-exact',
 'runcli-spawn-shell-free-detached-pipes',
 'runcli-abort-term-kill-group-grace',
 'runcli-normal-exit-final-group-sigkill',
 'runcli-output-copy-independent-and-bounded',
 'runcli-output-cap-kills',
 'minimal-env-safe-pass-through-path',
 'child-env-provider-whitelist',
 'engine-timeout-finite-integer-product-capped',
 'engine-unknown-kind-fails-startup',
 'legacy-model-url-key-paired-or-error',
 'seat-record-oversize-fails-before-parse',
 'seat-record-magic-keys-rejected',
 'seat-record-unknown-fields-stripped',
 'seat-record-key-address-shape-exact',
 'seat-save-serialized-atomic-private-write',
 'helper-config-private-nofollow-size-capped',
 'helper-manual-agent-shape-strict',
 'inbox-key-options-restore-bounds-before-write')


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASE_ORDER)


CASES = {'diagnostics-env-secret-values-exact-redaction': {'invariant': 'diagnostics replace exact '
                                                                'sensitive environment values '
                                                                'before writing',
                                                   'mutation': 'diagnostics-env-secret-values-exact-redaction-boundary-broken',
                                                   'mutation_why': 'mutation breaks the anchored '
                                                                   'boundary: diagnostics replace '
                                                                   'exact sensitive environment '
                                                                   'values before writing',
                                                   'expect': {'facts': ('env-secret-values',
                                                                        'longest-first',
                                                                        'exact-redacted',
                                                                        'jsonl-safe')},
                                                   'normal': {'facts': ('env-secret-values',
                                                                        'longest-first',
                                                                        'exact-redacted',
                                                                        'jsonl-safe'),
                                                              'events': ('diagnostics-env-secret-values-exact-redaction-ok',)},
                                                   'mutant': {'facts': ('env-secret-values',
                                                                        'raw-value-written'),
                                                              'events': ('mutation-diagnostics-env-secret-values-exact-redaction',)}},
 'diagnostics-pem-multiline-redacted': {'invariant': 'multiline private key blocks are redacted '
                                                     'from diagnostics',
                                        'mutation': 'diagnostics-pem-multiline-redacted-boundary-broken',
                                        'mutation_why': 'mutation breaks the anchored boundary: '
                                                        'multiline private key blocks are redacted '
                                                        'from diagnostics',
                                        'expect': {'facts': ('pem-multiline',
                                                             'redacted-private-key-pem',
                                                             'no-key-material')},
                                        'normal': {'facts': ('pem-multiline',
                                                             'redacted-private-key-pem',
                                                             'no-key-material'),
                                                   'events': ('diagnostics-pem-multiline-redacted-ok',)},
                                        'mutant': {'facts': ('pem-multiline',
                                                             'key-material-written'),
                                                   'events': ('mutation-diagnostics-pem-multiline-redacted',)}},
 'diagnostics-url-query-values-redacted': {'invariant': 'URL query parameter values are redacted '
                                                        'while keys remain diagnosable',
                                           'mutation': 'diagnostics-url-query-values-redacted-boundary-broken',
                                           'mutation_why': 'mutation breaks the anchored boundary: '
                                                           'URL query parameter values are '
                                                           'redacted while keys remain diagnosable',
                                           'expect': {'facts': ('url-query',
                                                                'values-redacted',
                                                                'keys-preserved')},
                                           'normal': {'facts': ('url-query',
                                                                'values-redacted',
                                                                'keys-preserved'),
                                                      'events': ('diagnostics-url-query-values-redacted-ok',)},
                                           'mutant': {'facts': ('url-query',
                                                                'auth-token-and-code-preserved'),
                                                      'events': ('mutation-diagnostics-url-query-values-redacted',)}},
 'diagnostics-nested-error-causes-redacted': {'invariant': 'nested Error causes and aggregate '
                                                           'errors are recursively redacted before '
                                                           'JSONL output',
                                              'mutation': 'diagnostics-nested-error-causes-redacted-boundary-broken',
                                              'mutation_why': 'mutation breaks the anchored '
                                                              'boundary: nested Error causes and '
                                                              'aggregate errors are recursively '
                                                              'redacted before JSONL output',
                                              'expect': {'facts': ('outer-error',
                                                                   'inner-cause',
                                                                   'aggregate-errors',
                                                                   'recursive-redaction')},
                                              'normal': {'facts': ('outer-error',
                                                                   'inner-cause',
                                                                   'aggregate-errors',
                                                                   'recursive-redaction'),
                                                         'events': ('diagnostics-nested-error-causes-redacted-ok',)},
                                              'mutant': {'facts': ('outer-error',
                                                                   'inner-secret-preserved'),
                                                         'events': ('mutation-diagnostics-nested-error-causes-redacted',)}},
 'diagnostics-object-sensitive-key-redacted-before-jsonl': {'invariant': 'object fields with '
                                                                         'sensitive key names are '
                                                                         'replaced before '
                                                                         'diagnostics are appended',
                                                            'mutation': 'diagnostics-object-sensitive-key-redacted-before-jsonl-boundary-broken',
                                                            'mutation_why': 'mutation breaks the '
                                                                            'anchored boundary: '
                                                                            'object fields with '
                                                                            'sensitive key names '
                                                                            'are replaced before '
                                                                            'diagnostics are '
                                                                            'appended',
                                                            'expect': {'facts': ('object-key-token',
                                                                                 'value-redacted',
                                                                                 'append-after-redaction')},
                                                            'normal': {'facts': ('object-key-token',
                                                                                 'value-redacted',
                                                                                 'append-after-redaction'),
                                                                       'events': ('diagnostics-object-sensitive-key-redacted-before-jsonl-ok',)},
                                                            'mutant': {'facts': ('object-key-token',
                                                                                 'raw-value-appended'),
                                                                       'events': ('mutation-diagnostics-object-sensitive-key-redacted-before-jsonl',)}},
 'diagnostics-depth-and-array-truncated': {'invariant': 'diagnostic objects and arrays are depth '
                                                        'and count bounded',
                                           'mutation': 'diagnostics-depth-and-array-truncated-boundary-broken',
                                           'mutation_why': 'mutation breaks the anchored boundary: '
                                                           'diagnostic objects and arrays are '
                                                           'depth and count bounded',
                                           'expect': {'facts': ('depth-limit',
                                                                'array-max20',
                                                                'object-max40',
                                                                'truncated-marker')},
                                           'normal': {'facts': ('depth-limit',
                                                                'array-max20',
                                                                'object-max40',
                                                                'truncated-marker'),
                                                      'events': ('diagnostics-depth-and-array-truncated-ok',)},
                                           'mutant': {'facts': ('unbounded-object',
                                                                'memory-amplification'),
                                                      'events': ('mutation-diagnostics-depth-and-array-truncated',)}},
 'diagnostics-home-path-collapsed': {'invariant': 'diagnostics collapse the user home path to a '
                                                  'tilde',
                                     'mutation': 'diagnostics-home-path-collapsed-boundary-broken',
                                     'mutation_why': 'mutation breaks the anchored boundary: '
                                                     'diagnostics collapse the user home path to a '
                                                     'tilde',
                                     'expect': {'facts': ('home-path',
                                                          'collapsed:~',
                                                          'no-absolute-home')},
                                     'normal': {'facts': ('home-path',
                                                          'collapsed:~',
                                                          'no-absolute-home'),
                                                'events': ('diagnostics-home-path-collapsed-ok',)},
                                     'mutant': {'facts': ('home-path', 'absolute-home-written'),
                                                'events': ('mutation-diagnostics-home-path-collapsed',)}},
 'bridge-exec-base-env-whitelist': {'invariant': 'bridge exec children start from a minimal base '
                                                 'environment whitelist',
                                    'mutation': 'bridge-exec-base-env-whitelist-boundary-broken',
                                    'mutation_why': 'mutation breaks the anchored boundary: bridge '
                                                    'exec children start from a minimal base '
                                                    'environment whitelist',
                                    'expect': {'facts': ('base-env-whitelist',
                                                         'path-home-user-lang-term-only')},
                                    'normal': {'facts': ('base-env-whitelist',
                                                         'path-home-user-lang-term-only'),
                                               'events': ('bridge-exec-base-env-whitelist-ok',)},
                                    'mutant': {'facts': ('parent-env-copied',
                                                         'hub-and-xmtp-secrets-inherited'),
                                               'events': ('mutation-bridge-exec-base-env-whitelist',)}},
 'bridge-exec-passthrough-valid-capped': {'invariant': 'bridge exec pass-through names must be '
                                                       'valid environment names and are capped at '
                                                       '32',
                                          'mutation': 'bridge-exec-passthrough-valid-capped-boundary-broken',
                                          'mutation_why': 'mutation breaks the anchored boundary: '
                                                          'bridge exec pass-through names must be '
                                                          'valid environment names and are capped '
                                                          'at 32',
                                          'expect': {'facts': ('valid-names',
                                                               'cap:32',
                                                               'control-variable-not-forwarded')},
                                          'normal': {'facts': ('valid-names',
                                                               'cap:32',
                                                               'control-variable-not-forwarded'),
                                                     'events': ('bridge-exec-passthrough-valid-capped-ok',)},
                                          'mutant': {'facts': ('invalid-names',
                                                               'unbounded-pass-through',
                                                               'control-variable-forwarded'),
                                                     'events': ('mutation-bridge-exec-passthrough-valid-capped',)}},
 'bridge-exec-secret-names-denied': {'invariant': 'bridge exec never passes XMTP Hub MAPR secret '
                                                  'or private-key environment names',
                                     'mutation': 'bridge-exec-secret-names-denied-boundary-broken',
                                     'mutation_why': 'mutation breaks the anchored boundary: '
                                                     'bridge exec never passes XMTP Hub MAPR '
                                                     'secret or private-key environment names',
                                     'expect': {'facts': ('deny-xmtp-prefix',
                                                          'deny-hub-prefix',
                                                          'deny-mapr-secret',
                                                          'deny-wallet-private-key')},
                                     'normal': {'facts': ('deny-xmtp-prefix',
                                                          'deny-hub-prefix',
                                                          'deny-mapr-secret',
                                                          'deny-wallet-private-key'),
                                                'events': ('bridge-exec-secret-names-denied-ok',)},
                                     'mutant': {'facts': ('xmtp-hub-mapr-secrets-passed',),
                                                'events': ('mutation-bridge-exec-secret-names-denied',)}},
 'bridge-wake-key-never-crosses': {'invariant': 'the wake key itself is removed from the child '
                                                'even when requested or injected',
                                   'mutation': 'bridge-wake-key-never-crosses-boundary-broken',
                                   'mutation_why': 'mutation breaks the anchored boundary: the '
                                                   'wake key itself is removed from the child even '
                                                   'when requested or injected',
                                   'expect': {'facts': ('wake-key-env',
                                                        'filtered-before-spawn',
                                                        'not-in-child-env')},
                                   'normal': {'facts': ('wake-key-env',
                                                        'filtered-before-spawn',
                                                        'not-in-child-env'),
                                              'events': ('bridge-wake-key-never-crosses-ok',)},
                                   'mutant': {'facts': ('wake-key-env',
                                                        'present-in-child-env',
                                                        'webhook-secret-leaked'),
                                              'events': ('mutation-bridge-wake-key-never-crosses',)}},
 'bridge-exec-exit-kills-process-group': {'invariant': 'normal bridge exec exit sends a final '
                                                       'SIGKILL to the child process group',
                                          'mutation': 'bridge-exec-exit-kills-process-group-boundary-broken',
                                          'mutation_why': 'mutation breaks the anchored boundary: '
                                                          'normal bridge exec exit sends a final '
                                                          'SIGKILL to the child process group',
                                          'expect': {'facts': ('child-exit',
                                                               'process-group-sigkill',
                                                               'grandchildren-closed')},
                                          'normal': {'facts': ('child-exit',
                                                               'process-group-sigkill',
                                                               'grandchildren-closed'),
                                                     'events': ('bridge-exec-exit-kills-process-group-ok',)},
                                          'mutant': {'facts': ('child-exit',
                                                               'grandchildren-inherit-pipes',
                                                               'bridge-hangs'),
                                                     'events': ('mutation-bridge-exec-exit-kills-process-group',)}},
 'bridge-exec-output-utf8-byte-cap': {'invariant': 'bridge exec replies are capped at 64 KiB '
                                                   'without splitting UTF-8 characters',
                                      'mutation': 'bridge-exec-output-utf8-byte-cap-boundary-broken',
                                      'mutation_why': 'mutation breaks the anchored boundary: '
                                                      'bridge exec replies are capped at 64 KiB '
                                                      'without splitting UTF-8 characters',
                                      'expect': {'facts': ('capture-max+1',
                                                           'utf8-prefix-64kib',
                                                           'trim-reply')},
                                      'normal': {'facts': ('capture-max+1',
                                                           'utf8-prefix-64kib',
                                                           'trim-reply'),
                                                 'events': ('bridge-exec-output-utf8-byte-cap-ok',)},
                                      'mutant': {'facts': ('unbounded-stdout',
                                                           'memory-exhaustion-or-split-character'),
                                                 'events': ('mutation-bridge-exec-output-utf8-byte-cap',)}},
 'bridge-exec-abort-term-then-kill-group': {'invariant': 'bridge exec abort or timeout escalates '
                                                         'SIGTERM to SIGKILL against the process '
                                                         'group',
                                            'mutation': 'bridge-exec-abort-term-then-kill-group-boundary-broken',
                                            'mutation_why': 'mutation breaks the anchored '
                                                            'boundary: bridge exec abort or '
                                                            'timeout escalates SIGTERM to SIGKILL '
                                                            'against the process group',
                                            'expect': {'facts': ('abort-or-timeout',
                                                                 'sigterm-group',
                                                                 'sigkill-after:100ms')},
                                            'normal': {'facts': ('abort-or-timeout',
                                                                 'sigterm-group',
                                                                 'sigkill-after:100ms'),
                                                       'events': ('bridge-exec-abort-term-then-kill-group-ok',)},
                                            'mutant': {'facts': ('abort-or-timeout',
                                                                 'child-only-signal',
                                                                 'shell-grandchildren-survive'),
                                                       'events': ('mutation-bridge-exec-abort-term-then-kill-group',)}},
 'bridge-wake-url-policy-exact': {'invariant': 'wake URLs require HTTPS or loopback HTTP and '
                                               'forbid embedded credentials',
                                  'mutation': 'bridge-wake-url-policy-exact-boundary-broken',
                                  'mutation_why': 'mutation breaks the anchored boundary: wake '
                                                  'URLs require HTTPS or loopback HTTP and forbid '
                                                  'embedded credentials',
                                  'expect': {'facts': ('https-or-loopback-http',
                                                       'no-username-password',
                                                       'url-preserved')},
                                  'normal': {'facts': ('https-or-loopback-http',
                                                       'no-username-password',
                                                       'url-preserved'),
                                             'events': ('bridge-wake-url-policy-exact-ok',)},
                                  'mutant': {'facts': ('http-remote-or-credential-url', 'accepted'),
                                             'events': ('mutation-bridge-wake-url-policy-exact',)}},
 'runcli-spawn-shell-free-detached-pipes': {'invariant': 'runCli spawns argv directly without '
                                                         'shell using pipes and a POSIX process '
                                                         'group',
                                            'mutation': 'runcli-spawn-shell-free-detached-pipes-boundary-broken',
                                            'mutation_why': 'mutation breaks the anchored '
                                                            'boundary: runCli spawns argv directly '
                                                            'without shell using pipes and a POSIX '
                                                            'process group',
                                            'expect': {'facts': ('spawn-argv',
                                                                 'shell:false',
                                                                 'detached-posix',
                                                                 'stdio-pipes')},
                                            'normal': {'facts': ('spawn-argv',
                                                                 'shell:false',
                                                                 'detached-posix',
                                                                 'stdio-pipes'),
                                                       'events': ('runcli-spawn-shell-free-detached-pipes-ok',)},
                                            'mutant': {'facts': ('shell-string',
                                                                 'process-group-shared',
                                                                 'stdio-inherit'),
                                                       'events': ('mutation-runcli-spawn-shell-free-detached-pipes',)}},
 'runcli-abort-term-kill-group-grace': {'invariant': 'runCli abort sends SIGTERM then SIGKILL to '
                                                     'the child process group after five seconds',
                                        'mutation': 'runcli-abort-term-kill-group-grace-boundary-broken',
                                        'mutation_why': 'mutation breaks the anchored boundary: '
                                                        'runCli abort sends SIGTERM then SIGKILL '
                                                        'to the child process group after five '
                                                        'seconds',
                                        'expect': {'facts': ('abort',
                                                             'sigterm-child-and-group',
                                                             'sigkill-after:5000',
                                                             'reject-abort')},
                                        'normal': {'facts': ('abort',
                                                             'sigterm-child-and-group',
                                                             'sigkill-after:5000',
                                                             'reject-abort'),
                                                   'events': ('runcli-abort-term-kill-group-grace-ok',)},
                                        'mutant': {'facts': ('abort',
                                                             'sigterm-only',
                                                             'grandchildren-survive'),
                                                   'events': ('mutation-runcli-abort-term-kill-group-grace',)}},
 'runcli-normal-exit-final-group-sigkill': {'invariant': 'runCli normal exit also closes the '
                                                         'process group so grandchildren cannot '
                                                         'hold pipes open',
                                            'mutation': 'runcli-normal-exit-final-group-sigkill-boundary-broken',
                                            'mutation_why': 'mutation breaks the anchored '
                                                            'boundary: runCli normal exit also '
                                                            'closes the process group so '
                                                            'grandchildren cannot hold pipes open',
                                            'expect': {'facts': ('exit-or-close',
                                                                 'final-group-sigkill',
                                                                 'pipes-close',
                                                                 'result-returned')},
                                            'normal': {'facts': ('exit-or-close',
                                                                 'final-group-sigkill',
                                                                 'pipes-close',
                                                                 'result-returned'),
                                                       'events': ('runcli-normal-exit-final-group-sigkill-ok',)},
                                            'mutant': {'facts': ('normal-exit',
                                                                 'grandchild-pipe-open',
                                                                 'close-never-arrives'),
                                                       'events': ('mutation-runcli-normal-exit-final-group-sigkill',)}},
 'runcli-output-copy-independent-and-bounded': {'invariant': 'runCli output copies bounded '
                                                             'independent chunks rather than '
                                                             'retaining mutable oversized buffers',
                                                'mutation': 'runcli-output-copy-independent-and-bounded-boundary-broken',
                                                'mutation_why': 'mutation breaks the anchored '
                                                                'boundary: runCli output copies '
                                                                'bounded independent chunks rather '
                                                                'than retaining mutable oversized '
                                                                'buffers',
                                                'expect': {'facts': ('copy-subarray',
                                                                     'room-bounded',
                                                                     'independent-buffer')},
                                                'normal': {'facts': ('copy-subarray',
                                                                     'room-bounded',
                                                                     'independent-buffer'),
                                                           'events': ('runcli-output-copy-independent-and-bounded-ok',)},
                                                'mutant': {'facts': ('buffer-reference',
                                                                     'oversized-retained',
                                                                     'mutation-aliasing'),
                                                           'events': ('mutation-runcli-output-copy-independent-and-bounded',)}},
 'runcli-output-cap-kills': {'invariant': 'crossing the stdout or stderr byte cap marks truncation '
                                          'and terminates the child',
                             'mutation': 'runcli-output-cap-kills-boundary-broken',
                             'mutation_why': 'mutation breaks the anchored boundary: crossing the '
                                             'stdout or stderr byte cap marks truncation and '
                                             'terminates the child',
                             'expect': {'facts': ('stdout>cap-or-stderr>cap',
                                                  'truncated:true',
                                                  'kill-called')},
                             'normal': {'facts': ('stdout>cap-or-stderr>cap',
                                                  'truncated:true',
                                                  'kill-called'),
                                        'events': ('runcli-output-cap-kills-ok',)},
                             'mutant': {'facts': ('cap-crossed',
                                                  'process-keeps-running',
                                                  'unbounded-output'),
                                        'events': ('mutation-runcli-output-cap-kills',)}},
 'minimal-env-safe-pass-through-path': {'invariant': 'minimalEnv passes only basic non-sensitive '
                                                     'variables and reconstructs PATH',
                                        'mutation': 'minimal-env-safe-pass-through-path-boundary-broken',
                                        'mutation_why': 'mutation breaks the anchored boundary: '
                                                        'minimalEnv passes only basic '
                                                        'non-sensitive variables and reconstructs '
                                                        'PATH',
                                        'expect': {'facts': ('pass-home-user-lang-term-tmp',
                                                             'path-reconstructed',
                                                             'no-api-keys')},
                                        'normal': {'facts': ('pass-home-user-lang-term-tmp',
                                                             'path-reconstructed',
                                                             'no-api-keys'),
                                                   'events': ('minimal-env-safe-pass-through-path-ok',)},
                                        'mutant': {'facts': ('copy-parent-env',
                                                             'openai-xmtp-hub-keys-passed'),
                                                   'events': ('mutation-minimal-env-safe-pass-through-path',)}},
 'child-env-provider-whitelist': {'invariant': 'provider child environments contain only that '
                                               'provider’s exact credential whitelist',
                                  'mutation': 'child-env-provider-whitelist-boundary-broken',
                                  'mutation_why': 'mutation breaks the anchored boundary: provider '
                                                  'child environments contain only that provider’s '
                                                  'exact credential whitelist',
                                  'expect': {'facts': ('claude-whitelist',
                                                       'codex-whitelist',
                                                       'gemini-whitelist',
                                                       'no-xmtp-or-hub')},
                                  'normal': {'facts': ('claude-whitelist',
                                                       'codex-whitelist',
                                                       'gemini-whitelist',
                                                       'no-xmtp-or-hub'),
                                             'events': ('child-env-provider-whitelist-ok',)},
                                  'mutant': {'facts': ('all-parent-env',
                                                       'member-secrets-leak-to-cli'),
                                             'events': ('mutation-child-env-provider-whitelist',)}},
 'engine-timeout-finite-integer-product-capped': {'invariant': 'engine timeout configuration must '
                                                               'be a positive integer no greater '
                                                               'than fifteen minutes',
                                                  'mutation': 'engine-timeout-finite-integer-product-capped-boundary-broken',
                                                  'mutation_why': 'mutation breaks the anchored '
                                                                  'boundary: engine timeout '
                                                                  'configuration must be a '
                                                                  'positive integer no greater '
                                                                  'than fifteen minutes',
                                                  'expect': {'facts': ('default:120000',
                                                                       'integer',
                                                                       '1..900000',
                                                                       'invalid-fails-startup')},
                                                  'normal': {'facts': ('default:120000',
                                                                       'integer',
                                                                       '1..900000',
                                                                       'invalid-fails-startup'),
                                                             'events': ('engine-timeout-finite-integer-product-capped-ok',)},
                                                  'mutant': {'facts': ('float-or-negative-or-huge',
                                                                       'runaway-or-zero-timeout'),
                                                             'events': ('mutation-engine-timeout-finite-integer-product-capped',)}},
 'engine-unknown-kind-fails-startup': {'invariant': 'unknown engine kinds fail startup instead of '
                                                    'silently disabling safety policy',
                                       'mutation': 'engine-unknown-kind-fails-startup-boundary-broken',
                                       'mutation_why': 'mutation breaks the anchored boundary: '
                                                       'unknown engine kinds fail startup instead '
                                                       'of silently disabling safety policy',
                                       'expect': {'facts': ('kind-unknown',
                                                            'throw',
                                                            'no-silent-fallback')},
                                       'normal': {'facts': ('kind-unknown',
                                                            'throw',
                                                            'no-silent-fallback'),
                                                  'events': ('engine-unknown-kind-fails-startup-ok',)},
                                       'mutant': {'facts': ('kind-unknown',
                                                            'listen-anyway',
                                                            'unsafe-default'),
                                                  'events': ('mutation-engine-unknown-kind-fails-startup',)}},
 'legacy-model-url-key-paired-or-error': {'invariant': 'legacy model URL and API key must be '
                                                       'configured together or startup fails',
                                          'mutation': 'legacy-model-url-key-paired-or-error-boundary-broken',
                                          'mutation_why': 'mutation breaks the anchored boundary: '
                                                          'legacy model URL and API key must be '
                                                          'configured together or startup fails',
                                          'expect': {'facts': ('url-and-key-present',
                                                               'http-model',
                                                               'or-both-absent-null')},
                                          'normal': {'facts': ('url-and-key-present',
                                                               'http-model',
                                                               'or-both-absent-null'),
                                                     'events': ('legacy-model-url-key-paired-or-error-ok',)},
                                          'mutant': {'facts': ('only-url-or-only-key',
                                                               'partial-config-runs'),
                                                     'events': ('mutation-legacy-model-url-key-paired-or-error',)}},
 'seat-record-oversize-fails-before-parse': {'invariant': 'seat records over one MiB fail closed '
                                                          'before JSON parsing or trust',
                                             'mutation': 'seat-record-oversize-fails-before-parse-boundary-broken',
                                             'mutation_why': 'mutation breaks the anchored '
                                                             'boundary: seat records over one MiB '
                                                             'fail closed before JSON parsing or '
                                                             'trust',
                                             'expect': {'facts': ('seat-record-size<=1mib',
                                                                  'oversize-rejected',
                                                                  'parse-not-trusted')},
                                             'normal': {'facts': ('seat-record-size<=1mib',
                                                                  'oversize-rejected',
                                                                  'parse-not-trusted'),
                                                        'events': ('seat-record-oversize-fails-before-parse-ok',)},
                                             'mutant': {'facts': ('oversize',
                                                                  'json-parse',
                                                                  'memory-amplification'),
                                                        'events': ('mutation-seat-record-oversize-fails-before-parse',)}},
 'seat-record-magic-keys-rejected': {'invariant': 'seat records reject prototype constructor and '
                                                  'prototype magic keys',
                                     'mutation': 'seat-record-magic-keys-rejected-boundary-broken',
                                     'mutation_why': 'mutation breaks the anchored boundary: seat '
                                                     'records reject prototype constructor and '
                                                     'prototype magic keys',
                                     'expect': {'facts': ('magic-key-present',
                                                          'seat_record_invalid',
                                                          'no-prototype-pollution')},
                                     'normal': {'facts': ('magic-key-present',
                                                          'seat_record_invalid',
                                                          'no-prototype-pollution'),
                                                'events': ('seat-record-magic-keys-rejected-ok',)},
                                     'mutant': {'facts': ('magic-key-present',
                                                          'trusted',
                                                          'prototype-pollution'),
                                                'events': ('mutation-seat-record-magic-keys-rejected',)}},
 'seat-record-unknown-fields-stripped': {'invariant': 'valid seat records are reconstructed from '
                                                      'known fields and unknown fields do not '
                                                      'enter trust',
                                         'mutation': 'seat-record-unknown-fields-stripped-boundary-broken',
                                         'mutation_why': 'mutation breaks the anchored boundary: '
                                                         'valid seat records are reconstructed '
                                                         'from known fields and unknown fields do '
                                                         'not enter trust',
                                         'expect': {'facts': ('parse',
                                                              'construct-clean-known-fields',
                                                              'unexpected-field-absent')},
                                         'normal': {'facts': ('parse',
                                                              'construct-clean-known-fields',
                                                              'unexpected-field-absent'),
                                                    'events': ('seat-record-unknown-fields-stripped-ok',)},
                                         'mutant': {'facts': ('parse',
                                                              'use-original-object',
                                                              'unexpected-field-trusted'),
                                                    'events': ('mutation-seat-record-unknown-fields-stripped',)}},
 'seat-record-key-address-shape-exact': {'invariant': 'seat record XMTP keys addresses senders '
                                                      'ports and timestamps must match exact '
                                                      'bounded shapes',
                                         'mutation': 'seat-record-key-address-shape-exact-boundary-broken',
                                         'mutation_why': 'mutation breaks the anchored boundary: '
                                                         'seat record XMTP keys addresses senders '
                                                         'ports and timestamps must match exact '
                                                         'bounded shapes',
                                         'expect': {'facts': ('wallet-key-64hex',
                                                              'db-key-64hex',
                                                              'address-40hex',
                                                              'senders<=1024',
                                                              'port-1..65535',
                                                              'valid-date')},
                                         'normal': {'facts': ('wallet-key-64hex',
                                                              'db-key-64hex',
                                                              'address-40hex',
                                                              'senders<=1024',
                                                              'port-1..65535',
                                                              'valid-date'),
                                                    'events': ('seat-record-key-address-shape-exact-ok',)},
                                         'mutant': {'facts': ('shape-loose',
                                                              'foreign-key-or-port-trusted'),
                                                    'events': ('mutation-seat-record-key-address-shape-exact',)}},
 'seat-save-serialized-atomic-private-write': {'invariant': 'seat saves validate shape serialize '
                                                            'same-file writes and use secure '
                                                            'atomic private writes',
                                               'mutation': 'seat-save-serialized-atomic-private-write-boundary-broken',
                                               'mutation_why': 'mutation breaks the anchored '
                                                               'boundary: seat saves validate '
                                                               'shape serialize same-file writes '
                                                               'and use secure atomic private '
                                                               'writes',
                                               'expect': {'facts': ('validate-seat-shape',
                                                                    'enqueue-per-file',
                                                                    'ensure-0700-dir',
                                                                    'write-json-secure-0600')},
                                               'normal': {'facts': ('validate-seat-shape',
                                                                    'enqueue-per-file',
                                                                    'ensure-0700-dir',
                                                                    'write-json-secure-0600'),
                                                          'events': ('seat-save-serialized-atomic-private-write-ok',)},
                                               'mutant': {'facts': ('concurrent-writes',
                                                                    'partial-seat-json',
                                                                    'world-readable'),
                                                          'events': ('mutation-seat-save-serialized-atomic-private-write',)}},
 'helper-config-private-nofollow-size-capped': {'invariant': 'helper config is a private no-follow '
                                                             'regular file capped at 64 KiB before '
                                                             'parsing',
                                                'mutation': 'helper-config-private-nofollow-size-capped-boundary-broken',
                                                'mutation_why': 'mutation breaks the anchored '
                                                                'boundary: helper config is a '
                                                                'private no-follow regular file '
                                                                'capped at 64 KiB before parsing',
                                                'expect': {'facts': ('lstat-no-symlink',
                                                                     'mode-private',
                                                                     'max:64kib',
                                                                     'nofollow-read',
                                                                     'parse')},
                                                'normal': {'facts': ('lstat-no-symlink',
                                                                     'mode-private',
                                                                     'max:64kib',
                                                                     'nofollow-read',
                                                                     'parse'),
                                                           'events': ('helper-config-private-nofollow-size-capped-ok',)},
                                                'mutant': {'facts': ('symlink-or-world-readable-or-oversize',
                                                                     'parse-trusted'),
                                                           'events': ('mutation-helper-config-private-nofollow-size-capped',)}},
 'helper-manual-agent-shape-strict': {'invariant': 'helper manual agents are capped strictly '
                                                   'shaped URL policy checked and cannot carry '
                                                   'inline secrets',
                                      'mutation': 'helper-manual-agent-shape-strict-boundary-broken',
                                      'mutation_why': 'mutation breaks the anchored boundary: '
                                                      'helper manual agents are capped strictly '
                                                      'shaped URL policy checked and cannot carry '
                                                      'inline secrets',
                                      'expect': {'facts': ('manualAgents<=64',
                                                           'allowed-keys-only',
                                                           'kind-exact',
                                                           'https-or-loopback',
                                                           'no-apiKey-field')},
                                      'normal': {'facts': ('manualAgents<=64',
                                                           'allowed-keys-only',
                                                           'kind-exact',
                                                           'https-or-loopback',
                                                           'no-apiKey-field'),
                                                 'events': ('helper-manual-agent-shape-strict-ok',)},
                                      'mutant': {'facts': ('manual-agent-arbitrary-keys',
                                                           'javascript-url-or-inline-secret-trusted'),
                                                 'events': ('mutation-helper-manual-agent-shape-strict',)}},
 'inbox-key-options-restore-bounds-before-write': {'invariant': 'room inbox key reads options and '
                                                                'restore batches enforce exact '
                                                                'bounds before encrypted state '
                                                                'writes',
                                                   'mutation': 'inbox-key-options-restore-bounds-before-write-boundary-broken',
                                                   'mutation_why': 'mutation breaks the anchored '
                                                                   'boundary: room inbox key reads '
                                                                   'options and restore batches '
                                                                   'enforce exact bounds before '
                                                                   'encrypted state writes',
                                                   'expect': {'facts': ('key<=128-private-nofollow',
                                                                        'retention<=2000',
                                                                        'dedupe<=4096',
                                                                        'compaction<=1024',
                                                                        'restore<=1000',
                                                                        'invalid-before-write')},
                                                   'normal': {'facts': ('key<=128-private-nofollow',
                                                                        'retention<=2000',
                                                                        'dedupe<=4096',
                                                                        'compaction<=1024',
                                                                        'restore<=1000',
                                                                        'invalid-before-write'),
                                                              'events': ('inbox-key-options-restore-bounds-before-write-ok',)},
                                                   'mutant': {'facts': ('unbounded-key-or-options-or-restore',
                                                                        'encrypted-state-write'),
                                                              'events': ('mutation-inbox-key-options-restore-bounds-before-write',)}}}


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
