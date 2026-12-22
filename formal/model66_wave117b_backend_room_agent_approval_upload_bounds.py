"""Model 66 — Wave 117B backend room, agent registry, approval, and upload boundary.

The cases are terminal production-boundary facts anchored to the merged
production source.  Mutations remove or reorder exactly the guarded facts;
every mutation must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants

MODEL = 'wave117b-backend-room-agent-approval-upload-boundary'

CASE_ORDER = ('settings-owner-lock-before-write',
 'settings-validation-before-mutation',
 'settings-version-overflow-conflict',
 'xmtp-binding-owner-lock-before-claim',
 'xmtp-binding-first-claim-atomic',
 'xmtp-binding-retry-or-conflict-fresh-snapshot',
 'xmtp-binding-predicates-exact',
 'share-xmtp-not-creatable',
 'share-read-creator-room-boundary',
 'agent-registration-postgres-row-lock',
 'agent-registration-type-exact',
 'agent-name-comparison-identity-exact',
 'agent-ambiguous-identity-rejected',
 'registration-url-local-or-policy-sanitized',
 'registry-link-conditional-rowcount-conflict',
 'agent-list-dedupe-lower-name-latest-visible',
 'approval-metadata-before-create-write',
 'approval-task-room-match-before-insert',
 'approval-decision-lock-order',
 'approval-decider-active-human-owner-member',
 'approval-xmtp-hub-decision-conflict',
 'approval-pending-claim-rowcount-rollback',
 'approval-grant-same-transaction-before-commit',
 'approval-grant-crash-leaves-pending',
 'approval-broadcast-after-commit-only',
 'grant-flush-explicit-commit-choice',
 'grant-single-use-conditional-consume',
 'grant-scope-agent-params-expiry-before-consume',
 'params-hash-key-order-independent',
 'upload-membership-rechecked-after-stream-before-commit',
 'upload-recheck-failure-removes-temp',
 'upload-commit-failure-rollback-removes-temp',
 'upload-room-path-containment-before-write',
 'upload-finalize-after-db-commit')


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASE_ORDER)


CASES = {'settings-owner-lock-before-write': {'invariant': 'room settings writes revalidate owner '
                                                   'permission at the write serialization point',
                                      'mutation': 'settings-owner-lock-before-write-boundary-broken',
                                      'mutation_why': 'mutation breaks the anchored boundary: room '
                                                      'settings writes revalidate owner permission '
                                                      'at the write serialization point',
                                      'expect': {'facts': ('lock-owner-permission',
                                                           'validate-settings',
                                                           'mutate-settings',
                                                           'commit')},
                                      'normal': {'facts': ('lock-owner-permission',
                                                           'validate-settings',
                                                           'mutate-settings',
                                                           'commit'),
                                                 'events': ('settings-owner-lock-before-write-ok',)},
                                      'mutant': {'facts': ('use-stale-owner-permission',
                                                           'validate-settings',
                                                           'mutate-settings',
                                                           'commit'),
                                                 'events': ('mutation-settings-owner-lock-before-write',)}},
 'settings-validation-before-mutation': {'invariant': 'settings schema and plaintext-carrier '
                                                      'validation complete before settings_json or '
                                                      'version mutation',
                                         'mutation': 'settings-validation-before-mutation-boundary-broken',
                                         'mutation_why': 'mutation breaks the anchored boundary: '
                                                         'settings schema and plaintext-carrier '
                                                         'validation complete before settings_json '
                                                         'or version mutation',
                                         'expect': {'facts': ('validate-settings',
                                                              'reject-bad-settings',
                                                              'assign-settings',
                                                              'increment-version',
                                                              'commit')},
                                         'normal': {'facts': ('validate-settings',
                                                              'reject-bad-settings',
                                                              'assign-settings',
                                                              'increment-version',
                                                              'commit'),
                                                    'events': ('settings-validation-before-mutation-ok',)},
                                         'mutant': {'facts': ('assign-settings',
                                                              'increment-version',
                                                              'validate-too-late',
                                                              'commit'),
                                                    'events': ('mutation-settings-validation-before-mutation',)}},
 'settings-version-overflow-conflict': {'invariant': 'settings version overflow is a 409 before '
                                                     'another write',
                                        'mutation': 'settings-version-overflow-conflict-boundary-broken',
                                        'mutation_why': 'mutation breaks the anchored boundary: '
                                                        'settings version overflow is a 409 before '
                                                        'another write',
                                        'expect': {'facts': ('version:int31-max',
                                                             'reject-409',
                                                             'writes:0')},
                                        'normal': {'facts': ('version:int31-max',
                                                             'reject-409',
                                                             'writes:0'),
                                                   'events': ('settings-version-overflow-conflict-ok',)},
                                        'mutant': {'facts': ('version:int31-max',
                                                             'overflow-accepted',
                                                             'writes:1'),
                                                   'events': ('mutation-settings-version-overflow-conflict',)}},
 'xmtp-binding-owner-lock-before-claim': {'invariant': 'XMTP binding revalidates owner permission '
                                                       'before claiming the binding',
                                          'mutation': 'xmtp-binding-owner-lock-before-claim-boundary-broken',
                                          'mutation_why': 'mutation breaks the anchored boundary: '
                                                          'XMTP binding revalidates owner '
                                                          'permission before claiming the binding',
                                          'expect': {'facts': ('lock-owner-permission',
                                                               'claim-binding',
                                                               'commit')},
                                          'normal': {'facts': ('lock-owner-permission',
                                                               'claim-binding',
                                                               'commit'),
                                                     'events': ('xmtp-binding-owner-lock-before-claim-ok',)},
                                          'mutant': {'facts': ('stale-owner-permission',
                                                               'claim-binding',
                                                               'commit'),
                                                     'events': ('mutation-xmtp-binding-owner-lock-before-claim',)}},
 'xmtp-binding-first-claim-atomic': {'invariant': 'the first XMTP group binding is claimed by one '
                                                  'conditional UPDATE',
                                     'mutation': 'xmtp-binding-first-claim-atomic-boundary-broken',
                                     'mutation_why': 'mutation breaks the anchored boundary: the '
                                                     'first XMTP group binding is claimed by one '
                                                     'conditional UPDATE',
                                     'expect': {'facts': ('where-null-binding',
                                                          'update-one-row',
                                                          'rowcount:1',
                                                          'commit')},
                                     'normal': {'facts': ('where-null-binding',
                                                          'update-one-row',
                                                          'rowcount:1',
                                                          'commit'),
                                                'events': ('xmtp-binding-first-claim-atomic-ok',)},
                                     'mutant': {'facts': ('python-read-then-write',
                                                          'update-one-row',
                                                          'commit'),
                                                'events': ('mutation-xmtp-binding-first-claim-atomic',)}},
 'xmtp-binding-retry-or-conflict-fresh-snapshot': {'invariant': 'a lost XMTP binding race is '
                                                                'reclassified on a fresh snapshot '
                                                                'as retry or conflict',
                                                   'mutation': 'xmtp-binding-retry-or-conflict-fresh-snapshot-boundary-broken',
                                                   'mutation_why': 'mutation breaks the anchored '
                                                                   'boundary: a lost XMTP binding '
                                                                   'race is reclassified on a '
                                                                   'fresh snapshot as retry or '
                                                                   'conflict',
                                                   'expect': {'facts': ('rowcount:0',
                                                                        'rollback',
                                                                        'fresh-read',
                                                                        'idempotent-or-409',
                                                                        'no-overwrite')},
                                                   'normal': {'facts': ('rowcount:0',
                                                                        'rollback',
                                                                        'fresh-read',
                                                                        'idempotent-or-409',
                                                                        'no-overwrite'),
                                                              'events': ('xmtp-binding-retry-or-conflict-fresh-snapshot-ok',)},
                                                   'mutant': {'facts': ('rowcount:0',
                                                                        'stale-read',
                                                                        'overwrite-winner'),
                                                              'events': ('mutation-xmtp-binding-retry-or-conflict-fresh-snapshot',)}},
 'xmtp-binding-predicates-exact': {'invariant': 'XMTP binding update requires xmtp transport '
                                                'active room and null prior binding',
                                   'mutation': 'xmtp-binding-predicates-exact-boundary-broken',
                                   'mutation_why': 'mutation breaks the anchored boundary: XMTP '
                                                   'binding update requires xmtp transport active '
                                                   'room and null prior binding',
                                   'expect': {'facts': ('transport:xmtp',
                                                        'active:true',
                                                        'binding:null',
                                                        'claim')},
                                   'normal': {'facts': ('transport:xmtp',
                                                        'active:true',
                                                        'binding:null',
                                                        'claim'),
                                              'events': ('xmtp-binding-predicates-exact-ok',)},
                                   'mutant': {'facts': ('transport:any',
                                                        'inactive-ok',
                                                        'binding:any',
                                                        'claim'),
                                              'events': ('mutation-xmtp-binding-predicates-exact',)}},
 'share-xmtp-not-creatable': {'invariant': 'encrypted rooms cannot create Hub read-only share '
                                           'links',
                              'mutation': 'share-xmtp-not-creatable-boundary-broken',
                              'mutation_why': 'mutation breaks the anchored boundary: encrypted '
                                              'rooms cannot create Hub read-only share links',
                              'expect': {'facts': ('transport:xmtp',
                                                   'reject-409',
                                                   'share-token-writes:0')},
                              'normal': {'facts': ('transport:xmtp',
                                                   'reject-409',
                                                   'share-token-writes:0'),
                                         'events': ('share-xmtp-not-creatable-ok',)},
                              'mutant': {'facts': ('transport:xmtp',
                                                   'share-token-created',
                                                   'writes:1'),
                                         'events': ('mutation-share-xmtp-not-creatable',)}},
 'share-read-creator-room-boundary': {'invariant': 'shared reads require an active creator with '
                                                   'current owner or member permission and an '
                                                   'active plaintext room',
                                      'mutation': 'share-read-creator-room-boundary-boundary-broken',
                                      'mutation_why': 'mutation breaks the anchored boundary: '
                                                      'shared reads require an active creator with '
                                                      'current owner or member permission and an '
                                                      'active plaintext room',
                                      'expect': {'facts': ('token-unexpired',
                                                           'creator-active',
                                                           'creator-role-owner-or-member',
                                                           'room-active',
                                                           'plaintext-messages')},
                                      'normal': {'facts': ('token-unexpired',
                                                           'creator-active',
                                                           'creator-role-owner-or-member',
                                                           'room-active',
                                                           'plaintext-messages'),
                                                 'events': ('share-read-creator-room-boundary-ok',)},
                                      'mutant': {'facts': ('token-unexpired',
                                                           'creator-removed',
                                                           'room-closed',
                                                           'messages-leaked'),
                                                 'events': ('mutation-share-read-creator-room-boundary',)}},
 'agent-registration-postgres-row-lock': {'invariant': 'agent registration serializes '
                                                       'authorization on the PostgreSQL user row '
                                                       'lock',
                                          'mutation': 'agent-registration-postgres-row-lock-boundary-broken',
                                          'mutation_why': 'mutation breaks the anchored boundary: '
                                                          'agent registration serializes '
                                                          'authorization on the PostgreSQL user '
                                                          'row lock',
                                          'expect': {'facts': ('postgresql',
                                                               'select-user-for-update',
                                                               'populate-existing',
                                                               'authorize')},
                                          'normal': {'facts': ('postgresql',
                                                               'select-user-for-update',
                                                               'populate-existing',
                                                               'authorize'),
                                                     'events': ('agent-registration-postgres-row-lock-ok',)},
                                          'mutant': {'facts': ('postgresql',
                                                               'unlocked-user-read',
                                                               'authorize'),
                                                     'events': ('mutation-agent-registration-postgres-row-lock',)}},
 'agent-registration-type-exact': {'invariant': 'only stored agent accounts may register agent '
                                                'cards',
                                   'mutation': 'agent-registration-type-exact-boundary-broken',
                                   'mutation_why': 'mutation breaks the anchored boundary: only '
                                                   'stored agent accounts may register agent cards',
                                   'expect': {'facts': ('stored-user',
                                                        'user_type:agent',
                                                        'continue')},
                                   'normal': {'facts': ('stored-user',
                                                        'user_type:agent',
                                                        'continue'),
                                              'events': ('agent-registration-type-exact-ok',)},
                                   'mutant': {'facts': ('stored-user',
                                                        'user_type:human',
                                                        'continue'),
                                              'events': ('mutation-agent-registration-type-exact',)}},
 'agent-name-comparison-identity-exact': {'invariant': 'the claimed agent name must equal the '
                                                       'authenticated username under '
                                                       'comparison_identity',
                                          'mutation': 'agent-name-comparison-identity-exact-boundary-broken',
                                          'mutation_why': 'mutation breaks the anchored boundary: '
                                                          'the claimed agent name must equal the '
                                                          'authenticated username under '
                                                          'comparison_identity',
                                          'expect': {'facts': ('comparison-identity-equal',
                                                               'authorize')},
                                          'normal': {'facts': ('comparison-identity-equal',
                                                               'authorize'),
                                                     'events': ('agent-name-comparison-identity-exact-ok',)},
                                          'mutant': {'facts': ('separator-or-case-variant-confused',
                                                               'foreign-name-authorized'),
                                                     'events': ('mutation-agent-name-comparison-identity-exact',)}},
 'agent-ambiguous-identity-rejected': {'invariant': 'ambiguous comparison identity matches reject '
                                                    'registration',
                                       'mutation': 'agent-ambiguous-identity-rejected-boundary-broken',
                                       'mutation_why': 'mutation breaks the anchored boundary: '
                                                       'ambiguous comparison identity matches '
                                                       'reject registration',
                                       'expect': {'facts': ('matches:1',
                                                            'same-user-id',
                                                            'authorize')},
                                       'normal': {'facts': ('matches:1',
                                                            'same-user-id',
                                                            'authorize'),
                                                  'events': ('agent-ambiguous-identity-rejected-ok',)},
                                       'mutant': {'facts': ('matches:2', 'ambiguous-authorized'),
                                                  'events': ('mutation-agent-ambiguous-identity-rejected',)}},
 'registration-url-local-or-policy-sanitized': {'invariant': 'agent registration accepts only the '
                                                             'exact local marker or policy-valid '
                                                             'URL and sanitizes failures',
                                                'mutation': 'registration-url-local-or-policy-sanitized-boundary-broken',
                                                'mutation_why': 'mutation breaks the anchored '
                                                                'boundary: agent registration '
                                                                'accepts only the exact local '
                                                                'marker or policy-valid URL and '
                                                                'sanitizes failures',
                                                'expect': {'facts': ('local-exact-or-policy-pass',
                                                                     'error-fixed-400',
                                                                     'no-url-echo')},
                                                'normal': {'facts': ('local-exact-or-policy-pass',
                                                                     'error-fixed-400',
                                                                     'no-url-echo'),
                                                           'events': ('registration-url-local-or-policy-sanitized-ok',)},
                                                'mutant': {'facts': ('raw-url-accepted',
                                                                     'policy-text-echoed'),
                                                           'events': ('mutation-registration-url-local-or-policy-sanitized',)}},
 'registry-link-conditional-rowcount-conflict': {'invariant': 'linking an existing agent card is a '
                                                              'conditional single-row claim with '
                                                              'conflict rollback',
                                                 'mutation': 'registry-link-conditional-rowcount-conflict-boundary-broken',
                                                 'mutation_why': 'mutation breaks the anchored '
                                                                 'boundary: linking an existing '
                                                                 'agent card is a conditional '
                                                                 'single-row claim with conflict '
                                                                 'rollback',
                                                 'expect': {'facts': ('claim-unowned-or-same-agent',
                                                                      'rowcount:1',
                                                                      'update')},
                                                 'normal': {'facts': ('claim-unowned-or-same-agent',
                                                                      'rowcount:1',
                                                                      'update'),
                                                            'events': ('registry-link-conditional-rowcount-conflict-ok',)},
                                                 'mutant': {'facts': ('claim-any-owner',
                                                                      'rowcount:0',
                                                                      'update-anyway'),
                                                            'events': ('mutation-registry-link-conditional-rowcount-conflict',)}},
 'agent-list-dedupe-lower-name-latest-visible': {'invariant': 'agent listing deduplicates '
                                                              'case-insensitive names inside one '
                                                              'ranked SQL read',
                                                 'mutation': 'agent-list-dedupe-lower-name-latest-visible-boundary-broken',
                                                 'mutation_why': 'mutation breaks the anchored '
                                                                 'boundary: agent listing '
                                                                 'deduplicates case-insensitive '
                                                                 'names inside one ranked SQL read',
                                                 'expect': {'facts': ('partition:lower-name',
                                                                      'rank-one',
                                                                      'stable-order',
                                                                      'bounded-read')},
                                                 'normal': {'facts': ('partition:lower-name',
                                                                      'rank-one',
                                                                      'stable-order',
                                                                      'bounded-read'),
                                                            'events': ('agent-list-dedupe-lower-name-latest-visible-ok',)},
                                                 'mutant': {'facts': ('read-all-history',
                                                                      'python-dedupe',
                                                                      'unbounded-read'),
                                                            'events': ('mutation-agent-list-dedupe-lower-name-latest-visible',)}},
 'approval-metadata-before-create-write': {'invariant': 'approval metadata is validated before '
                                                        'create inserts or broadcasts',
                                           'mutation': 'approval-metadata-before-create-write-boundary-broken',
                                           'mutation_why': 'mutation breaks the anchored boundary: '
                                                           'approval metadata is validated before '
                                                           'create inserts or broadcasts',
                                           'expect': {'facts': ('validate-metadata',
                                                                'insert-pending',
                                                                'commit',
                                                                'broadcast')},
                                           'normal': {'facts': ('validate-metadata',
                                                                'insert-pending',
                                                                'commit',
                                                                'broadcast'),
                                                      'events': ('approval-metadata-before-create-write-ok',)},
                                           'mutant': {'facts': ('insert-pending',
                                                                'validate-too-late',
                                                                'commit',
                                                                'broadcast'),
                                                      'events': ('mutation-approval-metadata-before-create-write',)}},
 'approval-task-room-match-before-insert': {'invariant': 'approval task metadata must belong to '
                                                         'the same room before insert',
                                            'mutation': 'approval-task-room-match-before-insert-boundary-broken',
                                            'mutation_why': 'mutation breaks the anchored '
                                                            'boundary: approval task metadata must '
                                                            'belong to the same room before insert',
                                            'expect': {'facts': ('load-task-room',
                                                                 'room-mismatch',
                                                                 'reject-before-insert',
                                                                 'writes:0')},
                                            'normal': {'facts': ('load-task-room',
                                                                 'room-mismatch',
                                                                 'reject-before-insert',
                                                                 'writes:0'),
                                                       'events': ('approval-task-room-match-before-insert-ok',)},
                                            'mutant': {'facts': ('foreign-task-room',
                                                                 'insert-approval',
                                                                 'writes:1'),
                                                       'events': ('mutation-approval-task-room-match-before-insert',)}},
 'approval-decision-lock-order': {'invariant': 'approval decisions lock the room row before the '
                                               'decider permission row',
                                  'mutation': 'approval-decision-lock-order-boundary-broken',
                                  'mutation_why': 'mutation breaks the anchored boundary: approval '
                                                  'decisions lock the room row before the decider '
                                                  'permission row',
                                  'expect': {'facts': ('lock-room',
                                                       'lock-permission',
                                                       'read-decider',
                                                       'decide')},
                                  'normal': {'facts': ('lock-room',
                                                       'lock-permission',
                                                       'read-decider',
                                                       'decide'),
                                             'events': ('approval-decision-lock-order-ok',)},
                                  'mutant': {'facts': ('lock-permission',
                                                       'lock-room',
                                                       'deadlock-inversion',
                                                       'decide'),
                                             'events': ('mutation-approval-decision-lock-order',)}},
 'approval-decider-active-human-owner-member': {'invariant': 'approval decisions require an active '
                                                             'room active human and current owner '
                                                             'or member permission',
                                                'mutation': 'approval-decider-active-human-owner-member-boundary-broken',
                                                'mutation_why': 'mutation breaks the anchored '
                                                                'boundary: approval decisions '
                                                                'require an active room active '
                                                                'human and current owner or member '
                                                                'permission',
                                                'expect': {'facts': ('room-active',
                                                                     'decider-active-human',
                                                                     'role-owner-or-member',
                                                                     'decide')},
                                                'normal': {'facts': ('room-active',
                                                                     'decider-active-human',
                                                                     'role-owner-or-member',
                                                                     'decide'),
                                                           'events': ('approval-decider-active-human-owner-member-ok',)},
                                                'mutant': {'facts': ('room-inactive',
                                                                     'decider-agent',
                                                                     'role-viewer',
                                                                     'decide'),
                                                           'events': ('mutation-approval-decider-active-human-owner-member',)}},
 'approval-xmtp-hub-decision-conflict': {'invariant': 'Hub plaintext approval decisions fail '
                                                      'closed for XMTP rooms',
                                         'mutation': 'approval-xmtp-hub-decision-conflict-boundary-broken',
                                         'mutation_why': 'mutation breaks the anchored boundary: '
                                                         'Hub plaintext approval decisions fail '
                                                         'closed for XMTP rooms',
                                         'expect': {'facts': ('enforce-hub',
                                                              'transport:xmtp',
                                                              'conflict-body-not-on-hub',
                                                              'writes:0')},
                                         'normal': {'facts': ('enforce-hub',
                                                              'transport:xmtp',
                                                              'conflict-body-not-on-hub',
                                                              'writes:0'),
                                                    'events': ('approval-xmtp-hub-decision-conflict-ok',)},
                                         'mutant': {'facts': ('enforce-hub',
                                                              'transport:xmtp',
                                                              'plaintext-decision-written'),
                                                    'events': ('mutation-approval-xmtp-hub-decision-conflict',)}},
 'approval-pending-claim-rowcount-rollback': {'invariant': 'approval terminal state is claimed '
                                                           'pending-only and rowcount failure '
                                                           'rolls back',
                                              'mutation': 'approval-pending-claim-rowcount-rollback-boundary-broken',
                                              'mutation_why': 'mutation breaks the anchored '
                                                              'boundary: approval terminal state '
                                                              'is claimed pending-only and '
                                                              'rowcount failure rolls back',
                                              'expect': {'facts': ('update-where-pending',
                                                                   'rowcount:1',
                                                                   'terminal')},
                                              'normal': {'facts': ('update-where-pending',
                                                                   'rowcount:1',
                                                                   'terminal'),
                                                         'events': ('approval-pending-claim-rowcount-rollback-ok',)},
                                              'mutant': {'facts': ('update-unconditional',
                                                                   'rowcount:0',
                                                                   'terminal-anyway'),
                                                         'events': ('mutation-approval-pending-claim-rowcount-rollback',)}},
 'approval-grant-same-transaction-before-commit': {'invariant': 'approved terminal state and '
                                                                'ActionGrant insertion commit '
                                                                'atomically in one transaction',
                                                   'mutation': 'approval-grant-same-transaction-before-commit-boundary-broken',
                                                   'mutation_why': 'mutation breaks the anchored '
                                                                   'boundary: approved terminal '
                                                                   'state and ActionGrant '
                                                                   'insertion commit atomically in '
                                                                   'one transaction',
                                                   'expect': {'facts': ('claim-approved',
                                                                        'issue-grant-commit-false',
                                                                        'one-commit',
                                                                        'broadcast-after')},
                                                   'normal': {'facts': ('claim-approved',
                                                                        'issue-grant-commit-false',
                                                                        'one-commit',
                                                                        'broadcast-after'),
                                                              'events': ('approval-grant-same-transaction-before-commit-ok',)},
                                                   'mutant': {'facts': ('commit-approval',
                                                                        'issue-grant-later',
                                                                        'partial-approved-no-grant'),
                                                              'events': ('mutation-approval-grant-same-transaction-before-commit',)}},
 'approval-grant-crash-leaves-pending': {'invariant': 'a grant insertion crash before the shared '
                                                      'commit leaves the approval pending with no '
                                                      'grant',
                                         'mutation': 'approval-grant-crash-leaves-pending-boundary-broken',
                                         'mutation_why': 'mutation breaks the anchored boundary: a '
                                                         'grant insertion crash before the shared '
                                                         'commit leaves the approval pending with '
                                                         'no grant',
                                         'expect': {'facts': ('grant-crash',
                                                              'rollback',
                                                              'approval-pending',
                                                              'grants:0')},
                                         'normal': {'facts': ('grant-crash',
                                                              'rollback',
                                                              'approval-pending',
                                                              'grants:0'),
                                                    'events': ('approval-grant-crash-leaves-pending-ok',)},
                                         'mutant': {'facts': ('grant-crash',
                                                              'approval-approved',
                                                              'grants:0',
                                                              'partial-commit'),
                                                    'events': ('mutation-approval-grant-crash-leaves-pending',)}},
 'approval-broadcast-after-commit-only': {'invariant': 'approval update and system frames are '
                                                       'broadcast only after the decision '
                                                       'transaction commits',
                                          'mutation': 'approval-broadcast-after-commit-only-boundary-broken',
                                          'mutation_why': 'mutation breaks the anchored boundary: '
                                                          'approval update and system frames are '
                                                          'broadcast only after the decision '
                                                          'transaction commits',
                                          'expect': {'facts': ('commit',
                                                               'log-decision',
                                                               'broadcast-approval',
                                                               'broadcast-system')},
                                          'normal': {'facts': ('commit',
                                                               'log-decision',
                                                               'broadcast-approval',
                                                               'broadcast-system'),
                                                     'events': ('approval-broadcast-after-commit-only-ok',)},
                                          'mutant': {'facts': ('broadcast-approval',
                                                               'commit',
                                                               'crash',
                                                               'clients-saw-uncommitted'),
                                                     'events': ('mutation-approval-broadcast-after-commit-only',)}},
 'grant-flush-explicit-commit-choice': {'invariant': 'issue_action_grant flushes the row and '
                                                     'commits only when its explicit commit mode '
                                                     'asks',
                                        'mutation': 'grant-flush-explicit-commit-choice-boundary-broken',
                                        'mutation_why': 'mutation breaks the anchored boundary: '
                                                        'issue_action_grant flushes the row and '
                                                        'commits only when its explicit commit '
                                                        'mode asks',
                                        'expect': {'facts': ('add-grant',
                                                             'flush',
                                                             'commit:false',
                                                             'caller-atomic')},
                                        'normal': {'facts': ('add-grant',
                                                             'flush',
                                                             'commit:false',
                                                             'caller-atomic'),
                                                   'events': ('grant-flush-explicit-commit-choice-ok',)},
                                        'mutant': {'facts': ('add-grant',
                                                             'commit:true-inside-decision',
                                                             'partial-window'),
                                                   'events': ('mutation-grant-flush-explicit-commit-choice',)}},
 'grant-single-use-conditional-consume': {'invariant': 'ActionGrant consumption is one conditional '
                                                       'update on an unconsumed row',
                                          'mutation': 'grant-single-use-conditional-consume-boundary-broken',
                                          'mutation_why': 'mutation breaks the anchored boundary: '
                                                          'ActionGrant consumption is one '
                                                          'conditional update on an unconsumed row',
                                          'expect': {'facts': ('check-unconsumed',
                                                               'update-where-null',
                                                               'rowcount:1',
                                                               'consume-once')},
                                          'normal': {'facts': ('check-unconsumed',
                                                               'update-where-null',
                                                               'rowcount:1',
                                                               'consume-once'),
                                                     'events': ('grant-single-use-conditional-consume-ok',)},
                                          'mutant': {'facts': ('pre-check-only',
                                                               'two-consumers',
                                                               'rowcount-ignored',
                                                               'consume-twice'),
                                                     'events': ('mutation-grant-single-use-conditional-consume',)}},
 'grant-scope-agent-params-expiry-before-consume': {'invariant': 'grant expiry scope recipient and '
                                                                 'params hash all pass before '
                                                                 'consumption',
                                                    'mutation': 'grant-scope-agent-params-expiry-before-consume-boundary-broken',
                                                    'mutation_why': 'mutation breaks the anchored '
                                                                    'boundary: grant expiry scope '
                                                                    'recipient and params hash all '
                                                                    'pass before consumption',
                                                    'expect': {'facts': ('not-expired',
                                                                         'scope-exact',
                                                                         'recipient-exact',
                                                                         'params-hash-exact',
                                                                         'consume')},
                                                    'normal': {'facts': ('not-expired',
                                                                         'scope-exact',
                                                                         'recipient-exact',
                                                                         'params-hash-exact',
                                                                         'consume'),
                                                               'events': ('grant-scope-agent-params-expiry-before-consume-ok',)},
                                                    'mutant': {'facts': ('expired-or-scope-or-recipient-or-params-wrong',
                                                                         'consume'),
                                                               'events': ('mutation-grant-scope-agent-params-expiry-before-consume',)}},
 'params-hash-key-order-independent': {'invariant': 'ActionGrant params hashes are deterministic '
                                                    'across JSON object key order',
                                       'mutation': 'params-hash-key-order-independent-boundary-broken',
                                       'mutation_why': 'mutation breaks the anchored boundary: '
                                                       'ActionGrant params hashes are '
                                                       'deterministic across JSON object key order',
                                       'expect': {'facts': ('json-sort-keys',
                                                            'sha256',
                                                            'same-hash-reordered-keys')},
                                       'normal': {'facts': ('json-sort-keys',
                                                            'sha256',
                                                            'same-hash-reordered-keys'),
                                                  'events': ('params-hash-key-order-independent-ok',)},
                                       'mutant': {'facts': ('insertion-order-hash',
                                                            'different-hash-reordered-keys'),
                                                  'events': ('mutation-params-hash-key-order-independent',)}},
 'upload-membership-rechecked-after-stream-before-commit': {'invariant': 'file upload membership '
                                                                         'is rechecked after '
                                                                         'streaming before any '
                                                                         'database commit',
                                                            'mutation': 'upload-membership-rechecked-after-stream-before-commit-boundary-broken',
                                                            'mutation_why': 'mutation breaks the '
                                                                            'anchored boundary: '
                                                                            'file upload '
                                                                            'membership is '
                                                                            'rechecked after '
                                                                            'streaming before any '
                                                                            'database commit',
                                                            'expect': {'facts': ('initial-member-check',
                                                                                 'stream-temp',
                                                                                 'recheck-member-lock',
                                                                                 'db-commit')},
                                                            'normal': {'facts': ('initial-member-check',
                                                                                 'stream-temp',
                                                                                 'recheck-member-lock',
                                                                                 'db-commit'),
                                                                       'events': ('upload-membership-rechecked-after-stream-before-commit-ok',)},
                                                            'mutant': {'facts': ('initial-member-check',
                                                                                 'stream-temp',
                                                                                 'stale-member',
                                                                                 'db-commit'),
                                                                       'events': ('mutation-upload-membership-rechecked-after-stream-before-commit',)}},
 'upload-recheck-failure-removes-temp': {'invariant': 'a failed post-stream membership recheck '
                                                      'deletes the temporary upload before raising',
                                         'mutation': 'upload-recheck-failure-removes-temp-boundary-broken',
                                         'mutation_why': 'mutation breaks the anchored boundary: a '
                                                         'failed post-stream membership recheck '
                                                         'deletes the temporary upload before '
                                                         'raising',
                                         'expect': {'facts': ('recheck-fails',
                                                              'unlink-temp',
                                                              'raise',
                                                              'db-writes:0',
                                                              'disk-files:0')},
                                         'normal': {'facts': ('recheck-fails',
                                                              'unlink-temp',
                                                              'raise',
                                                              'db-writes:0',
                                                              'disk-files:0'),
                                                    'events': ('upload-recheck-failure-removes-temp-ok',)},
                                         'mutant': {'facts': ('recheck-fails',
                                                              'temp-left',
                                                              'db-writes:0'),
                                                    'events': ('mutation-upload-recheck-failure-removes-temp',)}},
 'upload-commit-failure-rollback-removes-temp': {'invariant': 'a database commit failure rolls '
                                                              'back and deletes the temporary '
                                                              'upload before finalization',
                                                 'mutation': 'upload-commit-failure-rollback-removes-temp-boundary-broken',
                                                 'mutation_why': 'mutation breaks the anchored '
                                                                 'boundary: a database commit '
                                                                 'failure rolls back and deletes '
                                                                 'the temporary upload before '
                                                                 'finalization',
                                                 'expect': {'facts': ('commit-error',
                                                                      'rollback',
                                                                      'unlink-temp',
                                                                      'no-finalize')},
                                                 'normal': {'facts': ('commit-error',
                                                                      'rollback',
                                                                      'unlink-temp',
                                                                      'no-finalize'),
                                                            'events': ('upload-commit-failure-rollback-removes-temp-ok',)},
                                                 'mutant': {'facts': ('commit-error',
                                                                      'temp-left',
                                                                      'finalize-anyway'),
                                                            'events': ('mutation-upload-commit-failure-rollback-removes-temp',)}},
 'upload-room-path-containment-before-write': {'invariant': 'upload room ids and resolved stored '
                                                            'paths are constrained before writes',
                                               'mutation': 'upload-room-path-containment-before-write-boundary-broken',
                                               'mutation_why': 'mutation breaks the anchored '
                                                               'boundary: upload room ids and '
                                                               'resolved stored paths are '
                                                               'constrained before writes',
                                               'expect': {'facts': ('room-id-regex',
                                                                    'safe-upload-dir',
                                                                    'resolved-inside-room-dir',
                                                                    'write')},
                                               'normal': {'facts': ('room-id-regex',
                                                                    'safe-upload-dir',
                                                                    'resolved-inside-room-dir',
                                                                    'write'),
                                                          'events': ('upload-room-path-containment-before-write-ok',)},
                                               'mutant': {'facts': ('room-id-traversal',
                                                                    'resolved-outside',
                                                                    'write'),
                                                          'events': ('mutation-upload-room-path-containment-before-write',)}},
 'upload-finalize-after-db-commit': {'invariant': 'the temporary upload is finalized only after '
                                                  'the RoomFile row commits and refreshes',
                                     'mutation': 'upload-finalize-after-db-commit-boundary-broken',
                                     'mutation_why': 'mutation breaks the anchored boundary: the '
                                                     'temporary upload is finalized only after the '
                                                     'RoomFile row commits and refreshes',
                                     'expect': {'facts': ('db-commit',
                                                          'refresh-record',
                                                          'finalize-upload')},
                                     'normal': {'facts': ('db-commit',
                                                          'refresh-record',
                                                          'finalize-upload'),
                                                'events': ('upload-finalize-after-db-commit-ok',)},
                                     'mutant': {'facts': ('finalize-upload',
                                                          'db-commit',
                                                          'crash',
                                                          'orphan-file'),
                                                'events': ('mutation-upload-finalize-after-db-commit',)}}}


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
