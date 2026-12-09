"""Model 66 — Wave 118B backend task lazy-expiry and file download export boundary.

The cases are terminal production-boundary facts anchored to the merged
production source. Mutations remove or reorder exactly the guarded facts;
every mutation must therefore produce a shortest non-empty counterexample.
"""
from __future__ import annotations

from dataclasses import dataclass

from model63util import run_case_boundary
from model65util import declarative_outcome, declarative_specs, declarative_variants

MODEL = 'wave118b-backend-task-expiry-download-export-boundary'

CASE_ORDER = ('task-read-initial-fetch-no-expiry',
 'task-read-authorizes-before-expiry',
 'task-read-expiry-room-scoped',
 'task-read-refetch-no-expire',
 'task-list-authorizes-before-expiry',
 'task-list-expiry-scoped-read-no-expire',
 'task-list-xmtp-metadata-only',
 'task-events-xmtp-metadata-only',
 'manager-get-expire-false-suppresses-global-expiry',
 'manager-list-expiry-room-scoped',
 'manager-expiry-commit-before-broadcast',
 'service-expiry-selects-active-stale-only',
 'service-expiry-room-filter-exact',
 'service-expiry-deterministic-batch',
 'service-expiry-uses-fail-cas',
 'download-record-room-exact-before-filesystem',
 'download-strict-resolve-missing-404',
 'download-symlinks-rejected',
 'download-parent-exact-regular-file',
 'download-response-resolved-path')


@dataclass(frozen=True)
class S:
    case: str
    terminal: bool = False
    outcome: str = ""
    events: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()


INITIAL = tuple(S(case) for case in CASE_ORDER)


CASES = {'task-read-initial-fetch-no-expiry': {'invariant': 'task reads do not run lazy global expiry '
                                                    'before room authorization',
                                       'mutation': 'task-read-initial-fetch-no-expiry-boundary-broken',
                                       'mutation_why': 'mutation breaks the anchored boundary: '
                                                       'task reads do not run lazy global expiry '
                                                       'before room authorization',
                                       'expect': {'facts': ('fetch-expire:false',
                                                            'resolve-room',
                                                            'authorize-viewer')},
                                       'normal': {'facts': ('fetch-expire:false',
                                                            'resolve-room',
                                                            'authorize-viewer'),
                                                  'events': ('task-read-initial-fetch-no-expiry-ok',)},
                                       'mutant': {'facts': ('fetch-expire:true',
                                                            'mutate-before-authorize'),
                                                  'events': ('mutation-task-read-initial-fetch-no-expiry',)}},
 'task-read-authorizes-before-expiry': {'invariant': 'task expiry mutation happens only after the '
                                                     'viewer permission check succeeds',
                                        'mutation': 'task-read-authorizes-before-expiry-boundary-broken',
                                        'mutation_why': 'mutation breaks the anchored boundary: '
                                                        'task expiry mutation happens only after '
                                                        'the viewer permission check succeeds',
                                        'expect': {'facts': ('viewer-authorized',
                                                             'expire-room',
                                                             'read-task')},
                                        'normal': {'facts': ('viewer-authorized',
                                                             'expire-room',
                                                             'read-task'),
                                                   'events': ('task-read-authorizes-before-expiry-ok',)},
                                        'mutant': {'facts': ('viewer-denied',
                                                             'expire-room-anyway',
                                                             'task-mutated'),
                                                   'events': ('mutation-task-read-authorizes-before-expiry',)}},
 'task-read-expiry-room-scoped': {'invariant': 'authorized task reads expire only tasks in the '
                                               'resolved room',
                                  'mutation': 'task-read-expiry-room-scoped-boundary-broken',
                                  'mutation_why': 'mutation breaks the anchored boundary: '
                                                  'authorized task reads expire only tasks in the '
                                                  'resolved room',
                                  'expect': {'facts': ('room-resolved',
                                                       'expire-room-id-exact',
                                                       'no-cross-room-expiry')},
                                  'normal': {'facts': ('room-resolved',
                                                       'expire-room-id-exact',
                                                       'no-cross-room-expiry'),
                                             'events': ('task-read-expiry-room-scoped-ok',)},
                                  'mutant': {'facts': ('room-resolved',
                                                       'expire-all-rooms',
                                                       'cross-room-mutation'),
                                             'events': ('mutation-task-read-expiry-room-scoped',)}},
 'task-read-refetch-no-expire': {'invariant': 'the post-expiry task refetch cannot recursively '
                                              'trigger another expiry pass',
                                 'mutation': 'task-read-refetch-no-expire-boundary-broken',
                                 'mutation_why': 'mutation breaks the anchored boundary: the '
                                                 'post-expiry task refetch cannot recursively '
                                                 'trigger another expiry pass',
                                 'expect': {'facts': ('expire-once',
                                                      'refetch-expire:false',
                                                      'return-task')},
                                 'normal': {'facts': ('expire-once',
                                                      'refetch-expire:false',
                                                      'return-task'),
                                            'events': ('task-read-refetch-no-expire-ok',)},
                                 'mutant': {'facts': ('expire-once',
                                                      'refetch-expire:true',
                                                      'recursive-expiry'),
                                            'events': ('mutation-task-read-refetch-no-expire',)}},
 'task-list-authorizes-before-expiry': {'invariant': 'room task listing checks viewer permission '
                                                     'before expiring stale tasks',
                                        'mutation': 'task-list-authorizes-before-expiry-boundary-broken',
                                        'mutation_why': 'mutation breaks the anchored boundary: '
                                                        'room task listing checks viewer '
                                                        'permission before expiring stale tasks',
                                        'expect': {'facts': ('resolve-room',
                                                             'viewer-authorized',
                                                             'expire-room',
                                                             'list')},
                                        'normal': {'facts': ('resolve-room',
                                                             'viewer-authorized',
                                                             'expire-room',
                                                             'list'),
                                                   'events': ('task-list-authorizes-before-expiry-ok',)},
                                        'mutant': {'facts': ('resolve-room',
                                                             'expire-before-authorize',
                                                             'outsider-mutates-tasks'),
                                                   'events': ('mutation-task-list-authorizes-before-expiry',)}},
 'task-list-expiry-scoped-read-no-expire': {'invariant': 'room task listing scopes expiry to the '
                                                         'room and suppresses nested expiry in the '
                                                         'read',
                                            'mutation': 'task-list-expiry-scoped-read-no-expire-boundary-broken',
                                            'mutation_why': 'mutation breaks the anchored '
                                                            'boundary: room task listing scopes '
                                                            'expiry to the room and suppresses '
                                                            'nested expiry in the read',
                                            'expect': {'facts': ('expire-room-id',
                                                                 'list-expire:false',
                                                                 'page-limit-bounded')},
                                            'normal': {'facts': ('expire-room-id',
                                                                 'list-expire:false',
                                                                 'page-limit-bounded'),
                                                       'events': ('task-list-expiry-scoped-read-no-expire-ok',)},
                                            'mutant': {'facts': ('expire-all',
                                                                 'list-expire:true',
                                                                 'double-expiry'),
                                                       'events': ('mutation-task-list-expiry-scoped-read-no-expire',)}},
 'task-list-xmtp-metadata-only': {'invariant': 'XMTP room task lists expose metadata rather than '
                                               'query or result plaintext',
                                  'mutation': 'task-list-xmtp-metadata-only-boundary-broken',
                                  'mutation_why': 'mutation breaks the anchored boundary: XMTP '
                                                  'room task lists expose metadata rather than '
                                                  'query or result plaintext',
                                  'expect': {'facts': ('transport:xmtp',
                                                       'query-empty',
                                                       'result-none',
                                                       'metadata-returned')},
                                  'normal': {'facts': ('transport:xmtp',
                                                       'query-empty',
                                                       'result-none',
                                                       'metadata-returned'),
                                             'events': ('task-list-xmtp-metadata-only-ok',)},
                                  'mutant': {'facts': ('transport:xmtp',
                                                       'query-result-plaintext-returned'),
                                             'events': ('mutation-task-list-xmtp-metadata-only',)}},
 'task-events-xmtp-metadata-only': {'invariant': 'XMTP task events expose metadata rather than '
                                                 'event payload plaintext',
                                    'mutation': 'task-events-xmtp-metadata-only-boundary-broken',
                                    'mutation_why': 'mutation breaks the anchored boundary: XMTP '
                                                    'task events expose metadata rather than event '
                                                    'payload plaintext',
                                    'expect': {'facts': ('transport:xmtp',
                                                         'payload-none',
                                                         'metadata-events-returned')},
                                    'normal': {'facts': ('transport:xmtp',
                                                         'payload-none',
                                                         'metadata-events-returned'),
                                               'events': ('task-events-xmtp-metadata-only-ok',)},
                                    'mutant': {'facts': ('transport:xmtp',
                                                         'payload-plaintext-returned'),
                                               'events': ('mutation-task-events-xmtp-metadata-only',)}},
 'manager-get-expire-false-suppresses-global-expiry': {'invariant': 'task manager get_task honors '
                                                                    'expire=False and avoids the '
                                                                    'implicit global expiry pass',
                                                       'mutation': 'manager-get-expire-false-suppresses-global-expiry-boundary-broken',
                                                       'mutation_why': 'mutation breaks the '
                                                                       'anchored boundary: task '
                                                                       'manager get_task honors '
                                                                       'expire=False and avoids '
                                                                       'the implicit global expiry '
                                                                       'pass',
                                                       'expect': {'facts': ('expire:false',
                                                                            'skip-expiry',
                                                                            'db-read')},
                                                       'normal': {'facts': ('expire:false',
                                                                            'skip-expiry',
                                                                            'db-read'),
                                                                  'events': ('manager-get-expire-false-suppresses-global-expiry-ok',)},
                                                       'mutant': {'facts': ('expire:false-ignored',
                                                                            'global-expiry',
                                                                            'db-read'),
                                                                  'events': ('mutation-manager-get-expire-false-suppresses-global-expiry',)}},
 'manager-list-expiry-room-scoped': {'invariant': 'task manager room list expiry uses the supplied '
                                                  'room id when expiry is enabled',
                                     'mutation': 'manager-list-expiry-room-scoped-boundary-broken',
                                     'mutation_why': 'mutation breaks the anchored boundary: task '
                                                     'manager room list expiry uses the supplied '
                                                     'room id when expiry is enabled',
                                     'expect': {'facts': ('expire:true',
                                                          'expire-room-id',
                                                          'read-room-tasks')},
                                     'normal': {'facts': ('expire:true',
                                                          'expire-room-id',
                                                          'read-room-tasks'),
                                                'events': ('manager-list-expiry-room-scoped-ok',)},
                                     'mutant': {'facts': ('expire:true',
                                                          'expire-all-rooms',
                                                          'cross-room-mutation'),
                                                'events': ('mutation-manager-list-expiry-room-scoped',)}},
 'manager-expiry-commit-before-broadcast': {'invariant': 'task expiry broadcasts only rows whose '
                                                         'failure transitions committed',
                                            'mutation': 'manager-expiry-commit-before-broadcast-boundary-broken',
                                            'mutation_why': 'mutation breaks the anchored '
                                                            'boundary: task expiry broadcasts only '
                                                            'rows whose failure transitions '
                                                            'committed',
                                            'expect': {'facts': ('expire-candidates',
                                                                 'commit',
                                                                 'broadcast-expired')},
                                            'normal': {'facts': ('expire-candidates',
                                                                 'commit',
                                                                 'broadcast-expired'),
                                                       'events': ('manager-expiry-commit-before-broadcast-ok',)},
                                            'mutant': {'facts': ('broadcast-before-commit',
                                                                 'uncommitted-failure-visible'),
                                                       'events': ('mutation-manager-expiry-commit-before-broadcast',)}},
 'service-expiry-selects-active-stale-only': {'invariant': 'task expiry selects only submitted or '
                                                           'working tasks older than the cutoff',
                                              'mutation': 'service-expiry-selects-active-stale-only-boundary-broken',
                                              'mutation_why': 'mutation breaks the anchored '
                                                              'boundary: task expiry selects only '
                                                              'submitted or working tasks older '
                                                              'than the cutoff',
                                              'expect': {'facts': ('status-submitted-working',
                                                                   'created-before-cutoff',
                                                                   'select')},
                                              'normal': {'facts': ('status-submitted-working',
                                                                   'created-before-cutoff',
                                                                   'select'),
                                                         'events': ('service-expiry-selects-active-stale-only-ok',)},
                                              'mutant': {'facts': ('terminal-status-included',
                                                                   'fresh-task-expired'),
                                                         'events': ('mutation-service-expiry-selects-active-stale-only',)}},
 'service-expiry-room-filter-exact': {'invariant': 'the expiry room filter is an exact room_id '
                                                   'predicate when supplied',
                                      'mutation': 'service-expiry-room-filter-exact-boundary-broken',
                                      'mutation_why': 'mutation breaks the anchored boundary: the '
                                                      'expiry room filter is an exact room_id '
                                                      'predicate when supplied',
                                      'expect': {'facts': ('room-id-present',
                                                           'where-room-exact',
                                                           'same-room-only')},
                                      'normal': {'facts': ('room-id-present',
                                                           'where-room-exact',
                                                           'same-room-only'),
                                                 'events': ('service-expiry-room-filter-exact-ok',)},
                                      'mutant': {'facts': ('room-id-present',
                                                           'no-room-filter',
                                                           'cross-room'),
                                                 'events': ('mutation-service-expiry-room-filter-exact',)}},
 'service-expiry-deterministic-batch': {'invariant': 'task expiry uses deterministic creation/id '
                                                     'ordering and a bounded batch',
                                        'mutation': 'service-expiry-deterministic-batch-boundary-broken',
                                        'mutation_why': 'mutation breaks the anchored boundary: '
                                                        'task expiry uses deterministic '
                                                        'creation/id ordering and a bounded batch',
                                        'expect': {'facts': ('order-created-at',
                                                             'tie-id',
                                                             'limit-batch')},
                                        'normal': {'facts': ('order-created-at',
                                                             'tie-id',
                                                             'limit-batch'),
                                                   'events': ('service-expiry-deterministic-batch-ok',)},
                                        'mutant': {'facts': ('unordered-scan', 'unbounded-expiry'),
                                                   'events': ('mutation-service-expiry-deterministic-batch',)}},
 'service-expiry-uses-fail-cas': {'invariant': 'task expiry transitions each stale task through '
                                               'the same fail_task CAS boundary and returns only '
                                               'successful failures',
                                  'mutation': 'service-expiry-uses-fail-cas-boundary-broken',
                                  'mutation_why': 'mutation breaks the anchored boundary: task '
                                                  'expiry transitions each stale task through the '
                                                  'same fail_task CAS boundary and returns only '
                                                  'successful failures',
                                  'expect': {'facts': ('for-stale',
                                                       'fail-task-cas',
                                                       'res-code-failed',
                                                       'append')},
                                  'normal': {'facts': ('for-stale',
                                                       'fail-task-cas',
                                                       'res-code-failed',
                                                       'append'),
                                             'events': ('service-expiry-uses-fail-cas-ok',)},
                                  'mutant': {'facts': ('for-stale',
                                                       'direct-status-write',
                                                       'terminal-overridden'),
                                             'events': ('mutation-service-expiry-uses-fail-cas',)}},
 'download-record-room-exact-before-filesystem': {'invariant': 'file downloads require the '
                                                               'database record to belong to the '
                                                               'authorized room before any '
                                                               'filesystem use',
                                                  'mutation': 'download-record-room-exact-before-filesystem-boundary-broken',
                                                  'mutation_why': 'mutation breaks the anchored '
                                                                  'boundary: file downloads '
                                                                  'require the database record to '
                                                                  'belong to the authorized room '
                                                                  'before any filesystem use',
                                                  'expect': {'facts': ('require-room-role',
                                                                       'reject-encrypted',
                                                                       'record-room-exact',
                                                                       'filesystem-read')},
                                                  'normal': {'facts': ('require-room-role',
                                                                       'reject-encrypted',
                                                                       'record-room-exact',
                                                                       'filesystem-read'),
                                                             'events': ('download-record-room-exact-before-filesystem-ok',)},
                                                  'mutant': {'facts': ('record-cross-room',
                                                                       'filesystem-read',
                                                                       'file-leaked'),
                                                             'events': ('mutation-download-record-room-exact-before-filesystem',)}},
 'download-strict-resolve-missing-404': {'invariant': 'download resolution is strict and missing '
                                                      'or unresolvable data is a 404',
                                         'mutation': 'download-strict-resolve-missing-404-boundary-broken',
                                         'mutation_why': 'mutation breaks the anchored boundary: '
                                                         'download resolution is strict and '
                                                         'missing or unresolvable data is a 404',
                                         'expect': {'facts': ('resolve-room-strict',
                                                              'resolve-file-strict',
                                                              'oserror-or-runtimeerror',
                                                              '404')},
                                         'normal': {'facts': ('resolve-room-strict',
                                                              'resolve-file-strict',
                                                              'oserror-or-runtimeerror',
                                                              '404'),
                                                    'events': ('download-strict-resolve-missing-404-ok',)},
                                         'mutant': {'facts': ('nonstrict-resolve',
                                                              'missing-file-response'),
                                                    'events': ('mutation-download-strict-resolve-missing-404',)}},
 'download-symlinks-rejected': {'invariant': 'download rejects symlinked room directories and '
                                             'symlinked stored files',
                                'mutation': 'download-symlinks-rejected-boundary-broken',
                                'mutation_why': 'mutation breaks the anchored boundary: download '
                                                'rejects symlinked room directories and symlinked '
                                                'stored files',
                                'expect': {'facts': ('room-dir-symlink-or-file-symlink',
                                                     '404',
                                                     'secret-not-followed')},
                                'normal': {'facts': ('room-dir-symlink-or-file-symlink',
                                                     '404',
                                                     'secret-not-followed'),
                                           'events': ('download-symlinks-rejected-ok',)},
                                'mutant': {'facts': ('symlink-followed', 'outside-secret-returned'),
                                           'events': ('mutation-download-symlinks-rejected',)}},
 'download-parent-exact-regular-file': {'invariant': 'downloaded data must be a regular file whose '
                                                     'resolved parent is exactly the resolved room '
                                                     'directory',
                                        'mutation': 'download-parent-exact-regular-file-boundary-broken',
                                        'mutation_why': 'mutation breaks the anchored boundary: '
                                                        'downloaded data must be a regular file '
                                                        'whose resolved parent is exactly the '
                                                        'resolved room directory',
                                        'expect': {'facts': ('parent-exact',
                                                             'regular-file',
                                                             'serve')},
                                        'normal': {'facts': ('parent-exact',
                                                             'regular-file',
                                                             'serve'),
                                                   'events': ('download-parent-exact-regular-file-ok',)},
                                        'mutant': {'facts': ('parent-outside-or-not-file', 'serve'),
                                                   'events': ('mutation-download-parent-exact-regular-file',)}},
 'download-response-resolved-path': {'invariant': 'FileResponse receives the resolved contained '
                                                  'path rather than the unchecked '
                                                  'database-controlled path',
                                     'mutation': 'download-response-resolved-path-boundary-broken',
                                     'mutation_why': 'mutation breaks the anchored boundary: '
                                                     'FileResponse receives the resolved contained '
                                                     'path rather than the unchecked '
                                                     'database-controlled path',
                                     'expect': {'facts': ('file-response-resolved-path',
                                                          'filename-display-only')},
                                     'normal': {'facts': ('file-response-resolved-path',
                                                          'filename-display-only'),
                                                'events': ('download-response-resolved-path-ok',)},
                                     'mutant': {'facts': ('file-response-raw-path',
                                                          'symlink-or-escape-used'),
                                                'events': ('mutation-download-response-resolved-path',)}}}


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
        action="commit the modeled Wave 118B production boundary",
    )
