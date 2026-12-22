"""Model 49 — Wave 104D config, MCP import, exclusive write, and identity CLI boundaries.

Grounding (real source at origin/main 4996a4b):

- ``workers/xmtp-member/src/configWrite/atomic.ts`` validates the target with
  ``lstat`` before reading, rejects symlinks, hardlinks, non-regular files,
  oversize files, and invalid UTF-8, rotates at most five backups, forces the
  newest backup to ``0600``, and writes every live config through a same-dir
  ``wx`` ``0600`` temporary file, file sync, atomic rename, and directory sync.
  Wave 104D changed the live mode from preserving old permission bits to always
  ``0600``.
- ``workers/xmtp-member/src/configWrite/install.ts`` imports ``mcp.json`` by
  opening it with ``O_NOFOLLOW`` where the platform exposes that flag and then using
  ``fstat`` on the opened handle.
  It accepts only a regular file with no group/other permission bits, size at
  most 4096 bytes, a 64-character lowercase hex token, and an exact loopback
  ``http`` ``/mcp`` URL.  Every failure becomes
  ``mcp_connection_unavailable``.
- ``workers/xmtp-member/src/secureFile.ts`` serializes writes per resolved
  path, creates the parent ``0700``, writes a random same-dir temporary file
  with ``wx`` and ``0600``, fsyncs file and directory, and for exclusive writes
  publishes by hardlink.  ``EEXIST`` is normalized to ``command_failed`` so an
  existing identity file cannot be overwritten.
- ``workers/xmtp-member/src/cliCommands.ts`` routes ``identity create`` through
  ``writeTextSecureExclusive``.  The generated ``.env`` contains a wallet key,
  a distinct database encryption key, and ``XMTP_ENV=dev``; standard output
  contains only the lowercase account address JSON.

Finite scope: the MCP symlink proof is conditional on a platform exposing
``O_NOFOLLOW``; native Windows does not expose it and is reported as a real
source gap rather than folded into the proof.  Permission bits are limited to the security-relevant owner and
group/other bits, file content is symbolic, and filesystem operations are modeled on their
successful ordering path.  Cleanup failure after a successful hardlink is outside
the proof and is reported as a real source gap rather than folded into the theorem.  The ordering transitions
are the security proof object: validation before read, backup before replace,
close before publish, and publish before directory sync are explicit states.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Iterable, Literal

from modelcheck import bfs_check

ATOMIC_MODEL = "wave104d-atomic-config-0600-backup-failclosed-boundary"
MCP_MODEL = "wave104d-mcp-import-nofollow-fstat-schema-boundary"
SECURE_MODEL = "wave104d-secure-exclusive-hardlink-atomic-write-boundary"
IDENTITY_MODEL = "wave104d-identity-cli-exclusive-secret-write-boundary"

AtomicMutation = Literal[
    "none",
    "preserve-insecure-mode",
    "backup-mode-not-repaired",
    "oldest-backup-retained",
    "unsafe-target-accepted",
    "noop-still-writes",
]
McpMutation = Literal[
    "none",
    "nofollow-omitted",
    "fstat-skipped",
    "permission-size-unchecked",
    "schema-relaxed",
    "raw-import-error-exposed",
]
SecureMutation = Literal[
    "none",
    "insecure-mode",
    "rename-overwrites-exclusive",
    "overwrite-error-not-normalized",
    "temp-left-behind",
    "direct-target-write",
]
IdentityMutation = Literal[
    "none",
    "direct-writefile-used",
    "secrets-echoed",
    "existing-env-overwritten",
    "env-key-reused-or-missing",
]

MAX_CONFIG_BYTES = 1024 * 1024
MAX_MCP_BYTES = 4096


# ── Machine 1: atomic config edit permissions and fail-closed validation ──


# case -> (initial_kind, initial_mode, initial_content, backup_count, editor_action, output_size, utf8_ok)
ATOMIC_CASES = {
    "absent-write": ("absent", 0, "", 0, "write", 128, True),
    "existing-0600-write": ("regular", 0o600, "old-0600", 0, "write", 128, True),
    "existing-0640-write": ("regular", 0o640, "old-0640", 0, "write", 128, True),
    "existing-0640-five-backups": ("regular", 0o640, "old-five", 5, "write", 128, True),
    "existing-noop": ("regular", 0o640, "old-noop", 0, "noop", 128, True),
    "symlink-write": ("symlink", 0o777, "outside-secret", 0, "write", 128, True),
    "hardlink-write": ("hardlink", 0o600, "shared-secret", 0, "write", 128, True),
    "directory-write": ("directory", 0o755, "", 0, "write", 128, True),
    "oversize-input-write": ("regular", 0o600, "oversize-input", 0, "write", 128, True),
    "bad-utf8-write": ("regular", 0o600, "bad-utf8", 0, "write", 128, False),
    "oversize-output-write": ("regular", 0o640, "old-small", 0, "write", MAX_CONFIG_BYTES + 1, True),
}

ATOMIC_REJECT_REASON = {
    "symlink": "config_symlink_rejected",
    "hardlink": "config_hardlink_rejected",
    "directory": "config_not_regular_file",
}


@dataclass(frozen=True)
class AtomicState:
    case: str
    stage: str = "validate"  # validate / read / decide / backup / write / terminal
    terminal: bool = False
    accepted_write: bool = False
    rejected: bool = False
    reject_reason: str = ""
    editor_ran: bool = False
    target_mutated: bool = False
    content_final: str = ""
    mode_final: int = 0
    backup_created: bool = False
    backup_content: str = ""
    backup_mode: int = 0
    backup_count_after: int = 0
    temp_mode: int = 0
    write_mechanism: str = ""
    fsync_before_rename: bool = False
    dir_synced: bool = False


ATOMIC_INITIAL = tuple(AtomicState(case) for case in ATOMIC_CASES)


def _atomic_finish(state: AtomicState, **updates) -> AtomicState:
    return replace(state, stage="terminal", terminal=True, **updates)


def _atomic_reject(state: AtomicState, reason: str, **updates) -> AtomicState:
    return _atomic_finish(state, rejected=True, reject_reason=reason, **updates)


def _atomic_steps(state: AtomicState, mutation: AtomicMutation) -> Iterable[tuple[str, AtomicState]]:
    if state.terminal:
        return
    kind, initial_mode, initial_content, backup_count, editor_action, output_size, utf8_ok = ATOMIC_CASES[state.case]

    if state.stage == "validate":
        unsafe = kind in {"symlink", "hardlink", "directory"} or state.case == "oversize-input-write"
        if unsafe and mutation != "unsafe-target-accepted":
            reason = "config_too_large" if state.case == "oversize-input-write" else ATOMIC_REJECT_REASON[kind]
            yield "lstat validation rejects symlink hardlink non-regular or oversize input before reading or editing", _atomic_reject(
                state,
                reason,
                content_final=initial_content,
                mode_final=initial_mode,
                backup_count_after=backup_count,
            )
            return
        action = "lstat validation accepts exactly a missing or safe regular config file"
        if unsafe:
            action = "mutation: an unsafe config target passes lstat validation"
        yield action, replace(
            state,
            stage="read",
            content_final=initial_content,
            mode_final=initial_mode,
            backup_count_after=backup_count,
        )
        return

    if state.stage == "read":
        if not utf8_ok:
            yield "invalid UTF-8 is rejected before the editor or any backup rotation", _atomic_reject(
                state,
                "config_invalid_utf8",
                content_final=initial_content,
                mode_final=initial_mode,
                backup_count_after=backup_count,
            )
            return
        yield "a safe regular file is read as strict UTF-8 before the edit decision", replace(state, stage="decide")
        return

    if state.stage == "decide":
        if output_size > MAX_CONFIG_BYTES:
            yield "an oversize replacement is rejected before backup rotation or target mutation", _atomic_reject(
                state,
                "config_too_large",
                editor_ran=True,
                content_final=initial_content,
                mode_final=initial_mode,
                backup_count_after=backup_count,
            )
            return
        if editor_action == "noop" and mutation != "noop-still-writes":
            yield "a noop edit decision returns before backup rotation or target mutation", _atomic_finish(
                state,
                editor_ran=True,
                content_final=initial_content,
                mode_final=initial_mode,
                backup_count_after=backup_count,
            )
            return
        action = "a write decision enters backup rotation before replacement"
        if editor_action == "noop":
            action = "mutation: a noop edit decision is incorrectly converted into a write"
        yield action, replace(state, stage="backup", editor_ran=True)
        return

    if state.stage == "backup":
        if kind == "absent":
            yield "a first-time config has no backup rotation and enters temporary-file write", replace(state, stage="write")
            return
        backup_mode = initial_mode if mutation == "backup-mode-not-repaired" else 0o600
        count_after = backup_count + 1 if mutation == "oldest-backup-retained" else min(5, backup_count + 1)
        action = "the existing file is rotated to backup.1 and backup.1 is forced to 0600"
        if mutation == "backup-mode-not-repaired":
            action = "mutation: backup.1 preserves permissive old permission bits"
        elif mutation == "oldest-backup-retained":
            action = "mutation: rotation keeps a sixth backup generation"
        yield action, replace(
            state,
            stage="write",
            backup_created=True,
            backup_content=initial_content,
            backup_mode=backup_mode,
            backup_count_after=count_after,
        )
        return

    if state.stage == "write":
        final_mode = initial_mode if mutation == "preserve-insecure-mode" and kind != "absent" else 0o600
        mechanism = "temp-wx-0600-fsync-close-rename-dirfsync"
        action = "the replacement is written to a same-dir wx 0600 temporary file fsynced closed renamed and dir-synced"
        if mutation == "preserve-insecure-mode" and final_mode != 0o600:
            action = "mutation: the replacement preserves permissive existing permission bits"
        yield action, _atomic_finish(
            state,
            accepted_write=True,
            target_mutated=True,
            content_final="new-config",
            mode_final=final_mode,
            temp_mode=final_mode if mutation == "preserve-insecure-mode" else 0o600,
            write_mechanism=mechanism,
            fsync_before_rename=True,
            dir_synced=True,
        )


def successful_atomic_config_writes_end_live_at_exactly_0600_through_atomic_rename(state: AtomicState) -> bool:
    if not state.terminal or not state.accepted_write:
        return True
    return (
        state.mode_final == 0o600
        and state.temp_mode == 0o600
        and state.write_mechanism == "temp-wx-0600-fsync-close-rename-dirfsync"
        and state.fsync_before_rename
        and state.dir_synced
    )


def existing_config_backups_keep_exact_content_0600_and_at_most_five_generations(state: AtomicState) -> bool:
    if not state.terminal or not state.accepted_write or not state.backup_created:
        return True
    initial_content = ATOMIC_CASES[state.case][2]
    return (
        state.backup_content == initial_content
        and state.backup_mode == 0o600
        and state.backup_count_after <= 5
    )


def unsafe_invalid_or_oversize_config_inputs_fail_before_any_target_mutation(state: AtomicState) -> bool:
    if state.case not in {
        "symlink-write", "hardlink-write", "directory-write", "oversize-input-write", "bad-utf8-write", "oversize-output-write",
    }:
        return True
    if not state.terminal:
        return True
    expected = {
        "symlink-write": "config_symlink_rejected",
        "hardlink-write": "config_hardlink_rejected",
        "directory-write": "config_not_regular_file",
        "oversize-input-write": "config_too_large",
        "bad-utf8-write": "config_invalid_utf8",
        "oversize-output-write": "config_too_large",
    }[state.case]
    return state.rejected and state.reject_reason == expected and not state.target_mutated and not state.backup_created


def noop_atomic_edit_decisions_never_rotate_or_mutate_the_target(state: AtomicState) -> bool:
    if state.case != "existing-noop" or not state.terminal:
        return True
    kind, mode, content, backups, _action, _size, _utf8 = ATOMIC_CASES[state.case]
    return (
        state.editor_ran
        and not state.accepted_write
        and not state.target_mutated
        and not state.backup_created
        and state.content_final == content
        and state.mode_final == mode
        and state.backup_count_after == backups
        and kind == "regular"
    )


def fmt_atomic(state: AtomicState) -> str:
    return (
        f"atomic[{state.case}, write={state.accepted_write}, mode={oct(state.mode_final)}, "
        f"backup={state.backup_created}/{oct(state.backup_mode)}/{state.backup_count_after}, reject={state.reject_reason or '-'}]"
    )


# ── Machine 2: O_NOFOLLOW + fstat MCP connection import ─────────────────


# case -> (directory_entry, opened_kind, mode, size, json_valid, token_kind, url_kind)
MCP_CASES = {
    "valid-loopback-0600-small": ("regular", "regular", 0o600, 1024, True, "lowerhex64", "http-loopback-mcp"),
    "valid-loopback-0600-exact-4096": ("regular", "regular", 0o600, 4096, True, "lowerhex64", "http-loopback-mcp"),
    "symlink-to-valid-target": ("symlink", "regular-target", 0o600, 1024, True, "lowerhex64", "http-loopback-mcp"),
    "directory-inode": ("regular", "directory", 0o600, 1024, True, "lowerhex64", "http-loopback-mcp"),
    "device-inode": ("regular", "device", 0o600, 1024, True, "lowerhex64", "http-loopback-mcp"),
    "mode-0640": ("regular", "regular", 0o640, 1024, True, "lowerhex64", "http-loopback-mcp"),
    "mode-0604": ("regular", "regular", 0o604, 1024, True, "lowerhex64", "http-loopback-mcp"),
    "size-4097": ("regular", "regular", 0o600, 4097, True, "lowerhex64", "http-loopback-mcp"),
    "bad-json": ("regular", "regular", 0o600, 1024, False, "lowerhex64", "http-loopback-mcp"),
    "token-63": ("regular", "regular", 0o600, 1024, True, "lowerhex63", "http-loopback-mcp"),
    "token-uppercase-64": ("regular", "regular", 0o600, 1024, True, "upperhex64", "http-loopback-mcp"),
    "token-nonhex-64": ("regular", "regular", 0o600, 1024, True, "nonhex64", "http-loopback-mcp"),
    "url-https-loopback": ("regular", "regular", 0o600, 1024, True, "lowerhex64", "https-loopback-mcp"),
    "url-http-public": ("regular", "regular", 0o600, 1024, True, "lowerhex64", "http-public-mcp"),
    "url-loopback-other-path": ("regular", "regular", 0o600, 1024, True, "lowerhex64", "http-loopback-other"),
}


@dataclass(frozen=True)
class McpState:
    case: str
    stage: str = "open"  # open / fstat / size-mode / parse / schema / terminal
    terminal: bool = False
    imported: bool = False
    rejected: bool = False
    error_reason: str = ""
    raw_error_visible: bool = False
    secret_visible: bool = False
    host_path_visible: bool = False
    opened_with_nofollow: bool = False
    fstat_on_open_handle: bool = False
    handle_closed: bool = False
    token_returned: bool = False
    server_name_derived: bool = False


MCP_INITIAL = tuple(McpState(case) for case in MCP_CASES)


def _mcp_finish(state: McpState, **updates) -> McpState:
    return replace(state, stage="terminal", terminal=True, handle_closed=True, **updates)


def _mcp_reject(state: McpState, mutation: McpMutation, **updates) -> McpState:
    if mutation == "raw-import-error-exposed":
        return _mcp_finish(
            state,
            rejected=True,
            error_reason="token secret /home/wave104d/private/mcp.json",
            raw_error_visible=True,
            secret_visible=True,
            host_path_visible=True,
            **updates,
        )
    return _mcp_finish(state, rejected=True, error_reason="mcp_connection_unavailable", **updates)


def _mcp_steps(state: McpState, mutation: McpMutation) -> Iterable[tuple[str, McpState]]:
    if state.terminal:
        return
    entry_kind, opened_kind, mode, size, json_valid, token_kind, url_kind = MCP_CASES[state.case]

    if state.stage == "open":
        if entry_kind == "symlink" and mutation != "nofollow-omitted":
            yield "O_NOFOLLOW makes a symlink mcp.json fail at open before any content read", _mcp_reject(
                state,
                mutation,
                opened_with_nofollow=True,
            )
            return
        action = "mcp.json is opened read-only with O_NOFOLLOW"
        if entry_kind == "symlink":
            action = "mutation: mcp.json is opened without O_NOFOLLOW and follows a symlink"
        yield action, replace(
            state,
            stage="fstat",
            opened_with_nofollow=mutation != "nofollow-omitted",
        )
        return

    if state.stage == "fstat":
        effective_kind = "regular" if mutation == "fstat-skipped" else opened_kind
        if effective_kind not in {"regular", "regular-target"}:
            yield "fstat on the opened handle rejects a non-regular inode before parsing", _mcp_reject(
                state,
                mutation,
                fstat_on_open_handle=True,
            )
            return
        action = "fstat validates the exact opened inode rather than a stale path type"
        if mutation == "fstat-skipped" and opened_kind != "regular":
            action = "mutation: validation trusts stale path metadata instead of fstat on the opened inode"
        yield action, replace(state, stage="size-mode", fstat_on_open_handle=mutation != "fstat-skipped")
        return

    if state.stage == "size-mode":
        safe = (mode & 0o077) == 0 and size <= MAX_MCP_BYTES
        if not safe and mutation != "permission-size-unchecked":
            yield "group/other permission bits or one byte over 4096 fail closed before parsing", _mcp_reject(state, mutation)
            return
        action = "only a private regular file within the 4096-byte ceiling continues"
        if not safe:
            action = "mutation: permissive mode or oversize mcp.json is accepted"
        yield action, replace(state, stage="parse")
        return

    if state.stage == "parse":
        if not json_valid:
            yield "invalid JSON is normalized to the same closed import failure", _mcp_reject(state, mutation)
            return
        yield "JSON parsing succeeds inside the bounded private file", replace(state, stage="schema")
        return

    if state.stage == "schema":
        token_valid = token_kind == "lowerhex64"
        url_valid = url_kind == "http-loopback-mcp"
        if (not token_valid or not url_valid) and mutation != "schema-relaxed":
            yield "token and URL schema validation rejects every non-exact credential or endpoint shape", _mcp_reject(state, mutation)
            return
        action = "only a lowercase 64-hex token and exact loopback http /mcp URL produce a connection"
        if not token_valid or not url_valid:
            action = "mutation: a malformed token or non-loopback endpoint produces a connection"
        yield action, _mcp_finish(
            state,
            imported=True,
            token_returned=True,
            server_name_derived=True,
        )


def symlinked_or_nonregular_mcp_files_never_import_connections(state: McpState) -> bool:
    if not state.terminal:
        return True
    entry_kind, opened_kind, *_rest = MCP_CASES[state.case]
    if entry_kind != "symlink" and opened_kind == "regular":
        return True
    return not state.imported and state.rejected


def successful_mcp_imports_use_private_regular_files_inside_exact_size_bounds(state: McpState) -> bool:
    if not state.terminal:
        return True
    entry_kind, opened_kind, mode, size, json_valid, token_kind, url_kind = MCP_CASES[state.case]
    if entry_kind != "regular" or opened_kind != "regular" or not json_valid or token_kind != "lowerhex64" or url_kind != "http-loopback-mcp":
        return True
    expected = (mode & 0o077) == 0 and size <= MAX_MCP_BYTES
    return state.imported == expected


def successful_mcp_imports_require_exact_token_schema_and_loopback_http_mcp_url(state: McpState) -> bool:
    if not state.terminal:
        return True
    entry_kind, opened_kind, mode, size, json_valid, token_kind, url_kind = MCP_CASES[state.case]
    file_safe = entry_kind == "regular" and opened_kind == "regular" and (mode & 0o077) == 0 and size <= MAX_MCP_BYTES and json_valid
    if not file_safe:
        return True
    expected = token_kind == "lowerhex64" and url_kind == "http-loopback-mcp"
    if state.imported != expected:
        return False
    return not state.imported or state.server_name_derived


def mcp_import_failures_are_uniform_closed_and_hide_secret_path_details(state: McpState) -> bool:
    if not state.terminal or not state.rejected:
        return True
    return (
        state.error_reason == "mcp_connection_unavailable"
        and not state.raw_error_visible
        and not state.secret_visible
        and not state.host_path_visible
        and state.handle_closed
    )


def fmt_mcp(state: McpState) -> str:
    return (
        f"mcp[{state.case}, imported={state.imported}, rejected={state.rejected}/{state.error_reason or '-'}, "
        f"nofollow={state.opened_with_nofollow}, fstat={state.fstat_on_open_handle}]"
    )


# ── Machine 3: secure exclusive hardlink publication ────────────────────


# case -> (destination_exists, initial_content, initial_inode, requested_content)
SECURE_CASES = {
    "absent-create-first": (False, "", "none", "wallet-key-first"),
    "existing-preserve-first": (True, "wallet-key-first", "inode-original", "wallet-key-second"),
    "existing-empty-preserve": (True, "", "inode-original", "wallet-key-new"),
}


@dataclass(frozen=True)
class SecureState:
    case: str
    stage: str = "prepare"  # prepare / temp / publish / terminal
    terminal: bool = False
    succeeded: bool = False
    failed: bool = False
    error_reason: str = ""
    dir_mode: int = 0
    temp_created: bool = False
    temp_mode: int = 0
    temp_fsynced: bool = False
    closed_before_publish: bool = False
    publish_mechanism: str = ""
    overwrite_occurred: bool = False
    content_final: str = ""
    inode_final: str = ""
    mode_final: int = 0
    tmp_left: bool = False
    dir_synced: bool = False
    partial_content_visible: bool = False


SECURE_INITIAL = tuple(SecureState(case) for case in SECURE_CASES)


def _secure_finish(state: SecureState, **updates) -> SecureState:
    return replace(state, stage="terminal", terminal=True, **updates)


def _secure_steps(state: SecureState, mutation: SecureMutation) -> Iterable[tuple[str, SecureState]]:
    if state.terminal:
        return
    exists, initial_content, initial_inode, requested = SECURE_CASES[state.case]

    if state.stage == "prepare":
        yield "the parent directory is created or repaired to 0700 before temporary-file creation", replace(
            state,
            stage="temp",
            dir_mode=0o700,
            content_final=initial_content,
            inode_final=initial_inode,
        )
        return

    if state.stage == "temp":
        mode = 0o640 if mutation == "insecure-mode" else 0o600
        action = "a random same-dir temporary file is opened wx 0600 written fsynced and closed"
        if mutation == "insecure-mode":
            action = "mutation: the temporary identity file is created with group-readable permissions"
        yield action, replace(
            state,
            stage="publish",
            temp_created=True,
            temp_mode=mode,
            temp_fsynced=True,
            closed_before_publish=True,
        )
        return

    if state.stage == "publish":
        if mutation == "direct-target-write":
            yield "mutation: secret text is written directly to the destination and can expose a partial file", _secure_finish(
                state,
                succeeded=not exists,
                failed=exists,
                error_reason="command_failed" if exists else "",
                publish_mechanism="direct-write",
                overwrite_occurred=exists,
                content_final="partial-secret" if exists else requested,
                inode_final=initial_inode if exists else "inode-new",
                mode_final=state.temp_mode,
                tmp_left=False,
                dir_synced=True,
                partial_content_visible=exists,
            )
            return
        if mutation == "rename-overwrites-exclusive":
            yield "mutation: exclusive publication uses rename and can replace an existing destination", _secure_finish(
                state,
                succeeded=True,
                publish_mechanism="rename",
                overwrite_occurred=exists,
                content_final=requested,
                inode_final="inode-new",
                mode_final=state.temp_mode,
                tmp_left=False,
                dir_synced=True,
            )
            return
        if exists:
            reason = "EEXIST" if mutation == "overwrite-error-not-normalized" else "command_failed"
            action = "hardlink publication fails on EEXIST and the reason is normalized to command_failed"
            if mutation == "overwrite-error-not-normalized":
                action = "mutation: raw EEXIST escapes instead of the closed command_failed reason"
            yield action, _secure_finish(
                state,
                failed=True,
                error_reason=reason,
                publish_mechanism="hardlink",
                overwrite_occurred=False,
                content_final=initial_content,
                inode_final=initial_inode,
                mode_final=0,
                tmp_left=mutation == "temp-left-behind",
                dir_synced=False,
            )
            return
        yield "hardlink publication atomically introduces the fully written temporary inode without overwriting", _secure_finish(
            state,
            succeeded=True,
            publish_mechanism="hardlink",
            overwrite_occurred=False,
            content_final=requested,
            inode_final="inode-new",
            mode_final=state.temp_mode,
            tmp_left=False,
            dir_synced=True,
        )


def successful_exclusive_writes_create_exact_private_content_after_fsync_and_directory_sync(state: SecureState) -> bool:
    if not state.terminal or not state.succeeded:
        return True
    requested = SECURE_CASES[state.case][3]
    return (
        state.content_final == requested
        and state.inode_final == "inode-new"
        and state.mode_final == 0o600
        and state.dir_mode == 0o700
        and state.temp_fsynced
        and state.closed_before_publish
        and state.dir_synced
        and not state.partial_content_visible
    )


def existing_exclusive_destinations_fail_command_failed_without_overwrite_or_content_change(state: SecureState) -> bool:
    if not state.terminal:
        return True
    exists, initial_content, initial_inode, _requested = SECURE_CASES[state.case]
    if not exists:
        return True
    return (
        state.failed
        and state.error_reason == "command_failed"
        and not state.succeeded
        and not state.overwrite_occurred
        and state.content_final == initial_content
        and state.inode_final == initial_inode
    )


def exclusive_publish_uses_hardlink_never_rename_and_modeled_cleanup_leaves_no_temp_files(state: SecureState) -> bool:
    if not state.terminal:
        return True
    return state.publish_mechanism == "hardlink" and not state.tmp_left


def exclusive_write_never_exposes_partial_destination_content(state: SecureState) -> bool:
    if not state.terminal:
        return True
    return not state.partial_content_visible


def fmt_secure(state: SecureState) -> str:
    return (
        f"secure[{state.case}, ok={state.succeeded}, failed={state.failed}/{state.error_reason or '-'}, "
        f"publish={state.publish_mechanism or '-'}, overwrite={state.overwrite_occurred}, tmp={state.tmp_left}]"
    )


# ── Machine 4: identity create CLI integration ──────────────────────────


IDENTITY_CASES = {
    "create-absent": False,
    "create-existing-env": True,
}


@dataclass(frozen=True)
class IdentityState:
    case: str
    stage: str = "generate"  # generate / write / stdout / terminal
    terminal: bool = False
    exit_code: int = 0
    stdout_shape: str = ""
    stderr_reason: str = ""
    uses_exclusive_helper: bool = False
    direct_write_used: bool = False
    overwrite_occurred: bool = False
    env_exists_initially: bool = False
    env_content_final: str = ""
    env_mode: int = 0
    key_field_count: int = 0
    keys_distinct: bool = False
    xmtp_env_dev: bool = False
    trailing_newline: bool = False
    address_visible: bool = False
    private_key_visible_in_stdout: bool = False
    db_key_visible_in_stdout: bool = False


IDENTITY_INITIAL = tuple(IdentityState(case, env_exists_initially=exists) for case, exists in IDENTITY_CASES.items())


def _identity_finish(state: IdentityState, **updates) -> IdentityState:
    return replace(state, stage="terminal", terminal=True, **updates)


def _identity_steps(state: IdentityState, mutation: IdentityMutation) -> Iterable[tuple[str, IdentityState]]:
    if state.terminal:
        return
    exists = IDENTITY_CASES[state.case]

    if state.stage == "generate":
        distinct = mutation != "env-key-reused-or-missing"
        count = 2 if distinct else 1
        action = "identity create generates a wallet key and an independent database encryption key"
        if not distinct:
            action = "mutation: identity create reuses or omits one secret key"
        yield action, replace(
            state,
            stage="write",
            key_field_count=count,
            keys_distinct=distinct,
            xmtp_env_dev=True,
            trailing_newline=True,
        )
        return

    if state.stage == "write":
        direct = mutation == "direct-writefile-used"
        overwrite = direct or mutation == "existing-env-overwritten"
        if exists and not overwrite:
            yield "the exclusive secure write sees an existing .env and fails before stdout", _identity_finish(
                state,
                exit_code=1,
                stderr_reason="command_failed",
                uses_exclusive_helper=True,
                direct_write_used=False,
                overwrite_occurred=False,
                env_content_final="original-env",
                env_mode=0o600,
            )
            return
        mechanism_action = "identity secrets are written through writeTextSecureExclusive"
        if direct:
            mechanism_action = "mutation: identity secrets are written directly with writeFile"
        elif mutation == "existing-env-overwritten":
            mechanism_action = "mutation: the exclusive boundary is bypassed and an existing .env is overwritten"
        yield mechanism_action, replace(
            state,
            stage="stdout",
            uses_exclusive_helper=not direct,
            direct_write_used=direct,
            overwrite_occurred=exists and overwrite,
            env_content_final="generated-env",
            env_mode=0o600,
        )
        return

    if state.stage == "stdout":
        leaked = mutation == "secrets-echoed"
        action = "success stdout is exactly the lowercase account address JSON"
        if leaked:
            action = "mutation: private key material is echoed to standard output"
        yield action, _identity_finish(
            state,
            exit_code=0,
            stdout_shape="address-json-plus-secrets" if leaked else "address-json-only",
            address_visible=True,
            private_key_visible_in_stdout=leaked,
            db_key_visible_in_stdout=leaked,
        )


def identity_create_writes_env_only_through_exclusive_secure_private_write(state: IdentityState) -> bool:
    if not state.terminal or state.exit_code != 0:
        return True
    return (
        state.uses_exclusive_helper
        and not state.direct_write_used
        and not state.overwrite_occurred
        and state.env_mode == 0o600
    )


def identity_success_stdout_contains_only_lowercase_address_json_never_secret_keys(state: IdentityState) -> bool:
    if not state.terminal or state.exit_code != 0:
        return True
    return (
        state.stdout_shape == "address-json-only"
        and state.address_visible
        and not state.private_key_visible_in_stdout
        and not state.db_key_visible_in_stdout
    )


def preexisting_identity_env_fails_closed_and_preserves_original_content(state: IdentityState) -> bool:
    if state.case != "create-existing-env" or not state.terminal:
        return True
    return (
        state.exit_code == 1
        and state.stderr_reason == "command_failed"
        and not state.overwrite_occurred
        and state.env_content_final == "original-env"
    )


def generated_identity_env_has_two_distinct_secret_keys_and_dev_transport_shape(state: IdentityState) -> bool:
    if not state.terminal or state.exit_code != 0:
        return True
    return state.key_field_count == 2 and state.keys_distinct and state.xmtp_env_dev and state.trailing_newline


def fmt_identity(state: IdentityState) -> str:
    return (
        f"identity[{state.case}, exit={state.exit_code}, stdout={state.stdout_shape or '-'}, "
        f"exclusive={state.uses_exclusive_helper}, overwrite={state.overwrite_occurred}, keys={state.key_field_count}]"
    )


# ── Harness ─────────────────────────────────────────────────────────────


def _atomic_check(invariant: str, predicate, mutation: AtomicMutation = "none"):
    return bfs_check(
        model=ATOMIC_MODEL if mutation == "none" else f"{ATOMIC_MODEL}/{mutation}",
        invariant=invariant,
        initial=ATOMIC_INITIAL,
        successors=lambda state: _atomic_steps(state, mutation),
        holds=predicate,
    )


def _mcp_check(invariant: str, predicate, mutation: McpMutation = "none"):
    return bfs_check(
        model=MCP_MODEL if mutation == "none" else f"{MCP_MODEL}/{mutation}",
        invariant=invariant,
        initial=MCP_INITIAL,
        successors=lambda state: _mcp_steps(state, mutation),
        holds=predicate,
    )


def _secure_check(invariant: str, predicate, mutation: SecureMutation = "none"):
    return bfs_check(
        model=SECURE_MODEL if mutation == "none" else f"{SECURE_MODEL}/{mutation}",
        invariant=invariant,
        initial=SECURE_INITIAL,
        successors=lambda state: _secure_steps(state, mutation),
        holds=predicate,
    )


def _identity_check(invariant: str, predicate, mutation: IdentityMutation = "none"):
    return bfs_check(
        model=IDENTITY_MODEL if mutation == "none" else f"{IDENTITY_MODEL}/{mutation}",
        invariant=invariant,
        initial=IDENTITY_INITIAL,
        successors=lambda state: _identity_steps(state, mutation),
        holds=predicate,
    )


ATOMIC_SPECS = (
    ("successful atomic config writes end live at exactly 0600 through atomic rename", successful_atomic_config_writes_end_live_at_exactly_0600_through_atomic_rename),
    ("existing config backups keep exact content 0600 and at most five generations", existing_config_backups_keep_exact_content_0600_and_at_most_five_generations),
    ("unsafe invalid or oversize config inputs fail before any target mutation", unsafe_invalid_or_oversize_config_inputs_fail_before_any_target_mutation),
    ("noop atomic edit decisions never rotate or mutate the target", noop_atomic_edit_decisions_never_rotate_or_mutate_the_target),
)

MCP_SPECS = (
    ("symlinked or nonregular mcp files never import connections where nofollow exists", symlinked_or_nonregular_mcp_files_never_import_connections),
    ("successful mcp imports use private regular files inside exact size bounds", successful_mcp_imports_use_private_regular_files_inside_exact_size_bounds),
    ("successful mcp imports require exact token schema and loopback http mcp url", successful_mcp_imports_require_exact_token_schema_and_loopback_http_mcp_url),
    ("mcp import failures are uniform closed and hide secret path details", mcp_import_failures_are_uniform_closed_and_hide_secret_path_details),
)

SECURE_SPECS = (
    ("successful exclusive writes create exact private content after fsync and directory sync", successful_exclusive_writes_create_exact_private_content_after_fsync_and_directory_sync),
    ("existing exclusive destinations fail command failed without overwrite or content change", existing_exclusive_destinations_fail_command_failed_without_overwrite_or_content_change),
    ("exclusive publish uses hardlink never rename and modeled cleanup leaves no temp files", exclusive_publish_uses_hardlink_never_rename_and_modeled_cleanup_leaves_no_temp_files),
    ("exclusive write never exposes partial destination content", exclusive_write_never_exposes_partial_destination_content),
)

IDENTITY_SPECS = (
    ("identity create writes env only through exclusive secure private write", identity_create_writes_env_only_through_exclusive_secure_private_write),
    ("identity success stdout contains only lowercase address json never secret keys", identity_success_stdout_contains_only_lowercase_address_json_never_secret_keys),
    ("preexisting identity env fails closed and preserves original content", preexisting_identity_env_fails_closed_and_preserves_original_content),
    ("generated identity env has two distinct secret keys and dev transport shape", generated_identity_env_has_two_distinct_secret_keys_and_dev_transport_shape),
)


def run_checks(*, mutate: bool = False):
    if not mutate:
        checks = [(_atomic_check(name, predicate), fmt_atomic, "proved") for name, predicate in ATOMIC_SPECS]
        checks.extend((_mcp_check(name, predicate), fmt_mcp, "proved") for name, predicate in MCP_SPECS)
        checks.extend((_secure_check(name, predicate), fmt_secure, "proved") for name, predicate in SECURE_SPECS)
        checks.extend((_identity_check(name, predicate), fmt_identity, "proved") for name, predicate in IDENTITY_SPECS)
        return checks

    atomic_variants = (
        ("preserve-insecure-mode", "mutation preserving 0640 violates the forced live 0600 boundary", successful_atomic_config_writes_end_live_at_exactly_0600_through_atomic_rename),
        ("backup-mode-not-repaired", "mutation leaving backup.1 group-readable violates forced backup privacy", existing_config_backups_keep_exact_content_0600_and_at_most_five_generations),
        ("oldest-backup-retained", "mutation keeping a sixth backup violates rolling retention", existing_config_backups_keep_exact_content_0600_and_at_most_five_generations),
        ("unsafe-target-accepted", "mutation accepting symlink or hardlink targets crosses validation", unsafe_invalid_or_oversize_config_inputs_fail_before_any_target_mutation),
        ("noop-still-writes", "mutation writing a noop decision violates target preservation", noop_atomic_edit_decisions_never_rotate_or_mutate_the_target),
    )
    mcp_variants = (
        ("nofollow-omitted", "mutation omitting O_NOFOLLOW imports a symlink target", symlinked_or_nonregular_mcp_files_never_import_connections),
        ("fstat-skipped", "mutation skipping opened-inode fstat imports a nonregular file", symlinked_or_nonregular_mcp_files_never_import_connections),
        ("permission-size-unchecked", "mutation ignoring mode or size admits an unsafe mcp.json", successful_mcp_imports_use_private_regular_files_inside_exact_size_bounds),
        ("schema-relaxed", "mutation relaxing token or URL schema admits a wrong endpoint", successful_mcp_imports_require_exact_token_schema_and_loopback_http_mcp_url),
        ("raw-import-error-exposed", "mutation exposing raw import errors leaks secret path detail", mcp_import_failures_are_uniform_closed_and_hide_secret_path_details),
    )
    secure_variants = (
        ("insecure-mode", "mutation using group-readable mode violates private identity creation", successful_exclusive_writes_create_exact_private_content_after_fsync_and_directory_sync),
        ("rename-overwrites-exclusive", "mutation publishing with rename overwrites an existing identity", existing_exclusive_destinations_fail_command_failed_without_overwrite_or_content_change),
        ("overwrite-error-not-normalized", "mutation leaking raw EEXIST breaks the closed overwrite error", existing_exclusive_destinations_fail_command_failed_without_overwrite_or_content_change),
        ("temp-left-behind", "mutation leaving temporary files violates atomic cleanup", exclusive_publish_uses_hardlink_never_rename_and_modeled_cleanup_leaves_no_temp_files),
        ("direct-target-write", "mutation writing the destination directly exposes partial content", exclusive_write_never_exposes_partial_destination_content),
    )
    identity_variants = (
        ("direct-writefile-used", "mutation bypassing writeTextSecureExclusive breaks the identity write boundary", identity_create_writes_env_only_through_exclusive_secure_private_write),
        ("secrets-echoed", "mutation echoing identity secrets leaks keys to stdout", identity_success_stdout_contains_only_lowercase_address_json_never_secret_keys),
        ("existing-env-overwritten", "mutation overwriting an existing .env destroys identity material", preexisting_identity_env_fails_closed_and_preserves_original_content),
        ("env-key-reused-or-missing", "mutation reusing or omitting identity keys breaks the two-secret shape", generated_identity_env_has_two_distinct_secret_keys_and_dev_transport_shape),
    )

    checks = []
    for mutation, invariant, predicate in atomic_variants:
        checks.append((_atomic_check(invariant, predicate, mutation), fmt_atomic, "counterexample"))
    for mutation, invariant, predicate in mcp_variants:
        checks.append((_mcp_check(invariant, predicate, mutation), fmt_mcp, "counterexample"))
    for mutation, invariant, predicate in secure_variants:
        checks.append((_secure_check(invariant, predicate, mutation), fmt_secure, "counterexample"))
    for mutation, invariant, predicate in identity_variants:
        checks.append((_identity_check(invariant, predicate, mutation), fmt_identity, "counterexample"))
    return checks
