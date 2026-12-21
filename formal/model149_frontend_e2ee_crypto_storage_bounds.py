"""Bounded Wave 212A frontend E2EE crypto, storage & helper bounds (model149).

Anchors only the 20 zero-overlap already-merged frontend/src/lib/** files:
- deferNonCritical.ts, detectedAssistants.ts,
  encryptedAttachmentChunkCrypto.ts, encryptedAttachmentChunkFormat.ts,
  encryptedAttachmentChunkTransfers.ts, encryptedAttachmentChunks.ts,
  encryptedDrafts.ts, encryptedRoomChecklist.ts, envelopeView.ts,
  localHelper.ts, localPrefs.ts, ownerConsole.ts, personalAgentCatalog.ts,
  remoteMcp.ts, roomArchivePrefs.ts, roomIdentity.ts, roomTabs.ts,
  roomTemplate.ts, routeLoaders.ts, routePrefetch.ts

Zero overlap with open PRs or sibling waves. All family IDs use ``m149_e2ee_``.
No credential literals appear in this model or any counterexample output.
"""

from collections import defaultdict
from itertools import product

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave212a-frontend-e2ee-crypto-storage-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

DEFER_NON_CRITICAL = "frontend/src/lib/deferNonCritical.ts"
DETECTED_ASSISTANTS = "frontend/src/lib/detectedAssistants.ts"
CHUNK_CRYPTO = "frontend/src/lib/encryptedAttachmentChunkCrypto.ts"
CHUNK_FORMAT = "frontend/src/lib/encryptedAttachmentChunkFormat.ts"
CHUNK_TRANSFERS = "frontend/src/lib/encryptedAttachmentChunkTransfers.ts"
CHUNK_BARREL = "frontend/src/lib/encryptedAttachmentChunks.ts"
ENCRYPTED_DRAFTS = "frontend/src/lib/encryptedDrafts.ts"
ENCRYPTED_CHECKLIST = "frontend/src/lib/encryptedRoomChecklist.ts"
ENVELOPE_VIEW = "frontend/src/lib/envelopeView.ts"
LOCAL_HELPER = "frontend/src/lib/localHelper.ts"
LOCAL_PREFS = "frontend/src/lib/localPrefs.ts"
OWNER_CONSOLE = "frontend/src/lib/ownerConsole.ts"
PERSONAL_AGENT_CATALOG = "frontend/src/lib/personalAgentCatalog.ts"
REMOTE_MCP = "frontend/src/lib/remoteMcp.ts"
ROOM_ARCHIVE_PREFS = "frontend/src/lib/roomArchivePrefs.ts"
ROOM_IDENTITY = "frontend/src/lib/roomIdentity.ts"
ROOM_TABS = "frontend/src/lib/roomTabs.ts"
ROOM_TEMPLATE = "frontend/src/lib/roomTemplate.ts"
ROUTE_LOADERS = "frontend/src/lib/routeLoaders.ts"
ROUTE_PREFETCH = "frontend/src/lib/routePrefetch.ts"


def matrix(path, family, fragments, rows, evaluate, faults, *, gap=2400):
    register_matrix(CHECKS, SOURCE_ANCHORS, path, family, fragments, rows, evaluate, faults, gap=gap)


def observable_rows(rows, evaluate, faults):
    for name, state, expected in rows:
        if any(evaluate(state, fault) != expected for fault in faults):
            yield name, state, expected


def computed_rows(items, evaluate):
    for name, state in items:
        yield name, state, evaluate(state, None)


def bool_items(bits):
    labels = tuple(f"b{i}" for i in range(bits))
    for vals in product((False, True), repeat=bits):
        yield "-".join(f"{lbl}{int(v)}" for lbl, v in zip(labels, vals)), vals


# ==============================================================================
# 1. frontend/src/lib/deferNonCritical.ts
# ==============================================================================

def _e2ee_defer_lifecycle(state, fault):
    has_window, already_settled, event = state
    if not has_window and fault != "attach-ssr":
        return "noop_ssr"
    if already_settled and fault != "double-fire":
        return "ignored"
    if event == "fire":
        return "fired_and_cleaned"
    if event == "cancel":
        return "cancelled_and_cleaned"
    return "armed"


matrix(DEFER_NON_CRITICAL, "m149_e2ee_defer_lifecycle", (
    'if (typeof window === "undefined") {',
    "if (settled) return;",
    "settled = true;",
    "cleanup();",
    "callback();",
    "if (settled) return;",
    "settled = true;",
    "cleanup();",
), observable_rows(
    computed_rows(
        (
            (f"w{int(w)}-s{int(s)}-{ev}", (w, s, ev))
            for w in (False, True)
            for s in (False, True)
            for ev in ("fire", "cancel", "idle")
        ),
        _e2ee_defer_lifecycle,
    ),
    _e2ee_defer_lifecycle,
    ("attach-ssr", "double-fire"),
), _e2ee_defer_lifecycle, ("attach-ssr", "double-fire"))


# ==============================================================================
# 2. frontend/src/lib/detectedAssistants.ts
# ==============================================================================

def _e2ee_detected_entry_filter(state, fault):
    has_container, is_string, is_object, any_false_flag, known_alias, is_dup = state
    if not has_container and fault != "accept-no-container":
        return "empty"
    if (not is_string and not is_object) and fault != "accept-non-obj":
        return "ignore"
    if is_object and any_false_flag and fault != "ignore-false-flag":
        return "ignore"
    if not known_alias and fault != "emit-unknown":
        return "ignore"
    if is_dup and fault != "emit-dup":
        return "dedup"
    return "emit_canonical"


matrix(DETECTED_ASSISTANTS, "m149_e2ee_detected_entry_filter", (
    "if (falseFlags.some((value) => value === false)) return null;",
    "if (!container) return [];",
    "if (!raw.detected) continue;",
    "if (!canonical || byKey.has(canonical.key)) continue;",
), observable_rows(
    computed_rows(bool_items(6), _e2ee_detected_entry_filter),
    _e2ee_detected_entry_filter,
    ("accept-no-container", "accept-non-obj", "ignore-false-flag", "emit-unknown", "emit-dup"),
), _e2ee_detected_entry_filter, ("accept-no-container", "accept-non-obj", "ignore-false-flag", "emit-unknown", "emit-dup"))


def _e2ee_detected_bool_map(state, fault):
    is_bool, val_true = state
    if is_bool:
        return "emit_key" if (val_true or fault == "emit-false-bool") else "skip"
    return "parse_object"


matrix(DETECTED_ASSISTANTS, "m149_e2ee_detected_bool_map", (
    'if (typeof entry === "boolean") {',
    "if (entry) rawEntries.push({ keyText: key, detected: true });",
    "continue;",
    "const parsed = entryParts(entry, key);",
), observable_rows(
    computed_rows(bool_items(2), _e2ee_detected_bool_map),
    _e2ee_detected_bool_map,
    ("emit-false-bool",),
), _e2ee_detected_bool_map, ("emit-false-bool",))


# ==============================================================================
# 3. frontend/src/lib/encryptedAttachmentChunkCrypto.ts
# ==============================================================================

def _e2ee_chunk_encrypt_guards(state, fault):
    size_ok, id_ok, name_ok, mime_ok = state
    if not size_ok and fault != "allow-oversize":
        return "too_large"
    if not id_ok and fault != "allow-bad-id":
        return "invalid_input"
    if not name_ok and fault != "allow-bad-name":
        return "invalid_input"
    if not mime_ok and fault != "allow-bad-mime":
        return "invalid_input"
    return "encrypt"


matrix(CHUNK_CRYPTO, "m149_e2ee_chunk_encrypt_guards", (
    "if (bytes.byteLength > MAX_ENCRYPTED_ATTACHMENT_BYTES) {",
    'throw new ChunkedAttachmentError("too_large",',
    "if (!input.attachmentId.trim() || input.attachmentId.length > 96) throw invalidInput(",
    "if (typeof input.fileName !== \"string\" || input.fileName.length > MAX_FILE_NAME_CHARS) throw invalidInput(",
    "if (typeof mimeType !== \"string\" || mimeType.length > MAX_MIME_TYPE_CHARS) throw invalidInput(",
), observable_rows(
    computed_rows(bool_items(4), _e2ee_chunk_encrypt_guards),
    _e2ee_chunk_encrypt_guards,
    ("allow-oversize", "allow-bad-id", "allow-bad-name", "allow-bad-mime"),
), _e2ee_chunk_encrypt_guards, ("allow-oversize", "allow-bad-id", "allow-bad-name", "allow-bad-mime"))


def _e2ee_chunk_read_manifest(state, fault):
    bucket_ok, decoded_ok, sha_ok, decrypt_ok, len_magic_ok, json_len_ok = state
    if not bucket_ok and fault != "skip-bucket":
        return None
    if not decoded_ok and fault != "skip-b64":
        return None
    if not sha_ok and fault != "skip-sha":
        return None
    if not decrypt_ok and fault != "skip-decrypt":
        return None
    if not len_magic_ok and fault != "skip-magic":
        return None
    if not json_len_ok and fault != "skip-json-len":
        return None
    return "validated_manifest"


matrix(CHUNK_CRYPTO, "m149_e2ee_chunk_read_manifest", (
    "if (envelope.ciphertextSizeBucket !== CHUNKED_ATTACHMENT_MANIFEST_BUCKET_BYTES) return null;",
    "if (!iv || !ciphertext || !keyBytes) return null;",
    "if (await sha256Hex(subtle, ciphertext) !== envelope.ciphertextSha256.toLowerCase()) return null;",
    "if (plaintext.byteLength !== MANIFEST_PLAINTEXT_BYTES) return null;",
    "if (plaintext[index] !== MANIFEST_MAGIC[index]) return null;",
    "if (jsonLength > plaintext.byteLength - 8) return null;",
), observable_rows(
    computed_rows(bool_items(6), _e2ee_chunk_read_manifest),
    _e2ee_chunk_read_manifest,
    ("skip-bucket", "skip-b64", "skip-sha", "skip-decrypt", "skip-magic", "skip-json-len"),
), _e2ee_chunk_read_manifest, ("skip-bucket", "skip-b64", "skip-sha", "skip-decrypt", "skip-magic", "skip-json-len"))


def _e2ee_chunk_decrypt_gates(state, fault):
    manifest_ok, conflicted, chunks_complete, size_ok, digest_ok, pt_sha_ok = state
    if not manifest_ok and fault != "skip-manifest":
        return "invalid_manifest"
    if conflicted and fault != "skip-conflict":
        return "integrity_mismatch"
    if not chunks_complete and fault != "skip-complete":
        return "incomplete"
    if not size_ok and fault != "skip-size":
        return "integrity_mismatch"
    if not digest_ok and fault != "skip-digest":
        return "integrity_mismatch"
    if not pt_sha_ok and fault != "skip-pt-sha":
        return "integrity_mismatch"
    return "plaintext"


matrix(CHUNK_CRYPTO, "m149_e2ee_chunk_decrypt_gates", (
    'if (!manifest) throw new ChunkedAttachmentError("invalid_manifest",',
    "if (entry?.conflicted) throw integrityMismatch();",
    "if (manifest.chunkCount > 0 && (!entry || entry.chunks.size < manifest.chunkCount)) throw incomplete();",
    "if (ciphertext.byteLength !== expectedPlaintextBytes + AES_GCM_TAG_BYTES) throw integrityMismatch();",
    "if (actualDigest !== expectedDigest) throw integrityMismatch();",
    "if (actualPlaintextDigest !== manifest.plaintextSha256) throw integrityMismatch();",
), observable_rows(
    computed_rows(bool_items(6), _e2ee_chunk_decrypt_gates),
    _e2ee_chunk_decrypt_gates,
    ("skip-manifest", "skip-conflict", "skip-complete", "skip-size", "skip-digest", "skip-pt-sha"),
), _e2ee_chunk_decrypt_gates, ("skip-manifest", "skip-conflict", "skip-complete", "skip-size", "skip-digest", "skip-pt-sha"), gap=3500)


# ==============================================================================
# 4. frontend/src/lib/encryptedAttachmentChunkFormat.ts
# ==============================================================================

def _e2ee_fmt_validate_manifest(state, fault):
    ver_kind_ok, id_ok, size_ok, sha_ok, count_ok, digests_iv_ok = state
    if not ver_kind_ok and fault != "skip-ver":
        return False
    if not id_ok and fault != "skip-id":
        return False
    if not size_ok and fault != "skip-size":
        return False
    if not sha_ok and fault != "skip-sha":
        return False
    if not count_ok and fault != "skip-count":
        return False
    if not digests_iv_ok and fault != "skip-iv":
        return False
    return True


matrix(CHUNK_FORMAT, "m149_e2ee_fmt_validate_manifest", (
    'if (!record || record.v !== 1 || record.kind !== "encrypted-attachment-manifest") return null;',
    "if (typeof attachmentId !== \"string\" || !attachmentId.trim() || attachmentId.length > 96) return null;",
    "if (typeof byteSize !== \"number\" || !Number.isSafeInteger(byteSize) || byteSize < 0 || byteSize > MAX_ENCRYPTED_ATTACHMENT_BYTES) return null;",
    "if (typeof plaintextSha256 !== \"string\" || !SHA256_HEX_PATTERN.test(plaintextSha256)) return null;",
    "if (chunkCount !== expectedChunkCount(byteSize)) return null;",
    "if (typeof baseIv !== \"string\" || base64UrlDecodedLength(baseIv) !== AES_GCM_IV_BYTES) return null;",
), observable_rows(
    computed_rows(bool_items(6), _e2ee_fmt_validate_manifest),
    _e2ee_fmt_validate_manifest,
    ("skip-ver", "skip-id", "skip-size", "skip-sha", "skip-count", "skip-iv"),
), _e2ee_fmt_validate_manifest, ("skip-ver", "skip-id", "skip-size", "skip-sha", "skip-count", "skip-iv"))


def _e2ee_fmt_parse_frame(state, fault):
    has_prefix, wire_ok, ver_kind_ok, id_ok, idx_ok, b64_ok = state
    if not has_prefix and fault != "skip-prefix":
        return False
    if not wire_ok and fault != "skip-wire":
        return False
    if not ver_kind_ok and fault != "skip-ver":
        return False
    if not id_ok and fault != "skip-id":
        return False
    if not idx_ok and fault != "skip-idx":
        return False
    if not b64_ok and fault != "skip-b64":
        return False
    return True


matrix(CHUNK_FORMAT, "m149_e2ee_fmt_parse_frame", (
    "if (!content.startsWith(CHUNKED_ATTACHMENT_FRAME_PREFIX)) return null;",
    "if (new TextEncoder().encode(content).byteLength > CHUNKED_ATTACHMENT_MAX_FRAME_WIRE_BYTES) return null;",
    'if (!record || record.v !== 1 || record.kind !== "encrypted-attachment-chunk") return null;',
    "if (typeof attachmentId !== \"string\" || !attachmentId.trim() || attachmentId.length > 96) return null;",
    "if (typeof index !== \"number\" || !Number.isSafeInteger(index) || index < 0 || index >= MAX_CHUNKED_ATTACHMENT_CHUNKS) return null;",
    "if (!ciphertext) return null;",
), observable_rows(
    computed_rows(bool_items(6), _e2ee_fmt_parse_frame),
    _e2ee_fmt_parse_frame,
    ("skip-prefix", "skip-wire", "skip-ver", "skip-id", "skip-idx", "skip-b64"),
), _e2ee_fmt_parse_frame, ("skip-prefix", "skip-wire", "skip-ver", "skip-id", "skip-idx", "skip-b64"))


def _e2ee_fmt_should_chunk(state, fault):
    safe_int, gt_threshold, le_max = state
    if not safe_int and fault != "allow-non-int":
        return False
    if not gt_threshold and fault != "chunk-small":
        return False
    if not le_max and fault != "chunk-over-max":
        return False
    return True


matrix(CHUNK_FORMAT, "m149_e2ee_fmt_should_chunk", (
    "export function shouldUseChunkedAttachment(byteSize: number): boolean {",
    "return Number.isSafeInteger(byteSize) && byteSize > 240 * 1024 && byteSize <= MAX_ENCRYPTED_ATTACHMENT_BYTES;",
), observable_rows(
    computed_rows(bool_items(3), _e2ee_fmt_should_chunk),
    _e2ee_fmt_should_chunk,
    ("allow-non-int", "chunk-small", "chunk-over-max"),
), _e2ee_fmt_should_chunk, ("allow-non-int", "chunk-small", "chunk-over-max"))


# ==============================================================================
# 5. frontend/src/lib/encryptedAttachmentChunkTransfers.ts
# ==============================================================================

def _e2ee_xfer_ingest(state, fault):
    idx_ok, size_ok, exists, same_bytes = state
    if not idx_ok and fault != "allow-bad-idx":
        return "reject"
    if not size_ok and fault != "allow-bad-size":
        return "reject"
    if exists:
        if same_bytes:
            return "noop_dup"
        return "mark_conflict" if fault != "overwrite-conflict" else "stored"
    return "stored"


matrix(CHUNK_TRANSFERS, "m149_e2ee_xfer_ingest", (
    "if (index < 0 || index >= MAX_CHUNKED_ATTACHMENT_CHUNKS) return false;",
    "if (ciphertext.byteLength < AES_GCM_TAG_BYTES || ciphertext.byteLength > CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES + AES_GCM_TAG_BYTES) return false;",
    "if (existing) {",
    "if (sameBytes(existing, ciphertext)) return false;",
    "entry.conflicted = true;",
    "return false;",
), observable_rows(
    computed_rows(bool_items(4), _e2ee_xfer_ingest),
    _e2ee_xfer_ingest,
    ("allow-bad-idx", "allow-bad-size", "overwrite-conflict"),
), _e2ee_xfer_ingest, ("allow-bad-idx", "allow-bad-size", "overwrite-conflict"))


def _e2ee_xfer_send_state(state, fault):
    has_outbound, already_active, aborted, failed = state
    if not has_outbound and fault != "skip-missing":
        return "missing_outbound"
    if already_active and fault != "allow-concurrent":
        return "send_in_progress"
    if aborted and fault != "ignore-abort":
        return "cancelled"
    if failed and fault != "ignore-fail":
        return "failed"
    return "sent"


matrix(CHUNK_TRANSFERS, "m149_e2ee_xfer_send_state", (
    "if (!outbound) {",
    'throw new ChunkedAttachmentError("missing_outbound",',
    "if (outbound.activeController) {",
    'throw new ChunkedAttachmentError("send_in_progress",',
    'writeSendProgress(input.attachmentId, { status: "sent", sentChunks, totalChunks, updatedAt: Date.now() });',
    'writeSendProgress(input.attachmentId, { status: "cancelled", sentChunks, totalChunks, updatedAt: Date.now() });',
    'writeSendProgress(input.attachmentId, { status: "failed", sentChunks, totalChunks, updatedAt: Date.now() });',
), observable_rows(
    computed_rows(bool_items(4), _e2ee_xfer_send_state),
    _e2ee_xfer_send_state,
    ("skip-missing", "allow-concurrent", "ignore-abort", "ignore-fail"),
), _e2ee_xfer_send_state, ("skip-missing", "allow-concurrent", "ignore-abort", "ignore-fail"))


def _e2ee_xfer_cancel(state, fault):
    has_ctrl, has_progress, is_sending = state
    if not has_ctrl and fault != "cancel-no-ctrl":
        return "noop"
    if not has_progress and fault != "cancel-no-prog":
        return "noop"
    if not is_sending and fault != "cancel-terminal":
        return "noop"
    return "cancelling_abort"


matrix(CHUNK_TRANSFERS, "m149_e2ee_xfer_cancel", (
    'if (!outbound?.activeController || !progress || progress.status !== "sending") return;',
    'writeSendProgress(attachmentId, { ...progress, status: "cancelling", updatedAt: Date.now() });',
    "outbound.activeController.abort();",
), observable_rows(
    computed_rows(bool_items(3), _e2ee_xfer_cancel),
    _e2ee_xfer_cancel,
    ("cancel-no-ctrl", "cancel-no-prog", "cancel-terminal"),
), _e2ee_xfer_cancel, ("cancel-no-ctrl", "cancel-no-prog", "cancel-terminal"))


# ==============================================================================
# 6. frontend/src/lib/encryptedAttachmentChunks.ts
# ==============================================================================

def _e2ee_barrel_exports(state, fault):
    surface = state[0]
    if surface == "format":
        return "ok" if fault != "drop-format" else "missing"
    if surface == "crypto":
        return "ok" if fault != "drop-crypto" else "missing"
    return "ok" if fault != "drop-transfers" else "missing"


matrix(CHUNK_BARREL, "m149_e2ee_barrel_exports", (
    'from "./encryptedAttachmentChunkFormat";',
    'from "./encryptedAttachmentChunkCrypto";',
    'from "./encryptedAttachmentChunkTransfers";',
), observable_rows(
    computed_rows(
        ((s, (s,)) for s in ("format", "crypto", "transfers")),
        _e2ee_barrel_exports,
    ),
    _e2ee_barrel_exports,
    ("drop-format", "drop-crypto", "drop-transfers"),
), _e2ee_barrel_exports, ("drop-format", "drop-crypto", "drop-transfers"))


# ==============================================================================
# 7. frontend/src/lib/encryptedDrafts.ts
# ==============================================================================

def _e2ee_draft_open_recovery(state, fault):
    has_material, has_storage, gen_cmp, decrypt_ok, multi_recovered = state
    if (not has_material or not has_storage) and fault != "open-locked":
        return "null"
    if gen_cmp == "older":
        return "purge_skip" if fault != "keep-older" else "decrypt"
    if gen_cmp == "newer":
        return "skip" if fault != "decrypt-newer" else "decrypt"
    if not decrypt_ok and fault != "keep-corrupt":
        return "purge_corrupt"
    return "conflicted" if (multi_recovered and fault != "hide-conflict") else "ready"


matrix(ENCRYPTED_DRAFTS, "m149_e2ee_draft_open_recovery", (
    "if (!material || !storage) return null;",
    "if (recordGeneration === null || recordGeneration < generation) {",
    "if (storage.getItem(candidate) === raw) storage.removeItem(candidate);",
    "if (recordGeneration !== generation) continue;",
    "conflicted: recovered.size > 1,",
), observable_rows(
    computed_rows(
        (
            (f"m{int(m)}-s{int(s)}-{g}-d{int(d)}-c{int(c)}", (m, s, g, d, c))
            for m, s, d, c in product((False, True), repeat=4)
            for g in ("older", "equal", "newer")
        ),
        _e2ee_draft_open_recovery,
    ),
    _e2ee_draft_open_recovery,
    ("open-locked", "keep-older", "decrypt-newer", "keep-corrupt", "hide-conflict"),
), _e2ee_draft_open_recovery, ("open-locked", "keep-older", "decrypt-newer", "keep-corrupt", "hide-conflict"))


def _e2ee_draft_save_guard(state, fault):
    closed, unchanged, gen_matches, non_empty = state
    if (closed or unchanged) and fault != "save-closed":
        return "noop"
    if not gen_matches and fault != "save-stale-gen":
        return "noop"
    return "write_and_prune" if non_empty else "prune_only"


matrix(ENCRYPTED_DRAFTS, "m149_e2ee_draft_save_guard", (
    "if (closed || nextText === lastText) return;",
    "if (currentIdentityGeneration(normalizedIdentity, storage) !== generation) return;",
    "if (nextText) {",
    "storage.setItem(revisionKey, raw);",
    "if (storage.getItem(revisionKey) === raw) storage.removeItem(revisionKey);",
), observable_rows(
    computed_rows(bool_items(4), _e2ee_draft_save_guard),
    _e2ee_draft_save_guard,
    ("save-closed", "save-stale-gen"),
), _e2ee_draft_save_guard, ("save-closed", "save-stale-gen"))


def _e2ee_draft_record_schema(state, fault):
    is_obj, ver_ok, iv_hex, ct_hex, gen_ok = state
    if not is_obj and fault != "skip-obj":
        return False
    if not ver_ok and fault != "skip-ver":
        return False
    if not iv_hex and fault != "skip-iv":
        return False
    if not ct_hex and fault != "skip-ct":
        return False
    if not gen_ok and fault != "skip-gen":
        return False
    return True


matrix(ENCRYPTED_DRAFTS, "m149_e2ee_draft_record_schema", (
    'if (!parsed || typeof parsed !== "object" || !("v" in parsed) || (parsed.v !== 1 && parsed.v !== 2)',
    '|| !("iv" in parsed) || !isHex(parsed.iv) || !("ct" in parsed) || !isHex(parsed.ct) || !validGeneration) {',
    'throw new Error("Invalid draft record");',
), observable_rows(
    computed_rows(bool_items(5), _e2ee_draft_record_schema),
    _e2ee_draft_record_schema,
    ("skip-obj", "skip-ver", "skip-iv", "skip-ct", "skip-gen"),
), _e2ee_draft_record_schema, ("skip-obj", "skip-ver", "skip-iv", "skip-ct", "skip-gen"))


# ==============================================================================
# 8. frontend/src/lib/encryptedRoomChecklist.ts
# ==============================================================================

def _e2ee_chk_save_load(state, fault):
    has_storage, has_key, has_subtle, all_empty = state
    if (not has_storage or not has_key or not has_subtle) and fault != "skip-guard":
        return "false"
    if all_empty and fault != "write-empty":
        return "remove_key"
    return "encrypt_and_write"


matrix(ENCRYPTED_CHECKLIST, "m149_e2ee_chk_save_load", (
    "if (!storage || !keyMaterial || !subtleCryptoAvailable()) return false;",
    "if (input.items.length === 0 && !input.sharedEvents?.length && !input.pendingEvents?.length) {",
    "storage.removeItem(storageKey);",
    "return true;",
    "storage.setItem(storageKey, JSON.stringify(record));",
), observable_rows(
    computed_rows(bool_items(4), _e2ee_chk_save_load),
    _e2ee_chk_save_load,
    ("skip-guard", "write-empty"),
), _e2ee_chk_save_load, ("skip-guard", "write-empty"))


def _e2ee_chk_snapshot_ver(state, fault):
    ver, items_is_arr, has_shared, has_pending = state
    if ver not in (1, 2, 3) and fault != "allow-v4":
        return "reject"
    if not items_is_arr and fault != "allow-non-arr":
        return "reject"
    shared = has_shared and ver != 1
    pending = has_pending and ver == 3
    if fault == "pending-in-v2" and ver == 2 and has_pending:
        pending = True
    return f"v{ver}:s{int(shared)}:p{int(pending)}"


matrix(ENCRYPTED_CHECKLIST, "m149_e2ee_chk_snapshot_ver", (
    'if ((container.v !== 1 && container.v !== 2 && container.v !== 3) || !Array.isArray(container.items)) throw new Error("bad checklist payload");',
    "const sharedEvents = container.v !== 1 && Array.isArray(container.sharedEvents)",
    "const pendingEvents = container.v === 3 && Array.isArray(container.pendingEvents)",
), observable_rows(
    computed_rows(
        (
            (f"v{v}-a{int(a)}-s{int(s)}-p{int(p)}", (v, a, s, p))
            for v in (1, 2, 3, 4)
            for a, s, p in product((False, True), repeat=3)
        ),
        _e2ee_chk_snapshot_ver,
    ),
    _e2ee_chk_snapshot_ver,
    ("allow-v4", "allow-non-arr", "pending-in-v2"),
), _e2ee_chk_snapshot_ver, ("allow-v4", "allow-non-arr", "pending-in-v2"))


def _e2ee_chk_transport_unreg(state, fault):
    has_transport, same_instance = state
    if not has_transport:
        return "unavailable"
    if same_instance or fault == "delete-other":
        return "deleted"
    return "kept_new"


matrix(ENCRYPTED_CHECKLIST, "m149_e2ee_chk_transport_unreg", (
    "transports.set(groupId, conversation);",
    "if (transports.get(groupId) === conversation) transports.delete(groupId);",
    "return Boolean(groupId && transports.has(groupId));",
), observable_rows(
    computed_rows(bool_items(2), _e2ee_chk_transport_unreg),
    _e2ee_chk_transport_unreg,
    ("delete-other",),
), _e2ee_chk_transport_unreg, ("delete-other",))


# ==============================================================================
# 9. frontend/src/lib/envelopeView.ts
# ==============================================================================

_ENVELOPE_KINDS = (
    "request", "consent_pending", "denial", "disclosure", "task",
    "result", "verdict", "action_request", "action_result", "member_revoked", "unknown",
)


def _e2ee_env_describe(state, fault):
    has_prefix, valid_json, kind = state
    if not has_prefix and fault != "parse-plain":
        return None
    if not valid_json and fault != "crash-json":
        return "unrecognized"
    if kind == "unknown":
        return "unrecognized" if fault != "empty-unknown" else ""
    return kind


matrix(ENVELOPE_VIEW, "m149_e2ee_env_describe", (
    "if (!text.startsWith(PREFIX)) return null;",
    'case "request":',
    'case "consent_pending":',
    'case "denial":',
    'case "disclosure": {',
    'case "task":',
    'case "result":',
    'case "verdict":',
    'case "action_request":',
    'case "action_result":',
    'case "member_revoked":',
    'return "【无法识别的结构化消息】";',
), observable_rows(
    computed_rows(
        (
            (f"p{int(p)}-j{int(j)}-{k}", (p, j, k))
            for p in (False, True)
            for j in (False, True)
            for k in _ENVELOPE_KINDS
            if (p and j) or k == "request"
        ),
        _e2ee_env_describe,
    ),
    _e2ee_env_describe,
    ("parse-plain", "crash-json", "empty-unknown"),
), _e2ee_env_describe, ("parse-plain", "crash-json", "empty-unknown"))


def _e2ee_env_label_has_own(state, fault):
    is_str, is_own = state
    if not is_str and fault != "allow-non-str":
        return "unknown"
    if is_own and fault != "skip-lookup":
        return "mapped"
    return "raw"


matrix(ENVELOPE_VIEW, "m149_e2ee_env_label_has_own", (
    'if (typeof value !== "string") return "未知";',
    "return Object.hasOwn(labels, value) ? labels[value] : value;",
), observable_rows(
    computed_rows(bool_items(2), _e2ee_env_label_has_own),
    _e2ee_env_label_has_own,
    ("allow-non-str", "skip-lookup"),
), _e2ee_env_label_has_own, ("allow-non-str", "skip-lookup"))


# ==============================================================================
# 10. frontend/src/lib/localHelper.ts
# ==============================================================================

def _e2ee_helper_preset_decision(state, fault):
    is_mobile, probe_running = state
    if is_mobile and fault != "skip-mobile":
        return "guide-mobile"
    return "open-helper" if (probe_running and fault != "skip-running") else "guide-install"


matrix(LOCAL_HELPER, "m149_e2ee_helper_preset_decision", (
    'if (isMobile) return "guide-mobile";',
    'return probe?.state === "running" ? "open-helper" : "guide-install";',
), observable_rows(
    computed_rows(bool_items(2), _e2ee_helper_preset_decision),
    _e2ee_helper_preset_decision,
    ("skip-mobile", "skip-running"),
), _e2ee_helper_preset_decision, ("skip-mobile", "skip-running"))


def _e2ee_helper_probe_outcome(state, fault):
    threw, is_type_error, res_ok, is_hello = state
    if threw:
        return "blocked" if (is_type_error and fault != "ignore-type-error") else "not-running"
    if not res_ok and fault != "accept-http-err":
        return "not-running"
    if not is_hello and fault != "accept-foreign":
        return "not-running"
    return "running"


matrix(LOCAL_HELPER, "m149_e2ee_helper_probe_outcome", (
    'if (err instanceof TypeError) return { state: "blocked" };',
    'return { state: "not-running" };',
    'if (!res.ok) return { state: "not-running" };',
    'if (!isHelperHello(body)) return { state: "not-running" };',
    'return { state: "running", hello: body };',
), observable_rows(
    computed_rows(bool_items(4), _e2ee_helper_probe_outcome),
    _e2ee_helper_probe_outcome,
    ("ignore-type-error", "accept-http-err", "accept-foreign"),
), _e2ee_helper_probe_outcome, ("ignore-type-error", "accept-http-err", "accept-foreign"))


def _e2ee_helper_snippet_redacted(state, fault):
    has_hex64, has_home_path, has_raw_bearer = state
    if has_hex64 and fault != "allow-hex64":
        return False
    if has_home_path and fault != "allow-home":
        return False
    if has_raw_bearer and fault != "allow-bearer":
        return False
    return True


matrix(LOCAL_HELPER, "m149_e2ee_helper_snippet_redacted", (
    "if (/[a-f0-9]{64}/iu.test(serialized)) return false;",
    "if (/(?:\\/home\\/|\\/Users\\/|\\/root\\/|[A-Za-z]:[\\\\\\/](?:Users|home)[\\\\\\/])/iu.test(serialized)) return false;",
    "if (/Bearer\\s+(?!<PARLOR_MCP_TOKEN>)[^\\s\"'`}]+/iu.test(serialized)) return false;",
    "return true;",
), observable_rows(
    computed_rows(bool_items(3), _e2ee_helper_snippet_redacted),
    _e2ee_helper_snippet_redacted,
    ("allow-hex64", "allow-home", "allow-bearer"),
), _e2ee_helper_snippet_redacted, ("allow-hex64", "allow-home", "allow-bearer"))


def _e2ee_helper_invite_error(state, fault):
    is_net, status = state
    if is_net and fault != "skip-net":
        return "connectivity"
    if status == 409 and fault != "skip-409":
        return "used"
    if status == 410 and fault != "skip-410":
        return "expired"
    if status == 404 and fault != "skip-404":
        return "not_found"
    return "fallback"


matrix(LOCAL_HELPER, "m149_e2ee_helper_invite_error", (
    "if (isNativeConnectivityError(err)) {",
    'if (status === 409 || lower.includes("already redeemed")) {',
    'if (status === 410 || lower.includes("expired")) {',
    'if (status === 404 || lower.includes("not found")) {',
    "return plainChineseFallback(rawMessage,",
), observable_rows(
    computed_rows(
        (
            (f"n{int(n)}-s{st}", (n, st))
            for n in (False, True)
            for st in (0, 404, 409, 410, 500)
        ),
        _e2ee_helper_invite_error,
    ),
    _e2ee_helper_invite_error,
    ("skip-net", "skip-409", "skip-410", "skip-404"),
), _e2ee_helper_invite_error, ("skip-net", "skip-409", "skip-410", "skip-404"))


# ==============================================================================
# 11. frontend/src/lib/localPrefs.ts
# ==============================================================================

def _e2ee_prefs_clean_record(state, fault):
    is_obj, has_forbidden, ver_1, kind_ok, room_ok, at_ok = state
    if not is_obj and fault != "skip-obj":
        return False
    if has_forbidden and fault != "allow-forbidden":
        return False
    if not ver_1 and fault != "allow-v2":
        return False
    if not kind_ok and fault != "allow-bad-kind":
        return False
    if not room_ok and fault != "allow-bad-room":
        return False
    if not at_ok and fault != "allow-bad-at":
        return False
    return True


matrix(LOCAL_PREFS, "m149_e2ee_prefs_clean_record", (
    "if (!isRecord(value)) return null;",
    "if (FORBIDDEN_KEYS.has(key)) return null;",
    "if (value.v !== 1 || !isKind(value.kind)) return null;",
    "if (!roomId) return null;",
    'if (typeof value.at !== "number" || !Number.isSafeInteger(value.at) || value.at < 0) return null;',
), observable_rows(
    computed_rows(bool_items(6), _e2ee_prefs_clean_record),
    _e2ee_prefs_clean_record,
    ("skip-obj", "allow-forbidden", "allow-v2", "allow-bad-kind", "allow-bad-room", "allow-bad-at"),
), _e2ee_prefs_clean_record, ("skip-obj", "allow-forbidden", "allow-v2", "allow-bad-kind", "allow-bad-room", "allow-bad-at"))


def _e2ee_prefs_dedupe_key(state, fault):
    kind = state[0]
    if kind in ("pin", "homePin", "quiet", "recovery"):
        return "room_scoped" if fault != "msg-scoped-all" else "room_msg_scoped"
    return "room_msg_scoped" if fault != "room-scoped-all" else "room_scoped"


matrix(LOCAL_PREFS, "m149_e2ee_prefs_dedupe_key", (
    'const key = record.kind === "pin" || record.kind === "homePin" || record.kind === "quiet" || record.kind === "recovery"',
    "? `${record.kind}:${record.roomId}`",
    ': `${record.kind}:${record.roomId}:${record.messageId ?? ""}`;',
), observable_rows(
    computed_rows(
        ((k, (k,)) for k in ("pin", "homePin", "quiet", "recovery", "later", "unread", "checked", "done")),
        _e2ee_prefs_dedupe_key,
    ),
    _e2ee_prefs_dedupe_key,
    ("msg-scoped-all", "room-scoped-all"),
), _e2ee_prefs_dedupe_key, ("msg-scoped-all", "room-scoped-all"))


def _e2ee_prefs_io_guard(state, fault):
    has_material, has_target, has_text = state
    if (not has_material or not has_target) and fault != "io-locked":
        return "empty"
    return "parse" if has_text else "empty_list"


matrix(LOCAL_PREFS, "m149_e2ee_prefs_io_guard", (
    "if (!material || !target) return [];",
    "const text = draft.text;",
    "return text ? parseLocalPrefs(text) : [];",
), observable_rows(
    computed_rows(bool_items(3), _e2ee_prefs_io_guard),
    _e2ee_prefs_io_guard,
    ("io-locked",),
), _e2ee_prefs_io_guard, ("io-locked",))


# ==============================================================================
# 12. frontend/src/lib/ownerConsole.ts
# ==============================================================================

def _e2ee_owner_console_fetch(state, fault):
    threw, is_timeout, res_ok, has_consent = state
    if threw:
        return "timeout_err" if (is_timeout and fault != "lose-timeout") else "unreachable_err"
    if not res_ok and fault != "accept-err":
        return "http_err"
    if not has_consent and fault != "return-undef":
        return "missing_consent"
    return "ok_with_header"


matrix(OWNER_CONSOLE, "m149_e2ee_owner_console_fetch", (
    'headers.set(OWNER_HEADER, "1");',
    'if (err instanceof Error && err.name === "TimeoutError") {',
    "if (!res.ok) throw new OwnerConsoleError(",
    "if (!body.consent) throw new OwnerConsoleError(",
), observable_rows(
    computed_rows(bool_items(4), _e2ee_owner_console_fetch),
    _e2ee_owner_console_fetch,
    ("lose-timeout", "accept-err", "return-undef"),
), _e2ee_owner_console_fetch, ("lose-timeout", "accept-err", "return-undef"), gap=3500)


# ==============================================================================
# 13. frontend/src/lib/personalAgentCatalog.ts
# ==============================================================================

def _e2ee_catalog_support(state, fault):
    int_state, has_install_mcp, has_copy_cfg, entry_support = state
    if int_state == "configured" and fault != "skip-cfg":
        return "configured"
    if int_state == "configured-but-probe-failed" and fault != "skip-probe":
        return "needs-check"
    if int_state == "unsupported" and fault != "skip-unsup":
        return "unsupported"
    if has_install_mcp and fault != "skip-install":
        return "auto-configure"
    if has_copy_cfg and fault != "skip-copy":
        return "copy-config"
    return entry_support


matrix(PERSONAL_AGENT_CATALOG, "m149_e2ee_catalog_support", (
    'if (integration?.integrationState === "configured") return { kind: "configured", label: "已配置" };',
    'if (integration?.integrationState === "configured-but-probe-failed") return { kind: "needs-check", label: "需检查" };',
    'if (integration?.integrationState === "unsupported") return { kind: "unsupported", label: "不支持" };',
    'if (integration?.supportedActions?.includes("install-mcp")) return { kind: "auto-configure", label: "可自动配置" };',
    'if (integration?.supportedActions?.includes("copy-config")) return { kind: "copy-config", label: "复制配置说明" };',
), observable_rows(
    computed_rows(
        (
            (f"{st}-i{int(i)}-c{int(c)}-{es}", (st, i, c, es))
            for st in ("none", "configured", "configured-but-probe-failed", "unsupported")
            for i, c in product((False, True), repeat=2)
            for es in ("auto-configure", "copy-config", "unsupported")
        ),
        _e2ee_catalog_support,
    ),
    _e2ee_catalog_support,
    ("skip-cfg", "skip-probe", "skip-unsup", "skip-install", "skip-copy"),
), _e2ee_catalog_support, ("skip-cfg", "skip-probe", "skip-unsup", "skip-install", "skip-copy"))


# ==============================================================================
# 14. frontend/src/lib/remoteMcp.ts
# ==============================================================================

def _e2ee_rmcp_url_safe(state, fault):
    valid_url, http_or_https, has_mcp_path, has_token_param, has_hash = state
    if not valid_url and fault != "allow-invalid":
        return False
    if not http_or_https and fault != "allow-scheme":
        return False
    if not has_mcp_path and fault != "allow-any-path":
        return False
    if has_token_param and fault != "allow-token-query":
        return False
    if has_hash and fault != "allow-hash":
        return False
    return True


matrix(REMOTE_MCP, "m149_e2ee_rmcp_url_safe", (
    'return (url.protocol === "https:" || url.protocol === "http:")',
    '&& url.pathname.includes("/api/v1/mcp/")',
    '&& !url.searchParams.has("token")',
    "&& !url.hash;",
), observable_rows(
    computed_rows(bool_items(5), _e2ee_rmcp_url_safe),
    _e2ee_rmcp_url_safe,
    ("allow-invalid", "allow-scheme", "allow-any-path", "allow-token-query", "allow-hash"),
), _e2ee_rmcp_url_safe, ("allow-invalid", "allow-scheme", "allow-any-path", "allow-token-query", "allow-hash"))


def _e2ee_rmcp_validate_create(state, fault):
    has_room, name_ok, has_scopes, days_ok = state
    if not has_room and fault != "skip-room":
        return "err_room"
    if not name_ok and fault != "skip-name":
        return "err_name"
    if not has_scopes and fault != "skip-scopes":
        return "err_scopes"
    if not days_ok and fault != "skip-days":
        return "err_days"
    return "valid"


matrix(REMOTE_MCP, "m149_e2ee_rmcp_validate_create", (
    'if (!input.room_id.trim()) throw new RemoteMcpError("请先选择房间", 0);',
    'if (!name || name.length > 80) throw new RemoteMcpError("连接名称需要是 1 到 80 个字符", 0);',
    'if (!input.scopes.length) throw new RemoteMcpError("请至少选择一项权限", 0);',
    "if (!Number.isInteger(input.expires_in_days) || input.expires_in_days < 1 || input.expires_in_days > 30) {",
), observable_rows(
    computed_rows(bool_items(4), _e2ee_rmcp_validate_create),
    _e2ee_rmcp_validate_create,
    ("skip-room", "skip-name", "skip-scopes", "skip-days"),
), _e2ee_rmcp_validate_create, ("skip-room", "skip-name", "skip-scopes", "skip-days"))


def _e2ee_rmcp_created_token(state, fault):
    meta_ok, has_prefix, url_safe = state
    if not meta_ok and fault != "skip-meta":
        return False
    if not has_prefix and fault != "skip-prefix":
        return False
    if not url_safe and fault != "skip-url":
        return False
    return True


matrix(REMOTE_MCP, "m149_e2ee_rmcp_created_token", (
    "const metadata = parseTokenMetadata(value);",
    'if (!token || !token.startsWith("rmt_") || !mcpUrl || !mcpUrlIsSafe(mcpUrl)) return null;',
    "return { ...metadata, token, mcp_url: mcpUrl };",
), observable_rows(
    computed_rows(bool_items(3), _e2ee_rmcp_created_token),
    _e2ee_rmcp_created_token,
    ("skip-meta", "skip-prefix", "skip-url"),
), _e2ee_rmcp_created_token, ("skip-meta", "skip-prefix", "skip-url"))


def _e2ee_rmcp_unavailable(state, fault):
    is_obj, status = state
    if not is_obj and fault != "allow-non-obj":
        return False
    if fault == "only-404":
        return status == 404
    return status in (404, 501)


matrix(REMOTE_MCP, "m149_e2ee_rmcp_unavailable", (
    'if (!(typeof error === "object" && error !== null) || !("status" in error)) return false;',
    "return status === 404 || status === 501;",
), observable_rows(
    computed_rows(
        (
            (f"o{int(o)}-s{st}", (o, st))
            for o in (False, True)
            for st in (0, 401, 404, 500, 501)
        ),
        _e2ee_rmcp_unavailable,
    ),
    _e2ee_rmcp_unavailable,
    ("allow-non-obj", "only-404"),
), _e2ee_rmcp_unavailable, ("allow-non-obj", "only-404"))


# ==============================================================================
# 15. frontend/src/lib/roomArchivePrefs.ts
# ==============================================================================

def _e2ee_archive_scope(state, fault):
    has_user, is_encrypted, has_identity, has_key, identity_stable, has_addr = state
    if not has_user and fault != "skip-user":
        return "null"
    if not is_encrypted:
        return "plain_scope"
    if (not has_identity or not has_key) and fault != "allow-locked":
        return "null"
    if not identity_stable and fault != "ignore-drift":
        return "null"
    if not has_addr and fault != "skip-addr":
        return "null"
    return "xmtp_scope"


matrix(ROOM_ARCHIVE_PREFS, "m149_e2ee_archive_scope", (
    "if (!userId) return null;",
    'if ((room.transport ?? "xmtp") !== "xmtp") {',
    "if (!identity || !key || identity !== currentUnlockedXmtpIdentity()) return null;",
    "if (!address || identity !== currentUnlockedXmtpIdentity()) return null;",
), observable_rows(
    computed_rows(bool_items(6), _e2ee_archive_scope),
    _e2ee_archive_scope,
    ("skip-user", "allow-locked", "ignore-drift", "skip-addr"),
), _e2ee_archive_scope, ("skip-user", "allow-locked", "ignore-drift", "skip-addr"))


def _e2ee_archive_write_done(state, fault):
    has_user, has_scope, write_ok, done_flag = state
    if (not has_user or not has_scope) and fault != "skip-guard":
        return "false"
    if not write_ok and fault != "swallow-fail":
        return "false"
    return "append_done" if done_flag else "strip_done"


matrix(ROOM_ARCHIVE_PREFS, "m149_e2ee_archive_write_done", (
    "if (!userId) return false;",
    "if (!resolved) return false;",
    'const rest = current.filter((record) => !(record.kind === "done" && record.roomId === room.id));',
    "const next: LocalPrefRecord[] = done ? [...rest, doneRecord] : rest;",
    "return true;",
    "return false;",
), observable_rows(
    computed_rows(bool_items(4), _e2ee_archive_write_done),
    _e2ee_archive_write_done,
    ("skip-guard", "swallow-fail"),
), _e2ee_archive_write_done, ("skip-guard", "swallow-fail"))


# ==============================================================================
# 16. frontend/src/lib/roomIdentity.ts
# ==============================================================================

def _e2ee_identity_resolve_sender(state, fault):
    is_self, has_addr, live_seat, removed_seat = state
    if is_self and fault != "skip-self":
        return ("human", "self")
    if not has_addr:
        return ("human", "inbox_fallback")
    if live_seat and fault != "skip-live-seat":
        return ("agent", "live_seat")
    if removed_seat and fault != "skip-removed-seat":
        return ("agent", "removed_seat")
    return ("human", "addr_fallback")


matrix(ROOM_IDENTITY, "m149_e2ee_identity_resolve_sender", (
    "if (myInboxId && senderInboxId === myInboxId) {",
    'seats.find((s) => s.group_status !== "removed" && s.xmtp_address.toLowerCase() === address) ??',
    "seats.find((s) => s.xmtp_address.toLowerCase() === address);",
    'senderType: "agent",',
    "senderName: `协作者 (${address.slice(0, 6)}…${address.slice(-4)})`,",
    "senderName: `协作者 (${senderInboxId.slice(0, 6)})`,",
), observable_rows(
    computed_rows(bool_items(4), _e2ee_identity_resolve_sender),
    _e2ee_identity_resolve_sender,
    ("skip-self", "skip-live-seat", "skip-removed-seat"),
), _e2ee_identity_resolve_sender, ("skip-self", "skip-live-seat", "skip-removed-seat"))


def _e2ee_identity_inbox_map(state, fault):
    has_inbox, has_eth_addr = state
    if not has_inbox and fault != "accept-empty-inbox":
        return "skip"
    if not has_eth_addr and fault != "accept-non-eth":
        return "skip"
    return "mapped_lower"


matrix(ROOM_IDENTITY, "m149_e2ee_identity_inbox_map", (
    "if (!inboxId) continue;",
    "if (candidate && isEthAddress(candidate)) {",
    "map[inboxId] = candidate.toLowerCase();",
), observable_rows(
    computed_rows(bool_items(2), _e2ee_identity_inbox_map),
    _e2ee_identity_inbox_map,
    ("accept-empty-inbox", "accept-non-eth"),
), _e2ee_identity_inbox_map, ("accept-empty-inbox", "accept-non-eth"))


# ==============================================================================
# 17. frontend/src/lib/roomTabs.ts
# ==============================================================================

def _e2ee_room_tabs_visible(state, fault):
    tab, is_encrypted = state
    if tab == "all":
        return True if fault != "hide-all" else False
    if is_encrypted and tab == "files":
        return False if fault != "leak-files" else True
    return True


matrix(ROOM_TABS, "m149_e2ee_room_tabs_visible", (
    'export function filterVisibleInRoom(filter: RoomTabId | "all", isEncrypted: boolean): boolean {',
    'return filter === "all" || !(isEncrypted && filter === "files");',
), observable_rows(
    computed_rows(
        (
            (f"{t}-e{int(e)}", (t, e))
            for t in ("all", "members", "tasks", "dialogue", "files", "permissions", "approvals", "activity")
            for e in (False, True)
        ),
        _e2ee_room_tabs_visible,
    ),
    _e2ee_room_tabs_visible,
    ("hide-all", "leak-files"),
), _e2ee_room_tabs_visible, ("hide-all", "leak-files"))


# ==============================================================================
# 18. frontend/src/lib/roomTemplate.ts
# ==============================================================================

def _e2ee_room_template_key(state, fault):
    has_room, has_server_key, has_stored, storage_err = state
    if not has_room and fault != "skip-room":
        return "undefined"
    if has_server_key and fault != "prefer-session":
        return "server_key"
    if storage_err:
        return "undefined" if fault != "throw-err" else "crash"
    return "session_key" if has_stored else "undefined"


matrix(ROOM_TEMPLATE, "m149_e2ee_room_template_key", (
    "if (!room) return undefined;",
    "const serverKey = room.settings_json?.template_key;",
    'if (typeof serverKey === "string" && serverKey.length) return serverKey;',
    "return sessionStorage.getItem(storageKey(room.id)) ?? undefined;",
    "return undefined;",
), observable_rows(
    computed_rows(bool_items(4), _e2ee_room_template_key),
    _e2ee_room_template_key,
    ("skip-room", "prefer-session", "throw-err"),
), _e2ee_room_template_key, ("skip-room", "prefer-session", "throw-err"))


# ==============================================================================
# 19. frontend/src/lib/routeLoaders.ts
# ==============================================================================

def _e2ee_route_loaders(state, fault):
    route = state[0]
    if route == "approvals":
        return "ApprovalsPage" if fault != "swap-approvals" else "RoomPage"
    if route == "agents":
        return "AgentsPage" if fault != "swap-agents" else "ApprovalsPage"
    return "RoomPage" if fault != "swap-room" else "AgentsPage"


matrix(ROUTE_LOADERS, "m149_e2ee_route_loaders", (
    'return import("../pages/ApprovalsPage");',
    'return import("../pages/AgentsPage");',
    'return import("../pages/RoomPage");',
), observable_rows(
    computed_rows(
        ((r, (r,)) for r in ("approvals", "agents", "room")),
        _e2ee_route_loaders,
    ),
    _e2ee_route_loaders,
    ("swap-approvals", "swap-agents", "swap-room"),
), _e2ee_route_loaders, ("swap-approvals", "swap-agents", "swap-room"))


# ==============================================================================
# 20. frontend/src/lib/routePrefetch.ts
# ==============================================================================

def _e2ee_route_prefetch(state, fault):
    authed, cached, rejected = state
    if not authed and fault != "prefetch-unauth":
        return "null"
    if cached and fault != "refetch-cached":
        return "return_cached"
    if rejected and fault != "propagate-reject":
        return "cached_undefined"
    return "cached_pending"


matrix(ROUTE_PREFETCH, "m149_e2ee_route_prefetch", (
    "if (!useAuthStore.getState().isAuthenticated) return null;",
    "const existing = prefetches.get(route);",
    "if (existing) return existing;",
    "const pending = loaders[route]().catch(() => undefined);",
    "prefetches.set(route, pending);",
), observable_rows(
    computed_rows(bool_items(3), _e2ee_route_prefetch),
    _e2ee_route_prefetch,
    ("prefetch-unauth", "refetch-cached", "propagate-reject"),
), _e2ee_route_prefetch, ("prefetch-unauth", "refetch-cached", "propagate-reject"))


# ==============================================================================
# Additional deep Group 2 E2EE/crypto/storage matrices (>= 1,000 m149_e2ee_*)
# ==============================================================================

def _e2ee_detected_container(state, fault):
    is_array, is_obj, has_snake, has_camel, has_assistants = state
    if is_array and fault != "skip-array":
        return "array"
    if not is_obj and fault != "accept-prim":
        return "null"
    if has_snake and fault != "skip-snake":
        return "detected_assistants"
    if has_camel and fault != "skip-camel":
        return "detectedAssistants"
    if has_assistants and fault != "skip-assistants":
        return "assistants"
    return "null"


matrix(DETECTED_ASSISTANTS, "m149_e2ee_detected_container", (
    "if (Array.isArray(value)) return value;",
    'if (typeof value !== "object" || value === null) return null;',
    'for (const key of ["detected_assistants", "detectedAssistants", "assistants"]) {',
    'if (Array.isArray(nested) || (typeof nested === "object" && nested !== null)) return nested;',
    "return null;",
), observable_rows(
    computed_rows(bool_items(5), _e2ee_detected_container),
    _e2ee_detected_container,
    ("skip-array", "accept-prim", "skip-snake", "skip-camel", "skip-assistants"),
), _e2ee_detected_container, ("skip-array", "accept-prim", "skip-snake", "skip-camel", "skip-assistants"))


def _e2ee_fmt_b64_and_frame_ser(state, fault):
    b64_regex_ok, mod4_eq_1, id_ok, idx_ok, wire_ok = state
    b64_len = "valid" if (b64_regex_ok and not mod4_eq_1) else "null"
    if fault == "allow-mod4-1" and b64_regex_ok and mod4_eq_1:
        b64_len = "valid"
    if not id_ok and fault != "skip-id":
        ser = "err_id"
    elif not idx_ok and fault != "skip-idx":
        ser = "err_idx"
    elif not wire_ok and fault != "skip-wire":
        ser = "err_wire"
    else:
        ser = "encoded"
    return (b64_len, ser)


matrix(CHUNK_FORMAT, "m149_e2ee_fmt_b64_and_frame_ser", (
    "if (!BASE64URL_PATTERN.test(value) || value.length % 4 === 1) return null;",
    "if (!input.attachmentId.trim() || input.attachmentId.length > 96) throw invalidInput(",
    "if (!Number.isSafeInteger(input.index) || input.index < 0 || input.index >= MAX_CHUNKED_ATTACHMENT_CHUNKS) throw invalidInput(",
    "if (new TextEncoder().encode(encoded).byteLength > CHUNKED_ATTACHMENT_MAX_FRAME_WIRE_BYTES) {",
), observable_rows(
    computed_rows(bool_items(5), _e2ee_fmt_b64_and_frame_ser),
    _e2ee_fmt_b64_and_frame_ser,
    ("allow-mod4-1", "skip-id", "skip-idx", "skip-wire"),
), _e2ee_fmt_b64_and_frame_ser, ("allow-mod4-1", "skip-id", "skip-idx", "skip-wire"), gap=9000)


def _e2ee_fmt_chunk_math(state, fault):
    byte_zero, single_chunk, last_partial = state
    if byte_zero:
        return (0 if fault != "zero-is-one" else 1, 0)
    if single_chunk:
        return (1, 1 if (not last_partial or fault == "always-full") else 2)
    return (2, 1 if (not last_partial or fault == "always-full") else 2)


matrix(CHUNK_FORMAT, "m149_e2ee_fmt_chunk_math", (
    "return byteSize === 0 ? 0 : Math.ceil(byteSize / CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES);",
    "const start = chunkIndex * CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES;",
    "return Math.min(CHUNKED_ATTACHMENT_CHUNK_PLAINTEXT_BYTES, Math.max(0, byteSize - start));",
), observable_rows(
    computed_rows(bool_items(3), _e2ee_fmt_chunk_math),
    _e2ee_fmt_chunk_math,
    ("zero-is-one", "always-full"),
), _e2ee_fmt_chunk_math, ("zero-is-one", "always-full"))


def _e2ee_xfer_frames_and_evict(state, fault):
    is_frame, parsed_ok, ingested, entry_conflicted, over_count, over_bytes = state
    if not is_frame and fault != "hide-plain":
        vis = "visible"
        emit = False
    elif is_frame and parsed_ok and ingested:
        vis = "hidden"
        emit = True
    elif is_frame and parsed_ok and entry_conflicted:
        vis = "hidden"
        emit = True if fault != "skip-conflict-emit" else False
    else:
        vis = "hidden"
        emit = False
    evict = (over_count or over_bytes) if fault != "skip-evict" else False
    if fault == "skip-bytes-evict" and over_bytes and not over_count:
        evict = False
    return (vis, emit, evict)


matrix(CHUNK_TRANSFERS, "m149_e2ee_xfer_frames_and_evict", (
    "receptionByAttachmentId.size > MAX_INBOUND_ATTACHMENTS",
    "|| totalInboundCiphertextBytes() > MAX_INBOUND_CIPHERTEXT_BYTES",
    "if (!message.content.startsWith(CHUNKED_ATTACHMENT_FRAME_PREFIX)) {",
    "visibleMessages.push(message);",
    "if (frame && ingestChunkCiphertext(frame.attachmentId, frame.index, frame.ciphertext)) {",
    "if (entry?.conflicted) changed = true;",
    "if (changed) emitReception();",
), observable_rows(
    computed_rows(bool_items(6), _e2ee_xfer_frames_and_evict),
    _e2ee_xfer_frames_and_evict,
    ("hide-plain", "skip-conflict-emit", "skip-evict", "skip-bytes-evict"),
), _e2ee_xfer_frames_and_evict, ("hide-plain", "skip-conflict-emit", "skip-evict", "skip-bytes-evict"), gap=3000)


def _e2ee_xfer_register_and_prune(state, fault):
    id_ok, count_ok, over_outbound, prog_status = state
    if not id_ok and fault != "skip-id":
        reg = "err_id"
    elif not count_ok and fault != "skip-count":
        reg = "err_count"
    elif over_outbound and fault != "skip-evict":
        reg = "evict_oldest"
    else:
        reg = "stored"
    prunable = prog_status in ("sent", "failed", "cancelled")
    if fault == "prune-sending" and prog_status == "sending":
        prunable = True
    return (reg, prunable)


matrix(CHUNK_TRANSFERS, "m149_e2ee_xfer_register_and_prune", (
    "if (!input.attachmentId.trim() || input.attachmentId.length > 96) throw invalidInput(",
    "if (input.chunks.length > MAX_CHUNKED_ATTACHMENT_CHUNKS) throw invalidInput(",
    "while (outboundByAttachmentId.size > MAX_OUTBOUND_ATTACHMENTS) {",
    'progress.status === "sent" || progress.status === "failed" || progress.status === "cancelled"',
), observable_rows(
    computed_rows(
        (
            (f"i{int(i)}-c{int(c)}-o{int(o)}-{ps}", (i, c, o, ps))
            for i, c, o in product((False, True), repeat=3)
            for ps in ("sending", "cancelling", "cancelled", "failed", "sent")
        ),
        _e2ee_xfer_register_and_prune,
    ),
    _e2ee_xfer_register_and_prune,
    ("skip-id", "skip-count", "skip-evict", "prune-sending"),
), _e2ee_xfer_register_and_prune, ("skip-id", "skip-count", "skip-evict", "prune-sending"))


def _e2ee_draft_key_and_retire(state, fault):
    has_prefix, has_revision, suffix_matches, gen_state, logout_reason, matches_active = state
    belongs = (has_prefix and suffix_matches) if fault != "skip-prefix" else suffix_matches
    if fault == "ignore-revision" and has_revision:
        belongs = has_prefix and not has_revision and suffix_matches
    purge = belongs and (gen_state in ("null", "older"))
    if fault == "purge-current" and belongs and gen_state == "equal":
        purge = True
    retire = logout_reason and (not matches_active)
    if fault == "retire-on-other" and not matches_active:
        retire = True
    return (belongs, purge, retire)


matrix(ENCRYPTED_DRAFTS, "m149_e2ee_draft_key_and_retire", (
    "if (!key.startsWith(`${DRAFT_KEY_PREFIX}:`)) return false;",
    "const revisionMarker = key.search(/:revision:\\d+-[0-9a-f-]{36}$/i);",
    "return baseKey.endsWith(`:${identityAddress.toLowerCase()}`);",
    "if (recordGeneration === null || recordGeneration < generation) keys.push(key);",
    'if (reason !== "logout") return;',
    "retireInactiveUnencryptedIdentities(null);",
), observable_rows(
    computed_rows(
        (
            (f"p{int(p)}-r{int(r)}-s{int(s)}-{g}-l{int(lo)}-a{int(a)}", (p, r, s, g, lo, a))
            for p, r, s, lo, a in product((False, True), repeat=5)
            for g in ("null", "older", "equal", "newer")
            if (p and s) or (not lo and not a)
        ),
        _e2ee_draft_key_and_retire,
    ),
    _e2ee_draft_key_and_retire,
    ("skip-prefix", "ignore-revision", "purge-current", "retire-on-other"),
), _e2ee_draft_key_and_retire, ("skip-prefix", "ignore-revision", "purge-current", "retire-on-other"), gap=4000)


def _e2ee_chk_parse_item(state, fault):
    is_obj, id_ok, title_ok, status_ok, dates_ok, has_origin = state
    if (not is_obj or not id_ok or not title_ok or not status_ok or not dates_ok) and fault != "accept-bad-item":
        return "null"
    return "explicit_origin" if (has_origin and fault != "ignore-origin") else "fallback_origin"


matrix(ENCRYPTED_CHECKLIST, "m149_e2ee_chk_parse_item", (
    "if (!value || typeof value !== \"object\") return null;",
    "typeof candidate.id !== \"string\" || !candidate.id",
    "|| typeof candidate.title !== \"string\" || !candidate.title",
    "|| !isStatus(candidate.status)",
    'origin: candidate.origin === "shared" || candidate.origin === "local" ? candidate.origin : fallbackOrigin,',
), observable_rows(
    computed_rows(bool_items(6), _e2ee_chk_parse_item),
    _e2ee_chk_parse_item,
    ("accept-bad-item", "ignore-origin"),
), _e2ee_chk_parse_item, ("accept-bad-item", "ignore-origin"))


def _e2ee_chk_load_and_pub(state, fault):
    has_guards, has_raw, rec_ok, decrypt_ok, has_transport = state
    if not has_guards and fault != "skip-load-guard":
        load = "null"
    elif not has_raw:
        load = "null"
    elif (not rec_ok or not decrypt_ok) and fault != "keep-corrupt":
        load = "remove_and_null"
    else:
        load = "snapshot"
    pub = "send" if (has_transport or fault == "send-no-transport") else "throw"
    return (load, pub)


matrix(ENCRYPTED_CHECKLIST, "m149_e2ee_chk_load_and_pub", (
    "if (!storage || !keyMaterial || !subtleCryptoAvailable()) return null;",
    "if (!raw) return null;",
    'if (parsed?.v !== 1 || typeof parsed.iv !== "string" || typeof parsed.ct !== "string") {',
    "storage.removeItem(storageKey);",
    'if (!conversation) throw new Error("加密房间还没有准备好，稍后再试");',
), observable_rows(
    computed_rows(bool_items(5), _e2ee_chk_load_and_pub),
    _e2ee_chk_load_and_pub,
    ("skip-load-guard", "keep-corrupt", "send-no-transport"),
), _e2ee_chk_load_and_pub, ("skip-load-guard", "keep-corrupt", "send-no-transport"), gap=3000)


def _e2ee_env_branches(state, fault):
    addr_long, disclosure_receipt, verdict_accepted, has_summary = state
    addr = "short" if (addr_long and fault != "always-qmark") else "qmark"
    disc = "receipt" if (disclosure_receipt and fault != "skip-receipt") else "busy"
    verd = "accepted" if (verdict_accepted and fault != "skip-accepted") else "challenge"
    act = "with_summary" if (has_summary and fault != "skip-summary") else "bare"
    return (addr, disc, verd, act)


matrix(ENVELOPE_VIEW, "m149_e2ee_env_branches", (
    'return typeof address === "string" && address.length > 10 ? `${address.slice(0, 6)}…${address.slice(-4)}` : "?";',
    'if (payload.scope === "email.receipt") {',
    "const count = Array.isArray(payload.busy) ? payload.busy.length : 0;",
    'raw.accepted === true ? "验收通过" : "质疑 - " + scalar(raw.challenge)',
    'typeof raw.summary === "string" && raw.summary ? "：" + raw.summary : ""',
), observable_rows(
    computed_rows(bool_items(4), _e2ee_env_branches),
    _e2ee_env_branches,
    ("always-qmark", "skip-receipt", "skip-accepted", "skip-summary"),
), _e2ee_env_branches, ("always-qmark", "skip-receipt", "skip-accepted", "skip-summary"), gap=2500)


def _e2ee_helper_parse_integration(state, fault):
    is_plain, has_req_fields, login_ok, state_ok, action_ok = state
    if not is_plain and fault != "skip-plain":
        return "null"
    if not has_req_fields and fault != "skip-fields":
        return "null"
    if not login_ok and fault != "allow-bad-login":
        return "null"
    if not state_ok and fault != "allow-bad-state":
        return "null"
    return "row_with_actions" if (action_ok or fault == "keep-bad-actions") else "row_filtered_actions"


matrix(LOCAL_HELPER, "m149_e2ee_helper_parse_integration", (
    "if (!plainRecord(value)) return null;",
    "if (!key || !displayName || !configFormat) return null;",
    'if (!["likely-ready", "needs-login", "unknown"].includes(loginState)) return null;',
    'if (!["not-configured", "configured", "configured-but-probe-failed", "copy-only", "unsupported"].includes(integrationState)) return null;',
), observable_rows(
    computed_rows(bool_items(5), _e2ee_helper_parse_integration),
    _e2ee_helper_parse_integration,
    ("skip-plain", "skip-fields", "allow-bad-login", "allow-bad-state", "keep-bad-actions"),
), _e2ee_helper_parse_integration, ("skip-plain", "skip-fields", "allow-bad-login", "allow-bad-state", "keep-bad-actions"))


def _e2ee_helper_snippet_parse(state, fault):
    is_plain, key_matches, format_ok, trigger_ok, redacted = state
    if not is_plain and fault != "skip-plain":
        return "null"
    if not key_matches and fault != "allow-key-mismatch":
        return "null"
    if not format_ok and fault != "allow-bad-fmt":
        return "null"
    if not trigger_ok and fault != "allow-bad-trigger":
        return "null"
    if not redacted and fault != "allow-unredacted":
        return "null"
    return "snippet"


matrix(LOCAL_HELPER, "m149_e2ee_helper_snippet_parse", (
    "if (!plainRecord(value)) return null;",
    'const format = stringEnum(integrationString(value.format), ["json", "yaml", "toml", "cli", "copy-only"] as const);',
    "const triggerMode = stringEnum(integrationString(value.triggerMode ?? value.trigger_mode), [",
    "if (key !== expectedKey || !displayName || !format || !configLabel || !snippetText.trim() || !instructions.trim() || !triggerMode) return null;",
    "return snippetLooksRedacted(parsed) ? parsed : null;",
), observable_rows(
    computed_rows(bool_items(5), _e2ee_helper_snippet_parse),
    _e2ee_helper_snippet_parse,
    ("skip-plain", "allow-key-mismatch", "allow-bad-fmt", "allow-bad-trigger", "allow-unredacted"),
), _e2ee_helper_snippet_parse, ("skip-plain", "allow-key-mismatch", "allow-bad-fmt", "allow-bad-trigger", "allow-unredacted"))


def _e2ee_helper_connectivity_and_redeem(state, fault):
    is_type_err, is_error, net_name_or_msg, status = state
    conn = is_type_err or (is_error and net_name_or_msg)
    if fault == "ignore-type-err" and is_type_err:
        conn = is_error and net_name_or_msg
    if conn:
        return "connectivity"
    if status == 409 and fault != "skip-409":
        return "already_processed"
    if status == 410 and fault != "skip-410":
        return "expired"
    if status == 404 and fault != "skip-404":
        return "not_found"
    return "fallback"


matrix(LOCAL_HELPER, "m149_e2ee_helper_connectivity_and_redeem", (
    "if (err instanceof TypeError) return true;",
    "if (!(err instanceof Error)) return false;",
    'return name === "networkerror" || name === "timeouterror"',
    "if (status === 409) return",
    "if (status === 410) return",
    "if (status === 404) return",
), observable_rows(
    computed_rows(
        (
            (f"t{int(t)}-e{int(e)}-m{int(m)}-s{st}", (t, e, m, st))
            for t, e, m in product((False, True), repeat=3)
            for st in (0, 404, 409, 410, 500)
        ),
        _e2ee_helper_connectivity_and_redeem,
    ),
    _e2ee_helper_connectivity_and_redeem,
    ("ignore-type-err", "skip-409", "skip-410", "skip-404"),
), _e2ee_helper_connectivity_and_redeem, ("ignore-type-err", "skip-409", "skip-410", "skip-404"), gap=12000)


def _e2ee_prefs_optional_and_clear(state, fault):
    has_msg, msg_ok, has_due, due_ok, key_kind = state
    if has_msg and not msg_ok and fault != "allow-bad-msg":
        rec = "null"
    elif has_due and not due_ok and fault != "allow-bad-due":
        rec = "null"
    else:
        rec = "valid"
    clear_match = key_kind in ("draftBase", "draftPrefix", "baseKey", "prefix")
    if fault == "skip-draft-prefix" and key_kind == "draftPrefix":
        clear_match = False
    return (rec, clear_match)


matrix(LOCAL_PREFS, "m149_e2ee_prefs_optional_and_clear", (
    "if (value.messageId !== undefined) {",
    "if (!messageId) return null;",
    "if (value.dueAt !== undefined) {",
    'if (typeof value.dueAt !== "number" || !Number.isSafeInteger(value.dueAt) || value.dueAt < 0) return null;',
    "if (key && (key === draftBase || key.startsWith(draftPrefix) || key === baseKey || key.startsWith(prefix))) keys.push(key);",
), observable_rows(
    computed_rows(
        (
            (f"hm{int(hm)}-mo{int(mo)}-hd{int(hd)}-do{int(do)}-{kk}", (hm, mo, hd, do, kk))
            for hm, mo, hd, do in product((False, True), repeat=4)
            for kk in ("draftBase", "draftPrefix", "baseKey", "prefix", "other")
        ),
        _e2ee_prefs_optional_and_clear,
    ),
    _e2ee_prefs_optional_and_clear,
    ("allow-bad-msg", "allow-bad-due", "skip-draft-prefix"),
), _e2ee_prefs_optional_and_clear, ("allow-bad-msg", "allow-bad-due", "skip-draft-prefix"), gap=6000)


def _e2ee_catalog_match_and_copy(state, fault):
    key_match, alias_match, has_gui_note = state
    if key_match and fault != "skip-key":
        matched = True
    elif alias_match and fault != "skip-alias":
        matched = True
    else:
        matched = False
    lines = 5 if (has_gui_note and fault != "drop-gui-line") else 4
    return (matched, lines)


matrix(PERSONAL_AGENT_CATALOG, "m149_e2ee_catalog_match_and_copy", (
    "const normalized = normalizeAgentKey(entryValue.key);",
    "return integrations.find((item) => normalizeAgentKey(item.key) === normalized || entryValue.aliases.some((alias) => normalizeAgentKey(alias) === normalizeAgentKey(item.key)));",
    "const guiLine = entryValue.guiNote ? `\\n5. ${entryValue.guiNote}。` : \"\";",
), observable_rows(
    computed_rows(bool_items(3), _e2ee_catalog_match_and_copy),
    _e2ee_catalog_match_and_copy,
    ("skip-key", "skip-alias", "drop-gui-line"),
), _e2ee_catalog_match_and_copy, ("skip-key", "skip-alias", "drop-gui-line"))


def _e2ee_rmcp_parse_scopes_and_meta(state, fault):
    is_arr, scope_valid, is_dup, non_empty, req_fields_ok = state
    if not is_arr and fault != "skip-arr":
        scopes = "null"
    elif not scope_valid and fault != "allow-bad-scope":
        scopes = "null"
    elif is_dup and fault != "allow-dup-scope":
        scopes = "null"
    elif not non_empty and fault != "allow-empty-scopes":
        scopes = "null"
    else:
        scopes = "ok"
    meta = "ok" if (scopes == "ok" and (req_fields_ok or fault == "skip-req-fields")) else "null"
    return (scopes, meta)


matrix(REMOTE_MCP, "m149_e2ee_rmcp_parse_scopes_and_meta", (
    "if (!Array.isArray(value)) return null;",
    "if (!isRemoteMcpScope(item) || scopes.includes(item)) return null;",
    "return scopes.length ? scopes : null;",
    "if (!id || !roomId || !name || !preview || !expiresAt || !scopes) return null;",
), observable_rows(
    computed_rows(bool_items(5), _e2ee_rmcp_parse_scopes_and_meta),
    _e2ee_rmcp_parse_scopes_and_meta,
    ("skip-arr", "allow-bad-scope", "allow-dup-scope", "allow-empty-scopes", "skip-req-fields"),
), _e2ee_rmcp_parse_scopes_and_meta, ("skip-arr", "allow-bad-scope", "allow-dup-scope", "allow-empty-scopes", "skip-req-fields"))


def _e2ee_rmcp_list_and_error(state, fault):
    has_room, shape, unavail, err_has_msg = state
    if not has_room and fault != "fetch-empty-room":
        lst = "empty"
    elif shape == "invalid" and fault != "accept-invalid-shape":
        lst = "throw_invalid"
    else:
        lst = "parse_rows"
    if unavail and fault != "skip-unavail":
        err = "preparing"
    elif err_has_msg and fault != "skip-err-msg":
        err = "redacted_msg"
    else:
        err = "fallback"
    return (lst, err)


matrix(REMOTE_MCP, "m149_e2ee_rmcp_list_and_error", (
    "if (!roomId.trim()) return [];",
    "const rows = Array.isArray(body) ? body",
    ": isRecord(body) && Array.isArray(body.tokens) ? body.tokens",
    ": isRecord(body) && Array.isArray(body.data) ? body.data",
    "if (!rows) throw invalidResponse();",
    "if (isRemoteMcpUnavailable(error)) return",
    "if (error instanceof Error && error.message.trim()) return redactSecrets(error.message);",
), observable_rows(
    computed_rows(
        (
            (f"r{int(r)}-{sh}-u{int(u)}-m{int(m)}", (r, sh, u, m))
            for r, u, m in product((False, True), repeat=3)
            for sh in ("array", "tokens", "data", "invalid")
        ),
        _e2ee_rmcp_list_and_error,
    ),
    _e2ee_rmcp_list_and_error,
    ("fetch-empty-room", "accept-invalid-shape", "skip-unavail", "skip-err-msg"),
), _e2ee_rmcp_list_and_error, ("fetch-empty-room", "accept-invalid-shape", "skip-unavail", "skip-err-msg"), gap=3000)


def _e2ee_archive_read_done(state, fault):
    has_user, has_rooms, has_stored, is_enc, has_key_addr, identity_stable, is_done_rec = state
    if (not has_user or not has_rooms or not has_stored) and fault != "skip-early":
        return "empty"
    if is_enc and (not has_key_addr or not identity_stable) and fault != "read-locked":
        return "skip_room"
    if (not is_enc) and (not has_key_addr):
        return "skip_room"
    return "add_done" if (is_done_rec and fault != "drop-done") else "not_done"


matrix(ROOM_ARCHIVE_PREFS, "m149_e2ee_archive_read_done", (
    "if (!userId || rooms.length === 0) return done;",
    "if (relevant.length === 0) return done;",
    "if (!xmtpKey || !identityAtStart) return;",
    "if (!xmtpAddress || identityAtStart !== currentUnlockedXmtpIdentity()) return;",
    'if (records.some((record) => record.roomId === room.id && record.kind === "done")) done.add(room.id);',
), observable_rows(
    computed_rows(bool_items(7), _e2ee_archive_read_done),
    _e2ee_archive_read_done,
    ("skip-early", "read-locked", "drop-done"),
), _e2ee_archive_read_done, ("skip-early", "read-locked", "drop-done"))


def _e2ee_identity_trust_tier(state, fault):
    explicit_tier, seat_kind = state
    if explicit_tier and fault != "override-explicit":
        return "explicit"
    if seat_kind in ("claude-code", "codex", "gemini-cli", "cli-agent"):
        return "local-cli" if fault != "bad-cli" else "cloud-api"
    if seat_kind == "webhook":
        return "custom-webhook" if fault != "bad-webhook" else "cloud-api"
    return "cloud-api"


matrix(ROOM_IDENTITY, "m149_e2ee_identity_trust_tier", (
    "trustTier: matchedSeat.trust_tier ?? (matchedSeat.kind === \"claude-code\" || matchedSeat.kind === \"codex\" || matchedSeat.kind === \"gemini-cli\" || matchedSeat.kind === \"cli-agent\" ? \"local-cli\" : matchedSeat.kind === \"webhook\" ? \"custom-webhook\" : \"cloud-api\"),",
), observable_rows(
    computed_rows(
        (
            (f"e{int(e)}-{sk}", (e, sk))
            for e in (False, True)
            for sk in ("claude-code", "codex", "gemini-cli", "cli-agent", "webhook", "cloud-agent")
        ),
        _e2ee_identity_trust_tier,
    ),
    _e2ee_identity_trust_tier,
    ("override-explicit", "bad-cli", "bad-webhook"),
), _e2ee_identity_trust_tier, ("override-explicit", "bad-cli", "bad-webhook"))


def _e2ee_owner_decide_action(state, fault):
    action, res_ok, is_timeout = state
    if is_timeout and fault != "lose-timeout":
        return "timeout_err"
    if not res_ok and fault != "accept-err":
        return "http_err"
    return f"post_{action}"


matrix(OWNER_CONSOLE, "m149_e2ee_owner_decide_action", (
    'export type OwnerDecisionAction = "approve" | "deny" | "resend";',
    "`/api/consents/${encodeURIComponent(requestId)}/${action}`,",
    '{ method: "POST" },',
), observable_rows(
    computed_rows(
        (
            (f"{a}-ok{int(ok)}-to{int(to)}", (a, ok, to))
            for a in ("approve", "deny", "resend")
            for ok, to in product((False, True), repeat=2)
        ),
        _e2ee_owner_decide_action,
    ),
    _e2ee_owner_decide_action,
    ("lose-timeout", "accept-err"),
), _e2ee_owner_decide_action, ("lose-timeout", "accept-err"))


def _e2ee_route_prefetch_routes(state, fault):
    route, authed, cached, rejected = state
    if not authed and fault != "prefetch-unauth":
        return "null"
    if cached and fault != "refetch-cached":
        return f"cached:{route}"
    if rejected and fault != "propagate-reject":
        return f"swallowed:{route}"
    return f"load:{route}"


matrix(ROUTE_PREFETCH, "m149_e2ee_route_prefetch_routes", (
    'export type PrefetchableRoute = "approvals" | "agents" | "room";',
    "approvals: loadApprovalsPage,",
    "agents: loadAgentsPage,",
    "room: loadRoomPage,",
    "if (!useAuthStore.getState().isAuthenticated) return null;",
    "const existing = prefetches.get(route);",
    "const pending = loaders[route]().catch(() => undefined);",
), observable_rows(
    computed_rows(
        (
            (f"{r}-a{int(a)}-c{int(c)}-x{int(x)}", (r, a, c, x))
            for r in ("approvals", "agents", "room")
            for a, c, x in product((False, True), repeat=3)
        ),
        _e2ee_route_prefetch_routes,
    ),
    _e2ee_route_prefetch_routes,
    ("prefetch-unauth", "refetch-cached", "propagate-reject"),
), _e2ee_route_prefetch_routes, ("prefetch-unauth", "refetch-cached", "propagate-reject"))


def run_checks(*, mutate: bool = False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
