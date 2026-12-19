"""Bounded Wave 186D xmtp-member configWrite, connectors, redact, and personalAgents contracts (model136).

Anchors only already-merged production files on main (ae1dfd5), Wave 186D (a4d21d1),
zero overlap with open PRs (#578-#583):
- workers/xmtp-member/src/configWrite/atomic.ts
- workers/xmtp-member/src/configWrite/jsonConfig.ts
- workers/xmtp-member/src/configWrite/tomlConfig.ts
- workers/xmtp-member/src/configWrite/yamlConfig.ts
- workers/xmtp-member/src/connectors/actionSchemas.ts
- workers/xmtp-member/src/connectors/gmailSend.ts
- workers/xmtp-member/src/connectors/redact.ts
- workers/xmtp-member/src/personalAgents/detect.ts

All family IDs use the unique prefix ``m136_`` to avoid collisions.
"""

from collections import defaultdict
from itertools import product
import math
import posixpath
import re
import unicodedata

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave199a-member186d-config-connectors-redact-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

ATOMIC_TS = "workers/xmtp-member/src/configWrite/atomic.ts"
JSON_CONFIG_TS = "workers/xmtp-member/src/configWrite/jsonConfig.ts"
TOML_CONFIG_TS = "workers/xmtp-member/src/configWrite/tomlConfig.ts"
YAML_CONFIG_TS = "workers/xmtp-member/src/configWrite/yamlConfig.ts"
ACTION_SCHEMAS_TS = "workers/xmtp-member/src/connectors/actionSchemas.ts"
GMAIL_SEND_TS = "workers/xmtp-member/src/connectors/gmailSend.ts"
REDACT_TS = "workers/xmtp-member/src/connectors/redact.ts"
DETECT_TS = "workers/xmtp-member/src/personalAgents/detect.ts"

MAX_CONFIG_BYTES = 1024 * 1024


def matrix(path, family, fragments, rows, evaluate, faults, *, gap=1500):
    register_matrix(CHECKS, SOURCE_ANCHORS, path, family, fragments, rows, evaluate, faults, gap=gap)


def observable_rows(rows, evaluate, faults):
    for name, state, expected in rows:
        if any(evaluate(state, fault) != expected for fault in faults):
            yield name, state, expected


def computed_rows(items, evaluate):
    for name, state in items:
        yield name, state, evaluate(state, None)


# ==============================================================================
# 1. workers/xmtp-member/src/configWrite/atomic.ts
# ==============================================================================

def _at_validate_regular_model(state, fault):
    kind, exists, is_symlink, is_file, is_dir, nlink, size = state
    if not exists:
        return None
    if is_symlink and fault != "allow-symlink":
        return "config_symlink_rejected"
    if kind == "parent":
        if not is_dir:
            return "config_parent_invalid"
        return "ok"
    if not is_file:
        return "config_not_regular_file"
    if nlink != 1 and fault != "allow-hardlink":
        return "config_hardlink_rejected"
    if (size >= MAX_CONFIG_BYTES if fault == "strict-lt-max" else size > MAX_CONFIG_BYTES):
        return "config_too_large"
    return "ok"


AT_VR_FAULTS = ("allow-symlink", "allow-hardlink", "strict-lt-max")
AT_VR_ITEMS = [
    ("file-missing", ("file", False, False, False, False, 0, 0)),
    ("file-symlink", ("file", True, True, True, False, 1, 10)),
    ("file-dir", ("file", True, False, False, True, 2, 0)),
    ("file-fifo", ("file", True, False, False, False, 1, 0)),
    ("file-hardlink-2", ("file", True, False, True, False, 2, 100)),
    ("file-hardlink-0", ("file", True, False, True, False, 0, 100)),
    ("file-exact-max", ("file", True, False, True, False, 1, MAX_CONFIG_BYTES)),
    ("file-over-max", ("file", True, False, True, False, 1, MAX_CONFIG_BYTES + 1)),
    ("file-valid-small", ("file", True, False, True, False, 1, 42)),
    ("parent-missing", ("parent", False, False, False, False, 0, 0)),
    ("parent-symlink", ("parent", True, True, False, True, 2, 0)),
    ("parent-file", ("parent", True, False, True, False, 1, 12)),
    ("parent-dir-ok", ("parent", True, False, False, True, 2, 0)),
]

matrix(ATOMIC_TS, "m136_at_validate_regular_and_parent", (
    "export const MAX_CONFIG_BYTES = 1024 * 1024;",
    "async function validateRegular(",
    'if (st.isSymbolicLink()) throw new ConfigWriteError("config_symlink_rejected");',
    'if (!st.isFile()) throw new ConfigWriteError("config_not_regular_file");',
    'if (st.nlink !== 1) throw new ConfigWriteError("config_hardlink_rejected");',
    'if (st.size > MAX_CONFIG_BYTES) throw new ConfigWriteError("config_too_large");',
    "async function validateParentDirectory(",
    'if (!st.isDirectory()) throw new ConfigWriteError("config_parent_invalid");',
), observable_rows(computed_rows(AT_VR_ITEMS, _at_validate_regular_model), _at_validate_regular_model, AT_VR_FAULTS),
    _at_validate_regular_model, AT_VR_FAULTS, gap=1500)


def _at_read_bounded_model(state, fault):
    chunks, max_bytes = state
    total = 0
    for c in chunks:
        if c == 0:
            break
        total += c
        over = (total >= max_bytes) if fault == "strict-lt-bound" else (total > max_bytes)
        if over:
            return ("config_too_large", None)
    return ("ok", total)


AT_RB_FAULTS = ("strict-lt-bound",)
AT_RB_ITEMS = [
    ("empty", ((), 100)),
    ("exact-one-chunk", ((100,), 100)),
    ("exact-multi-chunk", ((40, 60), 100)),
    ("over-by-one", ((40, 61), 100)),
    ("eof-after-exact", ((50, 50, 0), 100)),
    ("single-byte-exact", ((1,), 1)),
    ("single-byte-over", ((2,), 1)),
    ("max-config-exact", ((MAX_CONFIG_BYTES,), MAX_CONFIG_BYTES)),
    ("max-config-over", ((MAX_CONFIG_BYTES, 1), MAX_CONFIG_BYTES)),
]

matrix(ATOMIC_TS, "m136_at_read_handle_bounded", (
    "export async function readConfigHandleBounded(handle: FileHandle, maxBytes = MAX_CONFIG_BYTES): Promise<Buffer> {",
    "const remaining = maxBytes + 1 - total;",
    "if (bytesRead === 0) break;",
    'if (total > maxBytes) throw new ConfigWriteError("config_too_large");',
), observable_rows(computed_rows(AT_RB_ITEMS, _at_read_bounded_model), _at_read_bounded_model, AT_RB_FAULTS),
    _at_read_bounded_model, AT_RB_FAULTS, gap=800)


def _at_no_symlink_within_model(state, fault):
    root, target, ancestor_states_tuple = state
    ancestor_states = dict(ancestor_states_tuple)
    r = posixpath.normpath(root)
    t = posixpath.normpath(target)
    rel = posixpath.relpath(t, r)
    if (rel == "." or rel.startswith("..") or posixpath.isabs(rel)):
        if fault == "allow-root-equal" and rel == ".":
            return "ok"
        return "unsafe_config_path"
    parts = rel.split("/")[:-1]
    for p in parts:
        st = ancestor_states.get(p, "dir")
        if st == "symlink" and fault != "skip-ancestor-symlink":
            return "config_symlink_rejected"
        if st == "file":
            return "config_parent_invalid"
        if st == "enoent":
            return "ok"
    return "ok"


AT_NS_FAULTS = ("allow-root-equal", "skip-ancestor-symlink")
AT_NS_ITEMS = [
    ("same-as-root", ("/home/u", "/home/u", ())),
    ("escape-parent", ("/home/u", "/etc/passwd", ())),
    ("escape-sibling", ("/home/u", "/home/u2/cfg.json", ())),
    ("direct-child-ok", ("/home/u", "/home/u/cfg.json", ())),
    ("nested-ok", ("/home/u", "/home/u/a/b/cfg.json", (("a", "dir"), ("b", "dir")))),
    ("nested-symlink-a", ("/home/u", "/home/u/a/b/cfg.json", (("a", "symlink"), ("b", "dir")))),
    ("nested-symlink-b", ("/home/u", "/home/u/a/b/cfg.json", (("a", "dir"), ("b", "symlink")))),
    ("nested-enoent-before-sym", ("/home/u", "/home/u/a/b/cfg.json", (("a", "enoent"), ("b", "symlink")))),
    ("nested-file-ancestor", ("/home/u", "/home/u/a/b/cfg.json", (("a", "file"), ("b", "dir")))),
    ("deep-symlink", ("/home/u", "/home/u/x/y/z/cfg.json", (("x", "dir"), ("y", "symlink"), ("z", "dir")))),
]

matrix(ATOMIC_TS, "m136_at_assert_no_symlink_within", (
    "export async function assertNoSymlinkWithin(rootDir: string, file: string): Promise<void> {",
    'if (!rel || rel.startsWith("..") || path.isAbsolute(rel)) throw new ConfigWriteError("unsafe_config_path");',
    'if (st.isSymbolicLink()) throw new ConfigWriteError("config_symlink_rejected");',
    'if (!st.isDirectory()) throw new ConfigWriteError("config_parent_invalid");',
    'if (err?.code === "ENOENT") return;',
), observable_rows(computed_rows(AT_NS_ITEMS, _at_no_symlink_within_model), _at_no_symlink_within_model, AT_NS_FAULTS),
    _at_no_symlink_within_model, AT_NS_FAULTS, gap=1200)


def _at_version_and_edit_model(state, fault):
    existed, parent_after_ok, same_dev, same_ino, same_size, same_mtime, same_ctime, action, byte_len = state
    if existed and not parent_after_ok:
        return "config_parent_invalid"
    if fault == "ignore-ctime":
        same_ver = same_dev and same_ino and same_size and same_mtime
    elif fault == "ignore-ino":
        same_ver = same_dev and same_size and same_mtime and same_ctime
    else:
        same_ver = same_dev and same_ino and same_size and same_mtime and same_ctime
    if not same_ver:
        return "config_changed"
    if action == "noop":
        return "noop"
    if byte_len > MAX_CONFIG_BYTES:
        return "config_too_large"
    return "write_rotated" if existed else "write_new"


AT_VE_FAULTS = ("ignore-ctime", "ignore-ino")
AT_VE_ITEMS = [
    ("diff-ctime", (True, True, True, True, True, True, False, "write", 10)),
    ("diff-ino", (True, True, True, False, True, True, True, "write", 10)),
    ("diff-ctime-noop", (True, True, True, True, True, True, False, "noop", 0)),
    ("diff-ino-noop", (True, True, True, False, True, True, True, "noop", 0)),
    ("same-write", (True, True, True, True, True, True, True, "write", 50)),
    ("same-noop", (True, True, True, True, True, True, True, "noop", 0)),
    ("new-write-ok", (False, True, True, True, True, True, True, "write", 20)),
    ("new-write-over", (False, True, True, True, True, True, True, "write", MAX_CONFIG_BYTES + 1)),
]

matrix(ATOMIC_TS, "m136_at_same_file_version_and_edit", (
    "function sameFileVersion(before: Stats | null, after: Stats | null): boolean {",
    "before.dev === after.dev && before.ino === after.ino && before.size === after.size &&",
    "before.mtimeMs === after.mtimeMs && before.ctimeMs === after.ctimeMs;",
    'if (!sameFileVersion(st, await validateRegular(file))) throw new ConfigWriteError("config_changed");',
    'if (decision.action === "noop") {',
    'if (Buffer.byteLength(decision.text, "utf8") > MAX_CONFIG_BYTES) throw new ConfigWriteError("config_too_large");',
), observable_rows(computed_rows(AT_VE_ITEMS, _at_version_and_edit_model), _at_version_and_edit_model, AT_VE_FAULTS),
    _at_version_and_edit_model, AT_VE_FAULTS, gap=1600)


# ==============================================================================
# 2. workers/xmtp-member/src/configWrite/jsonConfig.ts
# ==============================================================================

_UNSAFE_JSON_KEYS = frozenset({"__proto__", "constructor", "prototype"})


def _jc_parse_jsonc_model(state, fault):
    has_ctrl, root_type, has_dup_key, max_depth, has_unterm_comment, has_trailing_junk = state
    if has_ctrl and fault != "allow-ctrl":
        return "invalid_json"
    if has_unterm_comment:
        return "invalid_json"
    if max_depth > (129 if fault == "depth-129" else 128):
        return "invalid_json"
    if has_dup_key and fault != "allow-dup-key":
        return "invalid_json"
    if root_type != "object":
        return "invalid_json"
    if has_trailing_junk:
        return "invalid_json"
    return "ok"


JC_PJ_FAULTS = ("allow-ctrl", "depth-129", "allow-dup-key")
JC_PJ_ITEMS = [
    ("ctrl-char", (True, "object", False, 1, False, False)),
    ("depth-128-ok", (False, "object", False, 128, False, False)),
    ("depth-129-bad", (False, "object", False, 129, False, False)),
    ("dup-key", (False, "object", True, 2, False, False)),
    ("clean-obj", (False, "object", False, 4, False, False)),
    ("root-array", (False, "array", False, 1, False, False)),
    ("unterm-comment", (False, "object", False, 1, True, False)),
    ("trailing-junk", (False, "object", False, 1, False, True)),
    ("ctrl-and-dup", (True, "object", True, 1, False, False)),
    ("depth-129-array", (False, "array", False, 129, False, False)),
]

matrix(JSON_CONFIG_TS, "m136_jc_parse_jsonc_guards", (
    "if (depth > 128) this.fail();",
    "if (keys.has(key.value)) this.fail();",
    'if (hasConfigControlChars(text)) throw new ConfigWriteError("invalid_json");',
    'if (p.pos !== text.length || node.type !== "object") throw new ConfigWriteError("invalid_json");',
), observable_rows(computed_rows(JC_PJ_ITEMS, _jc_parse_jsonc_model), _jc_parse_jsonc_model, JC_PJ_FAULTS),
    _jc_parse_jsonc_model, JC_PJ_FAULTS, gap=3500)


def _jc_upsert_key_model(state, fault):
    path_keys, server_name, intermediate_type, existing = state
    for k in (*path_keys, server_name):
        if k in _UNSAFE_JSON_KEYS:
            if fault == "skip-proto-check" and k == "__proto__":
                continue
            if fault == "skip-constructor-check" and k == "constructor":
                continue
            return "invalid_json_key"
    if intermediate_type not in (None, "object"):
        return "invalid_json_shape"
    if existing:
        return "replace"
    return "insert"


JC_UK_FAULTS = ("skip-proto-check", "skip-constructor-check")
JC_UK_ITEMS = [
    ("proto-server", (("mcpServers",), "__proto__", "object", False)),
    ("proto-path", (("__proto__",), "parlor-a", None, False)),
    ("constructor-server", (("mcpServers",), "constructor", "object", True)),
    ("constructor-path", (("constructor", "sub"), "parlor-a", None, False)),
    ("prototype-server", ((), "prototype", None, False)),
    ("prototype-path", (("a", "prototype"), "s1", None, False)),
    ("valid-insert", (("mcpServers",), "parlor-a", "object", False)),
    ("valid-replace", (("mcpServers",), "parlor-a", "object", True)),
    ("shape-array", (("mcpServers",), "parlor-a", "array", False)),
    ("shape-string", (("mcpServers",), "parlor-a", "string", False)),
]

matrix(JSON_CONFIG_TS, "m136_jc_unsafe_keys_and_upsert", (
    'const UNSAFE_JSON_KEYS = new Set(["__proto__", "constructor", "prototype"]);',
    "function assertSafeJsonKey(key: string): void {",
    'if (UNSAFE_JSON_KEYS.has(key)) throw new ConfigWriteError("invalid_json_key");',
    'if (child.value.type !== "object") throw new ConfigWriteError("invalid_json_shape");',
    "export function upsertJsonServer(",
), observable_rows(computed_rows(JC_UK_ITEMS, _jc_upsert_key_model), _jc_upsert_key_model, JC_UK_FAULTS),
    _jc_upsert_key_model, JC_UK_FAULTS, gap=1500)


def _jc_remove_and_managed_model(state, fault):
    keys, path_exists, child_type, target = state
    if not path_exists:
        return ("noop", False)
    if child_type != "object":
        return ("invalid_json_shape", False)
    has_managed = any(
        (k.startswith("parlor-") if fault != "managed-contains" else "parlor-" in k)
        for k in keys
    )
    if target not in keys:
        return ("noop", has_managed)
    if len(keys) == 1:
        return ("empty_object", has_managed)
    idx = keys.index(target)
    if idx < len(keys) - 1:
        return ("drop_with_trailing_comma", has_managed)
    return ("drop_with_leading_comma", has_managed)


JC_RM_FAULTS = ("managed-contains",)
JC_RM_ITEMS = [
    ("prefix-parlor", (("parlor-local",), True, "object", "other")),
    ("contains-parlor", (("my-parlor-local",), True, "object", "other")),
    ("both-nonmanaged", (("alpha", "beta"), True, "object", "alpha")),
    ("remove-contains", (("x-parlor-1", "y"), True, "object", "y")),
    ("missing-path-contains", (("my-parlor-1",), False, "object", "y")),
    ("only-contains", (("my-parlor-x",), True, "object", "my-parlor-x")),
    ("managed-last", (("a", "parlor-b"), True, "object", "parlor-b")),
    ("contains-middle", (("a", "foo-parlor-bar", "c"), True, "object", "a")),
]

matrix(JSON_CONFIG_TS, "m136_jc_remove_and_has_managed", (
    "export function removeJsonServer(",
    'if (child.value.type !== "object") throw new ConfigWriteError("invalid_json_shape");',
    "export function jsonHasManagedServer(current: string | null, serverPath: readonly string[]): boolean {",
    'return obj.properties.some((p) => p.key.startsWith("parlor-"));',
), observable_rows(computed_rows(JC_RM_ITEMS, _jc_remove_and_managed_model), _jc_remove_and_managed_model, JC_RM_FAULTS),
    _jc_remove_and_managed_model, JC_RM_FAULTS, gap=1800)


# ==============================================================================
# 3. workers/xmtp-member/src/configWrite/tomlConfig.ts
# ==============================================================================

def _tc_markers_model(state, fault):
    markers, has_final_nl = state
    if fault != "ignore-final-nl" and not has_final_nl:
        return "toml_missing_final_newline"
    stack = []
    for m in markers:
        if m == "malformed":
            return "ambiguous_managed_markers"
        phase, name = m
        if phase == "begin":
            stack.append(name)
        else:
            if not stack:
                return "ambiguous_managed_markers"
            open_name = stack.pop()
            if open_name != name and fault != "ignore-marker-name":
                return "ambiguous_managed_markers"
    if stack:
        return "ambiguous_managed_markers"
    return "ok"


TC_MK_FAULTS = ("ignore-final-nl", "ignore-marker-name")
TC_MK_ITEMS = [
    ("missing-nl", ((("begin", "a"), ("end", "a")), False)),
    ("valid-nl", ((("begin", "a"), ("end", "a")), True)),
    ("mismatch-name", ((("begin", "a"), ("end", "b")), True)),
    ("nested-mismatch", ((("begin", "a"), ("begin", "b"), ("end", "a"), ("end", "b")), True)),
    ("empty-no-nl", ((), False)),
    ("valid-nested", ((("begin", "a"), ("begin", "b"), ("end", "b"), ("end", "a")), True)),
    ("malformed-no-nl", (("malformed",), False)),
    ("unclosed-no-nl", ((("begin", "a"),), False)),
]

matrix(TOML_CONFIG_TS, "m136_tc_markers_and_final_newline", (
    "function markerOf(line: Line): Marker | \"malformed\" | null {",
    "function validateMarkers(lines: readonly Line[]): void {",
    'if (!open || open.name !== marker.name) throw new ConfigWriteError("ambiguous_managed_markers");',
    'if (text.length > 0 && !text.endsWith("\\n") && !text.endsWith("\\r")) throw new ConfigWriteError("toml_missing_final_newline");',
), observable_rows(computed_rows(TC_MK_ITEMS, _tc_markers_model), _tc_markers_model, TC_MK_FAULTS),
    _tc_markers_model, TC_MK_FAULTS, gap=3500)


def _tc_tables_and_keys_model(state, fault):
    events = state
    tables = {}
    keys = set()
    for ev in events:
        kind = ev[0]
        if kind == "table":
            name = ev[1]
            if name in tables:
                return "duplicate_toml_table"
            tables[name] = "table"
            keys = set()
        elif kind == "array":
            name = ev[1]
            if tables.get(name) == "table" and fault != "allow-array-over-table":
                return "duplicate_toml_table"
            tables[name] = "array"
            keys = set()
        elif kind == "key":
            k = ev[1]
            if k in keys and fault != "allow-dup-key":
                return "duplicate_toml_key"
            keys.add(k)
        elif kind == "bad_header":
            return "invalid_toml"
    return "ok"


TC_TK_FAULTS = ("allow-array-over-table", "allow-dup-key")
TC_TK_ITEMS = [
    ("dup-key-same-table", (("table", "mcp"), ("key", "url"), ("key", "url"))),
    ("same-key-diff-tables", (("table", "a"), ("key", "url"), ("table", "b"), ("key", "url"))),
    ("array-after-table", (("table", "mcp.servers"), ("array", "mcp.servers"))),
    ("table-after-array", (("array", "mcp.servers"), ("table", "mcp.servers"))),
    ("two-arrays-ok", (("array", "mcp.servers"), ("key", "name"), ("array", "mcp.servers"), ("key", "name"))),
    ("dup-key-in-array", (("array", "mcp.servers"), ("key", "name"), ("key", "name"))),
    ("dup-root-key", (("key", "enabled"), ("key", "enabled"))),
    ("bad-header", (("bad_header", "x"),)),
    ("array-over-table-keys", (("table", "x"), ("key", "a"), ("array", "x"), ("key", "b"))),
]

matrix(TOML_CONFIG_TS, "m136_tc_tables_arrays_and_dup_keys", (
    'if ((array && m[3] !== "]]") || (!array && m[3] !== "]")) throw new ConfigWriteError("invalid_toml");',
    'if (prior === "table") throw new ConfigWriteError("duplicate_toml_table");',
    'if (prior) throw new ConfigWriteError("duplicate_toml_table");',
    'if (keys.has(key)) throw new ConfigWriteError("duplicate_toml_key");',
), observable_rows(computed_rows(TC_TK_ITEMS, _tc_tables_and_keys_model), _tc_tables_and_keys_model, TC_TK_FAULTS),
    _tc_tables_and_keys_model, TC_TK_FAULTS, gap=3000)


def _tc_value_shape_check(line: str, fault=None) -> str:
    m = re.match(r"^[ \t]*[A-Za-z0-9_-]+\s*=\s*(.*)$", line)
    value = (m.group(1) if m else "").strip()
    if not value:
        return "invalid_toml"
    if not re.match(r"^[0-9+\-[{\"'tfni]", value):
        return "invalid_toml"
    quote = None
    escaped = False
    sq = 0
    cu = 0
    expect_end = False
    for ch in value:
        if quote == '"':
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                quote = None
                if sq == 0 and cu == 0:
                    expect_end = True
            continue
        if quote == "'":
            if ch == "'":
                quote = None
                if sq == 0 and cu == 0:
                    expect_end = True
            continue
        if ch == "#":
            break
        if expect_end and fault != "ignore-trailing":
            if ch in (" ", "\t"):
                continue
            return "invalid_toml"
        if ch in ('"', "'"):
            quote = ch
        elif ch == "[":
            sq += 1
        elif ch == "]":
            sq -= 1
            if sq < 0:
                return "invalid_toml"
            if sq == 0 and cu == 0:
                expect_end = True
        elif ch == "{":
            cu += 1
        elif ch == "}":
            cu -= 1
            if cu < 0:
                return "invalid_toml"
            if sq == 0 and cu == 0:
                expect_end = True
    if (quote and fault != "allow-unclosed-quote") or escaped or sq != 0 or cu != 0:
        return "invalid_toml"
    return "ok"


TC_VS_FAULTS = ("ignore-trailing", "allow-unclosed-quote")
TC_VS_ITEMS = [
    ("valid-str", 'cmd = "node"'),
    ("valid-str-comment", 'cmd = "node" # ok'),
    ("trailing-junk", 'cmd = "node" extra'),
    ("unclosed-double", 'cmd = "node'),
    ("unclosed-single", "cmd = 'node"),
    ("valid-array", 'args = ["a", "b"]'),
    ("array-trailing-junk", 'args = ["a"] junk'),
    ("valid-inline-tbl", 'env = { A = "1" }'),
    ("inline-tbl-trailing", 'env = { A = "1" } bad'),
    ("unclosed-in-array", 'args = ["a]'),
    ("bool-true", "enabled = true"),
    ("empty-val", "cmd = "),
]

matrix(TOML_CONFIG_TS, "m136_tc_validate_value_shape", (
    "function validateValueShape(line: string): void {",
    "if (!/^[0-9+\\-[{\"'tfni]/.test(value)) throw new ConfigWriteError(\"invalid_toml\");",
    "if (expectEnd) {",
    "if (quote || escaped || squareDepth !== 0 || curlyDepth !== 0) throw new ConfigWriteError(\"invalid_toml\");",
), observable_rows(computed_rows(TC_VS_ITEMS, _tc_value_shape_check), _tc_value_shape_check, TC_VS_FAULTS),
    _tc_value_shape_check, TC_VS_FAULTS, gap=1600)


def _tc_server_name_and_style_model(state, fault):
    style, server_name, is_array, has_eol_crlf = state
    if not re.match(r"^[A-Za-z0-9_-]+$", server_name):
        return ("invalid_server_name", None, False)
    if fault == "swap-style-header":
        header = "[[mcp.servers]]" if style == "codex-table" else f"[mcp_servers.{server_name}]"
    else:
        header = f"[mcp_servers.{server_name}]" if style == "codex-table" else "[[mcp.servers]]"
    if style == "codex-table":
        managed = (not is_array) and bool(re.match(r"^parlor-[A-Za-z0-9_-]+$", server_name))
    else:
        managed = bool(re.match(r"^parlor-[A-Za-z0-9_-]+$", server_name))
    if fault == "ignore-array-flag" and style == "codex-table":
        managed = bool(re.match(r"^parlor-[A-Za-z0-9_-]+$", server_name))
    return (header, "\r\n" if has_eol_crlf else "\n", managed)


TC_SS_FAULTS = ("swap-style-header", "ignore-array-flag")
TC_SS_ITEMS = [
    ("codex-parlor-table", ("codex-table", "parlor-a", False, False)),
    ("codex-parlor-array", ("codex-table", "parlor-a", True, False)),
    ("codex-other", ("codex-table", "custom", False, True)),
    ("zero-parlor", ("zeroclaw-array", "parlor-b", True, True)),
    ("zero-other", ("zeroclaw-array", "custom_1", True, False)),
    ("codex-crlf", ("codex-table", "parlor-c", False, True)),
]

matrix(TOML_CONFIG_TS, "m136_tc_server_block_and_managed", (
    'function serverBlock(style: "codex-table" | "zeroclaw-array",',
    'const header = style === "codex-table" ? `[mcp_servers.${serverName}]` : "[[mcp.servers]]";',
    'if (!/^[A-Za-z0-9_-]+$/.test(serverName)) throw new ConfigWriteError("invalid_server_name");',
    "return Boolean(header && !header.array && /^mcp_servers\\.parlor-[A-Za-z0-9_-]+$/.test(header.name));",
), observable_rows(computed_rows(TC_SS_ITEMS, _tc_server_name_and_style_model), _tc_server_name_and_style_model, TC_SS_FAULTS),
    _tc_server_name_and_style_model, TC_SS_FAULTS, gap=2500)


# ==============================================================================
# 4. workers/xmtp-member/src/configWrite/yamlConfig.ts
# ==============================================================================

def _yc_doc_and_markers_model(state, fault):
    text, markers = state
    if text and not text.endswith(("\n", "\r")):
        return "yaml_missing_final_newline"
    if re.search(r"(^|\n)\s*(---|\.\.\.)(?:\s|$)", text):
        if fault != "allow-doc-marker":
            return "ambiguous_yaml_document"
    if re.search(r"\r\s*(---|\.\.\.)(?:\s|$)", text):
        if fault != "allow-doc-marker":
            return "ambiguous_yaml_document"
    stack = []
    for m in markers:
        if m == "malformed":
            return "ambiguous_managed_markers"
        fam, phase, name = m
        if phase == "begin":
            stack.append((fam, name))
        else:
            if not stack:
                return "ambiguous_managed_markers"
            open_fam, open_name = stack.pop()
            if open_name != name or (open_fam != fam and fault != "ignore-marker-family"):
                return "ambiguous_managed_markers"
    if stack:
        return "ambiguous_managed_markers"
    return "ok"


YC_DM_FAULTS = ("allow-doc-marker", "ignore-marker-family")
YC_DM_ITEMS = [
    ("doc-start-lf", ("---\nfoo: bar\n", ())),
    ("doc-end-lf", ("foo: bar\n...\n", ())),
    ("doc-start-cr", ("foo: bar\r---\r", ())),
    ("family-mismatch", ("a: 1\n", (("root", "begin", "x"), ("server", "end", "x")))),
    ("family-match-ok", ("a: 1\n", (("root", "begin", "x"), ("server", "begin", "y"), ("server", "end", "y"), ("root", "end", "x")))),
    ("doc-indented", ("a: 1\n  ---\n", ())),
    ("family-server-root", ("a: 1\n", (("server", "begin", "k"), ("root", "end", "k")))),
    ("doc-end-cr", ("a: 1\r...\n", ())),
]

matrix(YAML_CONFIG_TS, "m136_yc_doc_and_marker_family_guards", (
    'if (!open || open.family !== marker.family || open.name !== marker.name) throw new ConfigWriteError("ambiguous_managed_markers");',
    'if (text.length > 0 && !text.endsWith("\\n") && !text.endsWith("\\r")) throw new ConfigWriteError("yaml_missing_final_newline");',
    'if (/(^|\\n)\\s*(---|\\.\\.\\.)(?:\\s|$)/.test(text)) throw new ConfigWriteError("ambiguous_yaml_document");',
    'if (/\\r\\s*(---|\\.\\.\\.)(?:\\s|$)/.test(text)) throw new ConfigWriteError("ambiguous_yaml_document");',
), observable_rows(computed_rows(YC_DM_ITEMS, _yc_doc_and_markers_model), _yc_doc_and_markers_model, YC_DM_FAULTS),
    _yc_doc_and_markers_model, YC_DM_FAULTS, gap=1000)


def _yc_line_syntax_model(line, fault):
    if line.startswith("\t") and fault != "allow-tab":
        return "invalid_yaml"
    if re.match(r"^[ \t]*<<\s*:", line) and fault != "allow-merge-key":
        return "ambiguous_yaml"
    key = re.match(r"^[ \t]*([A-Za-z0-9_-]+):(?:\s|$)", line)
    seq = line.lstrip(" ").startswith("-")
    if not key and not seq:
        return "invalid_yaml"
    if (re.search(r"[|>][+-]?\s*(#.*)?$", line) or re.search(r"\s[!&*][A-Za-z0-9_-]+", line)) and fault != "allow-anchor":
        return "ambiguous_yaml"
    return "ok"


YC_LS_FAULTS = ("allow-tab", "allow-merge-key", "allow-anchor")
YC_LS_ITEMS = [
    ("tab-indent", "\tfoo: bar"),
    ("merge-key", "  <<: *base"),
    ("merge-key-root", "<<: *defaults"),
    ("block-pipe", "cmd: |"),
    ("block-fold", "cmd: >-"),
    ("anchor-def", "cmd: &myanchor value"),
    ("alias-ref", "cmd: *myanchor"),
    ("tag-ref", "cmd: !custom val"),
    ("plain-kv", "command: node"),
    ("seq-kv", "  - name: parlor-1"),
    ("bare-text", "just text"),
]

matrix(YAML_CONFIG_TS, "m136_yc_line_syntax_and_anchors", (
    'if (line.text.startsWith("\\t")) throw new ConfigWriteError("invalid_yaml");',
    'if (/^[ \\t]*<<\\s*:/.test(line.text)) throw new ConfigWriteError("ambiguous_yaml");',
    'if (!key && !sequence) throw new ConfigWriteError("invalid_yaml");',
    'if (/[|>][+-]?\\s*(#.*)?$/.test(line.text) || /\\s[!&*][A-Za-z0-9_-]+/.test(line.text)) throw new ConfigWriteError("ambiguous_yaml");',
), observable_rows(computed_rows(YC_LS_ITEMS, _yc_line_syntax_model), _yc_line_syntax_model, YC_LS_FAULTS),
    _yc_line_syntax_model, YC_LS_FAULTS, gap=800)


def _yc_cleanup_and_managed_model(state, fault):
    root_key, server_name, has_root_line, other_lines_in_root, line_indent, child_indent = state
    if not re.match(r"^[A-Za-z0-9_-]+$", root_key):
        return ("invalid_root_key", False, False)
    if not re.match(r"^[A-Za-z0-9_-]+$", server_name):
        return ("invalid_server_name", False, False)
    if not has_root_line:
        return ("ambiguous_managed_markers", False, False)
    cleanup_root = (not other_lines_in_root) if fault != "always-cleanup-root" else True
    is_managed = (line_indent == child_indent if fault != "ignore-child-indent" else True) and server_name.startswith("parlor-")
    return ("ok", cleanup_root, is_managed)


YC_CM_FAULTS = ("always-cleanup-root", "ignore-child-indent")
YC_CM_ITEMS = [
    ("other-lines-keep", ("mcp", "parlor-a", True, True, 2, 2)),
    ("empty-root-clean", ("mcp", "parlor-a", True, False, 2, 2)),
    ("wrong-indent-nested", ("mcp", "parlor-a", True, False, 4, 2)),
    ("wrong-indent-keep", ("mcp", "parlor-b", True, True, 4, 2)),
    ("non-parlor-clean", ("mcp", "other", True, False, 2, 2)),
    ("non-parlor-keep", ("mcp", "other", True, True, 2, 2)),
    ("parlor-indent-4", ("mcp", "parlor-x", True, True, 4, 4)),
    ("parlor-wrong-2-4", ("mcp", "parlor-x", True, False, 2, 4)),
]

matrix(YAML_CONFIG_TS, "m136_yc_cleanup_root_and_managed", (
    "function cleanupOwnedRoot(text: string, rootKey: string): string {",
    'if (rootLine < 0) throw new ConfigWriteError("ambiguous_managed_markers");',
    "if (index !== rootLine) return text;",
    'if (!/^[A-Za-z0-9_-]+$/.test(rootKey)) throw new ConfigWriteError("invalid_root_key");',
    'if (!/^[A-Za-z0-9_-]+$/.test(serverName)) throw new ConfigWriteError("invalid_server_name");',
), observable_rows(computed_rows(YC_CM_ITEMS, _yc_cleanup_and_managed_model), _yc_cleanup_and_managed_model, YC_CM_FAULTS),
    _yc_cleanup_and_managed_model, YC_CM_FAULTS, gap=2000)


# ==============================================================================
# 5. workers/xmtp-member/src/connectors/actionSchemas.ts
# ==============================================================================

_AS_EMAIL_RE = re.compile(
    r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?\.)+[A-Za-z]{2,63}$"
)
_AS_ACCOUNT_RE = re.compile(r"^[a-zA-Z0-9._-]{1,64}$")


def _as_has_ctrl(text: str, *, allow_ws: bool) -> bool:
    for ch in text:
        if ch in ("\u200c", "\u200d"):
            continue
        if allow_ws and ch in ("\t", "\r", "\n"):
            continue
        cat = unicodedata.category(ch)
        if cat in ("Cc", "Cf", "Cs", "Zl", "Zp"):
            return True
    return False


def _as_is_email(value, fault=None) -> bool:
    if not isinstance(value, str):
        return False
    max_len = 255 if fault == "len-255" else 254
    if len(value) > max_len:
        return False
    if _as_has_ctrl(value, allow_ws=False):
        return False
    if not _AS_EMAIL_RE.match(value):
        return False
    local = value[:value.index("@")]
    if fault == "allow-double-dot":
        return not local.startswith(".") and not local.endswith(".")
    if fault == "allow-leading-dot":
        return not local.endswith(".") and ".." not in local
    return not local.startswith(".") and not local.endswith(".") and ".." not in local


AS_EM_FAULTS = ("len-255", "allow-double-dot", "allow-leading-dot")
AS_EM_ITEMS = [
    ("valid-simple", "alice@example.com"),
    ("valid-sub", "a.b@sub.example.co"),
    ("lead-dot", ".alice@example.com"),
    ("trail-dot", "alice.@example.com"),
    ("double-dot", "a..b@example.com"),
    ("len-254-ok", ("a" * 64) + "@" + ("b" * 60 + ".") * 3 + "com"[:3]),
    ("len-255-bad", ("a" * 64) + "@" + ("b" * 60 + ".") * 3 + "c.com"),
    ("tld-1", "a@b.c"),
    ("hyphen-domain", "a@-b.com"),
    ("no-dot-domain", "a@localhost"),
    ("ctrl-in-email", "a\nb@example.com"),
    ("bidi-in-email", "a\u202eb@example.com"),
]

# Ensure len-254-ok is exactly 254 and len-255-bad is exactly 255
_em_254 = "a" * 64 + "@" + "b" * 60 + "." + "c" * 60 + "." + "d" * 60 + ".com"  # 64+1+60+1+60+1+60+1+3=251
AS_EM_ITEMS = [
    ("valid-simple", "alice@example.com"),
    ("valid-sub", "a.b@sub.example.co"),
    ("lead-dot", ".alice@example.com"),
    ("trail-dot", "alice.@example.com"),
    ("double-dot", "a..b@example.com"),
    ("len-254-ok", "a" * 64 + "@" + "b" * 60 + "." + "c" * 60 + "." + "d" * 60 + "." + "e" * 2 + ".com"),
    ("len-255-bad", "a" * 64 + "@" + "b" * 60 + "." + "c" * 60 + "." + "d" * 60 + "." + "e" * 3 + ".com"),
]

matrix(ACTION_SCHEMAS_TS, "m136_as_email_boundary_rules", (
    "const MAX_EMAIL_LEN = 254;",
    "function isEmail(value: unknown): value is string {",
    "value.length <= MAX_EMAIL_LEN &&",
    "!CONTROL_CHARS.test(value) &&",
    'return !local.startsWith(".") && !local.endsWith(".") && !local.includes("..");',
), observable_rows(computed_rows(AS_EM_ITEMS, _as_is_email), _as_is_email, AS_EM_FAULTS),
    _as_is_email, AS_EM_FAULTS, gap=1000)


def _as_validate_gmail_model(params_tuple, fault):
    # params_tuple: (is_obj, has_unknown, to_tuple, cc_tuple_or_none, bcc_tuple_or_none, subj, body, acct_or_none)
    is_obj, has_unknown, to_t, cc_t, bcc_t, subj, body, acct = params_tuple
    if not is_obj:
        return (False, "params_not_object")
    if has_unknown and fault != "allow-unknown-key":
        return (False, "unknown_key")
    def chk_list(val, key, min_n):
        if val is None or not isinstance(val, tuple):
            return (False, f"{key}_not_list")
        if len(val) < min_n or len(val) > (21 if fault == "max-to-21" else 20):
            return (False, f"{key}_count")
        for e in val:
            if not _as_is_email(e):
                return (False, f"{key}_invalid_email")
        return (True, None)
    ok, r = chk_list(to_t, "to", 1)
    if not ok:
        return (False, r)
    if cc_t is not None:
        ok, r = chk_list(cc_t, "cc", 0)
        if not ok:
            return (False, r)
    if bcc_t is not None:
        ok, r = chk_list(bcc_t, "bcc", 0)
        if not ok:
            return (False, r)
    if not isinstance(subj, str) or len(subj) < 1 or len(subj) > 200 or len(subj.strip()) < 1:
        return (False, "subject_length")
    if _as_has_ctrl(subj, allow_ws=False) and fault != "allow-subj-ctrl":
        return (False, "subject_control_chars")
    if not isinstance(body, str) or len(body) < 1 or len(body.strip()) < 1:
        return (False, "body_empty")
    if len(body.encode("utf-8")) > 32 * 1024:
        return (False, "body_too_large")
    if _as_has_ctrl(body, allow_ws=True):
        return (False, "body_control_chars")
    if acct is not None:
        if not isinstance(acct, str) or not _AS_ACCOUNT_RE.match(acct):
            return (False, "account_invalid")
        if acct in (".", "..") and fault != "allow-dot-account":
            return (False, "account_invalid")
    return (True, None)


_OK_EMAIL = "a@example.com"
AS_GS_FAULTS = ("allow-unknown-key", "max-to-21", "allow-subj-ctrl", "allow-dot-account")
AS_GS_ITEMS = [
    ("unknown-key", (True, True, (_OK_EMAIL,), None, None, "hi", "ok", None)),
    ("to-21", (True, False, (_OK_EMAIL,) * 21, None, None, "hi", "ok", None)),
    ("cc-21", (True, False, (_OK_EMAIL,), (_OK_EMAIL,) * 21, None, "hi", "ok", None)),
    ("bcc-21", (True, False, (_OK_EMAIL,), None, (_OK_EMAIL,) * 21, "hi", "ok", None)),
    ("subj-newline", (True, False, (_OK_EMAIL,), None, None, "hi\nthere", "ok", None)),
    ("subj-bidi", (True, False, (_OK_EMAIL,), None, None, "hi\u202e", "ok", None)),
    ("account-dot", (True, False, (_OK_EMAIL,), None, None, "hi", "ok", ".")),
    ("account-ddot", (True, False, (_OK_EMAIL,), None, None, "hi", "ok", "..")),
    ("valid-minimal", (True, False, (_OK_EMAIL,), None, None, "hi", "ok", None)),
    ("valid-ws-body", (True, False, (_OK_EMAIL,), None, None, "hi", "line1\r\n\tline2\u200c", None)),
    ("subj-tab", (True, False, (_OK_EMAIL,), None, None, "hi\tthere", "ok", None)),
    ("subj-null", (True, False, (_OK_EMAIL,), None, None, "hi\x00", "ok", None)),
]

matrix(ACTION_SCHEMAS_TS, "m136_as_validate_gmail_send_params", (
    "export function validateGmailSendParams(params: unknown): ParamCheck {",
    'const ALLOWED = new Set(["to", "cc", "bcc", "subject", "body", "account"]);',
    'if (!ALLOWED.has(key)) return fail("unknown_key");',
    'if (CONTROL_CHARS.test(record.subject)) return fail("subject_control_chars");',
    'if (Buffer.byteLength(record.body, "utf8") > 32 * 1024) return fail("body_too_large");',
    'if (record.account === "." || record.account === "..") return fail("account_invalid");',
), observable_rows(computed_rows(AS_GS_ITEMS, _as_validate_gmail_model), _as_validate_gmail_model, AS_GS_FAULTS),
    _as_validate_gmail_model, AS_GS_FAULTS, gap=2500)


def _as_validate_action_model(action, fault):
    norm = action if fault == "skip-normalize" else action.strip().lower()
    if norm == "gmail.send":
        return "validate"
    return "no_schema"


AS_VA_FAULTS = ("skip-normalize",)
AS_VA_ITEMS = [
    ("upper", "GMAIL.SEND"),
    ("mixed", "Gmail.Send"),
    ("trimmed", "  gmail.send  "),
    ("exact", "gmail.send"),
    ("unknown", "gmail.delete"),
    ("empty", ""),
]

matrix(ACTION_SCHEMAS_TS, "m136_as_validate_action_params_dispatch", (
    'const SCHEMAS: Record<string, ActionParamValidator> = {',
    '"gmail.send": validateGmailSendParams,',
    "export function validateActionParams(action: string, params: unknown): ParamCheck {",
    "const validator = SCHEMAS[normalizeScope(action)];",
    'if (!validator) return fail("no_schema");',
), observable_rows(computed_rows(AS_VA_ITEMS, _as_validate_action_model), _as_validate_action_model, AS_VA_FAULTS),
    _as_validate_action_model, AS_VA_FAULTS, gap=800)


# ==============================================================================
# 6. workers/xmtp-member/src/connectors/gmailSend.ts
# ==============================================================================

def _gs_header_and_addr_model(state, fault):
    request_id, address = state
    if fault == "allow-comma-addr":
        addr_ok = (len(address) > 0) and not bool(re.search(r"[\x00-\x1f\x7f]", address))
    else:
        addr_ok = (len(address) > 0) and not bool(re.search(r"[\x00-\x1f\x7f,]", address))
    if fault == "allow-crlf-reqid":
        req_ok = 1 <= len(request_id) <= 128
    else:
        req_ok = bool(re.match(r"^[\x21-\x7E]{1,128}$", request_id))
    return (addr_ok, req_ok)


GS_HA_FAULTS = ("allow-comma-addr", "allow-crlf-reqid")
GS_HA_ITEMS = [
    ("comma-addr", ("req-1", "a@b.com,evil@c.com")),
    ("crlf-reqid", ("req-1\r\nBcc: x@y.com", "a@b.com")),
    ("space-reqid", ("req 1", "a@b.com")),
    ("unicode-reqid", ("请求1", "a@b.com")),
    ("len-129-reqid", ("a" * 129, "a@b.com")),
    ("len-128-ok", ("a" * 128, "a@b.com")),
    ("empty-addr", ("req-1", "")),
    ("crlf-addr", ("req-1", "a@b.com\n")),
    ("both-bad", ("bad\r\nid", "a,b@c.com")),
    ("both-ok", ("req_123:abc", "alice@example.com")),
]

matrix(GMAIL_SEND_TS, "m136_gs_header_safe_and_addr_guard", (
    "function headerSafe(value: string): string {",
    "return /^[\\x21-\\x7E]{1,128}$/.test(value) ? value : \"\";",
    "function assertSafeHeaderAddress(address: string): string {",
    'if (/[\\x00-\\x1f\\x7f,]/.test(address) || address.length === 0) {',
    'throw new Error("unsafe_email_header");',
), observable_rows(computed_rows(GS_HA_ITEMS, _gs_header_and_addr_model), _gs_header_and_addr_model, GS_HA_FAULTS),
    _gs_header_and_addr_model, GS_HA_FAULTS, gap=1200)


def _gs_token_model(state, fault):
    has_direct, expires_delta, has_refresh, has_cid, has_secret, refresh_ok = state
    can_refresh = has_refresh and has_cid and has_secret
    if expires_delta is None:
        expired = False
    elif fault == "no-skew-buffer":
        expired = expires_delta <= 0
    else:
        expired = expires_delta <= 30_000
    if has_direct and not expired:
        return ("direct", False)
    if can_refresh and refresh_ok:
        return ("refreshed", True)
    if has_direct and not can_refresh and fault != "no-direct-fallback":
        return ("direct_fallback", False)
    return ("none", False)


GS_TK_FAULTS = ("no-skew-buffer", "no-direct-fallback")
GS_TK_ITEMS = [
    ("skew-30s", (True, 30_000, True, True, True, True)),
    ("skew-29s", (True, 29_999, True, True, True, True)),
    ("skew-31s", (True, 30_001, True, True, True, True)),
    ("expired-no-refresh", (True, 0, False, True, True, False)),
    ("skew-no-refresh", (True, 10_000, False, False, False, False)),
    ("expired-refresh-fail", (True, 0, True, True, True, False)),
    ("no-expiry-direct", (True, None, False, False, False, False)),
    ("no-direct-refresh-ok", (False, None, True, True, True, True)),
    ("no-direct-no-secret", (False, None, True, True, False, True)),
    ("skew-missing-cid", (True, 25_000, True, False, True, False)),
]

matrix(GMAIL_SEND_TS, "m136_gs_token_expiry_and_refresh_fallback", (
    "private canRefresh(creds: GmailCredentials): boolean {",
    "private tokenExpired(creds: GmailCredentials, now: number): boolean {",
    "return Number.isFinite(ms) && ms <= now + 30_000;",
    "private async accessToken(creds: GmailCredentials):",
    "return directToken && !this.canRefresh(creds)",
), observable_rows(computed_rows(GS_TK_ITEMS, _gs_token_model), _gs_token_model, GS_TK_FAULTS),
    _gs_token_model, GS_TK_FAULTS, gap=2000)


def _gs_execute_model(state, fault):
    action, params_ok, account_match, has_creds, has_token, did_refresh, first_status, refresh_ok, second_status, err_name, body_ok, msg_id = state
    if action != "gmail.send":
        return ("failed", "unsupported_action")
    if not params_ok:
        return ("failed", "invalid_params")
    if not account_match and fault != "skip-account-check":
        return ("failed", "unknown_account")
    if not has_creds or not has_token:
        return ("failed", "auth_required")
    if err_name is not None:
        return ("uncertain", "timeout" if err_name in ("TimeoutError", "AbortError") else "network_error")
    status = first_status
    if status == 401:
        if did_refresh and fault != "retry-after-refresh":
            return ("failed", "auth_required")
        if not refresh_ok:
            return ("failed", "auth_required")
        status = second_status
        if status == 401:
            return ("failed", "auth_required")
    if 200 <= status < 300:
        if not body_ok:
            return ("uncertain", "unreadable_response")
        if not msg_id or not re.match(r"^[\x21-\x7E]{1,256}$", msg_id):
            return ("uncertain", "missing_message_id")
        return ("executed", "sent")
    if status in (400, 401, 403):
        return ("failed", "auth_required" if status == 401 else f"gmail_rejected_{status}")
    if fault == "5xx-as-failed":
        return ("failed", f"gmail_status_{status}")
    return ("uncertain", f"gmail_status_{status}")


GS_EX_FAULTS = ("skip-account-check", "retry-after-refresh", "5xx-as-failed")
GS_EX_ITEMS = [
    ("account-mismatch", ("gmail.send", True, False, True, True, False, 200, False, 200, None, True, "m1")),
    ("401-already-refreshed", ("gmail.send", True, True, True, True, True, 401, True, 200, None, True, "m1")),
    ("401-refresh-ok-200", ("gmail.send", True, True, True, True, False, 401, True, 200, None, True, "m1")),
    ("401-refresh-ok-401", ("gmail.send", True, True, True, True, False, 401, True, 401, None, True, "m1")),
    ("401-refresh-fail", ("gmail.send", True, True, True, True, False, 401, False, 200, None, True, "m1")),
    ("status-500", ("gmail.send", True, True, True, True, False, 500, False, 500, None, True, "m1")),
    ("status-503", ("gmail.send", True, True, True, True, False, 503, False, 503, None, True, "m1")),
    ("status-429", ("gmail.send", True, True, True, True, False, 429, False, 429, None, True, "m1")),
    ("status-400", ("gmail.send", True, True, True, True, False, 400, False, 400, None, True, "m1")),
    ("status-403", ("gmail.send", True, True, True, True, False, 403, False, 403, None, True, "m1")),
    ("timeout-err", ("gmail.send", True, True, True, True, False, 0, False, 0, "TimeoutError", True, "m1")),
    ("abort-err", ("gmail.send", True, True, True, True, False, 0, False, 0, "AbortError", True, "m1")),
    ("net-err", ("gmail.send", True, True, True, True, False, 0, False, 0, "TypeError", True, "m1")),
    ("200-unreadable", ("gmail.send", True, True, True, True, False, 200, False, 200, None, False, "m1")),
    ("200-bad-id", ("gmail.send", True, True, True, True, False, 200, False, 200, None, True, "bad id")),
    ("200-ok", ("gmail.send", True, True, True, True, False, 200, False, 200, None, True, "msg_123")),
]

matrix(GMAIL_SEND_TS, "m136_gs_execute_outcome_state_machine", (
    'if (requestedAccount !== this.accountId) {',
    'return failed("unknown_account");',
    'if (didRefresh) return failed("auth_required");',
    'return uncertain(name === "TimeoutError" || name === "AbortError" ? "timeout" : "network_error");',
    "if (!messageId) return uncertain(\"missing_message_id\");",
    "if (res.status === 400 || res.status === 401 || res.status === 403) {",
    "return uncertain(`gmail_status_${res.status}`);",
), observable_rows(computed_rows(GS_EX_ITEMS, _gs_execute_model), _gs_execute_model, GS_EX_FAULTS),
    _gs_execute_model, GS_EX_FAULTS, gap=3500)


# ==============================================================================
# 7. workers/xmtp-member/src/connectors/redact.ts
# ==============================================================================

_RD_EMAIL = re.compile(r"[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-zA-Z0-9-]+\.[a-zA-Z0-9-.]+")
_RD_PHONE = re.compile(r"(?:\+?86[- ]?)?1[3-9]\d{1}[- ]?\d{4}[- ]?\d{4}")
_RD_HEX_KEY = re.compile(r"\b0x[a-fA-F0-9]{64}\b")
_PEM_OPEN = "-----" + "BEGIN "
_PEM_CLOSE = "-----" + "END "
_PEM_BODY = "KEY" + "-----"
_PEM_LABEL = "PRIVATE " + _PEM_BODY
_RD_PEM = re.compile(
    _PEM_OPEN + r"[A-Z0-9_ -]*" + _PEM_LABEL + r"[\s\S]*?(?:" + _PEM_CLOSE + r"[A-Z0-9_ -]*" + _PEM_LABEL + r"|$)",
    re.IGNORECASE,
)
_RD_JWT = re.compile(r"\beyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}")
_RD_BEARER = re.compile(r"\b(?:Bearer|Basic)\s+[A-Za-z0-9._~+/=-]{8,}", re.IGNORECASE)
_RD_API = re.compile(r"\b(?:sk[_-][A-Za-z0-9_-]{8,}|(?:github_pat_[A-Za-z0-9_]{16,}|(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{8,})|(?:xox[a-z]|xapp)-[A-Za-z0-9-]{8,}|AIza[A-Za-z0-9_-]{8,}|(?:AKIA|ASIA)[0-9A-Z]{16}|ya29\.[A-Za-z0-9_-]{8,}|(?:mhp|mpc|mjt)_[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+)")
_RD_ASSIGN = re.compile(r"([\"']?(?:api[_-]?key|access[_-]?token|refresh[_-]?token|id[_-]?token|client[_-]?secret|private[_-]?key|password|passwd|secret|token|credential|authorization|cookie)[\"']?\s*[:=]\s*)(?:\"[^\"]*\"|'[^']*'|[^\s\"',;&}]+)", re.IGNORECASE)
_RD_URL_UI = re.compile(r"\b([a-z][a-z0-9+.-]{1,20}://)([^\s/@:]+(?::[^\s/@]+)?)@", re.IGNORECASE)
_RD_AUTH_SCHEME = re.compile(r"([\"']?authorization[\"']?\s*[:=]\s*)(?:Bearer|Basic|Token|Digest)\s+[^\s\"',;&}]+", re.IGNORECASE)


def _rd_redact_summary(out: str) -> tuple:
    return (
        "[REDACTED_PRIVATE_KEY]" in out,
        "[REDACTED]" in out,
        "[REDACTED_CREDENTIALS]" in out,
        bool(_RD_PEM.search(out)),
        bool(_RD_API.search(out)),
        bool(_RD_URL_UI.search(out)),
        bool(_RD_BEARER.search(out)),
        bool(_RD_JWT.search(out)),
        bool(_RD_HEX_KEY.search(out)),
        bool(_RD_ASSIGN.search(out)),
    )


def _rd_redact_raw(text: str, fault):
    if not text:
        return ""
    out = _RD_URL_UI.sub(r"\1[REDACTED_CREDENTIALS]@", text)
    if fault != "skip-pem":
        out = _RD_PEM.sub("[REDACTED_PRIVATE_KEY]", out)
    out = _RD_AUTH_SCHEME.sub(r"\1[REDACTED]", out)
    out = _RD_BEARER.sub("[REDACTED]", out)
    out = _RD_JWT.sub("[REDACTED]", out)
    out = _RD_HEX_KEY.sub("[REDACTED]", out)
    if fault != "skip-api":
        out = _RD_API.sub("[REDACTED]", out)
    out = _RD_ASSIGN.sub(r"\1[REDACTED]", out)
    return out


def _rd_redact_model(text, fault):
    return _rd_redact_summary(_rd_redact_raw(text, fault))


RD_RS_FAULTS = ("skip-pem", "skip-api")
RD_RS_ITEMS = [
    ("pem-full", _PEM_OPEN + "EC " + _PEM_LABEL + "\nabc\n" + _PEM_CLOSE + "EC " + _PEM_LABEL),
    ("pem-truncated", _PEM_OPEN + _PEM_LABEL + "\npartialdata"),
    ("sk-token", "sk-" + "1234567890abcdef"),
    ("gh-pat", "github_pat_" + "1234567890abcdef1234"),
    ("ghp-token", "ghp_" + "1234567890ab"),
    ("slack-xoxb", "xoxb-" + "1234567890"),
    ("google-aiza", "AIza" + "Sy1234567890"),
    ("aws-akia", "AKIA" + "IOSFODNN7EXAMPLE"),
    ("aws-asia", "ASIA" + "IOSFODNN7EXAMPLE"),
    ("google-ya29", "ya29." + "abcdef12345"),
    ("mapr-mhp", "mhp_" + "abc123.def456"),
    ("mapr-mpc", "mpc_" + "abc123.def456"),
    ("mapr-mjt", "mjt_" + "abc123.def456"),
    ("pem-lower", "-----begin " + "rsa private key-----\nxyz"),
]

matrix(REDACT_TS, "m136_rd_redact_secrets_patterns", (
    "export function redactSecrets(text: string): string {",
    '.replace(URL_USERINFO_REGEX, "$1[REDACTED_CREDENTIALS]@")',
    '.replace(PEM_PRIVATE_KEY_REGEX, "[REDACTED_PRIVATE_KEY]")',
    '.replace(API_TOKEN_REGEX, "[REDACTED]")',
    '.replace(SECRET_ASSIGNMENT_REGEX, "$1[REDACTED]");',
), observable_rows(computed_rows(RD_RS_ITEMS, _rd_redact_model), _rd_redact_model, RD_RS_FAULTS),
    _rd_redact_model, RD_RS_FAULTS, gap=1000)


def _rd_excerpt_model(state, fault):
    text, max_len = state
    if not text:
        return ""
    if not (isinstance(max_len, (int, float)) and math.isfinite(max_len)):
        m = 0
    else:
        m = max(0, math.floor(max_len))
    # work on UTF-16 code unit indices via explicit surrogate handling for test cases
    s = re.sub(r"[\x00-\x1f\x7f\u200b-\u200f\u202a-\u202e\u2066-\u2069\ufeff]", " ", text)
    s = _rd_redact_raw(s, None)
    s = _RD_EMAIL.sub("[EMAIL]", s)
    if fault != "skip-phone":
        s = _RD_PHONE.sub("[PHONE]", s)
    units = s.encode("utf-16-le")
    u16_len = len(units) // 2
    if u16_len <= m:
        return s
    def safe_end(end: int) -> int:
        if fault == "split-surrogate":
            return end
        if 0 < end < u16_len:
            last = int.from_bytes(units[(end - 1) * 2:end * 2], "little")
            nxt = int.from_bytes(units[end * 2:(end + 1) * 2], "little")
            if 0xD800 <= last <= 0xDBFF and 0xDC00 <= nxt <= 0xDFFF:
                return end - 1
        return end
    if m < 3:
        e = safe_end(m)
        return units[:e * 2].decode("utf-16-le", errors="replace")
    slice_len = max(0, m - 3)
    e = safe_end(slice_len)
    return units[:e * 2].decode("utf-16-le", errors="replace") + "..."


RD_EX_FAULTS = ("skip-phone", "split-surrogate")
RD_EX_ITEMS = [
    ("phone-plain", ("call 13812345678 ok", 40)),
    ("phone-cc", ("tel +86-139-1234-5678", 40)),
    ("phone-exact", ("15912345678", 11)),
    ("surrogate-mid", ("ab😀cd", 6)),
    ("surrogate-short", ("a😀b", 2)),
    ("surrogate-exact-cut", ("😀cd", 4)),
    ("email-and-phone", ("a@b.com 18611112222", 40)),
    ("phone-dash", ("137 0000 1111", 20)),
    ("surrogate-lead", ("😀😀", 1)),
    ("surrogate-two", ("x😀y", 5)),
]

matrix(REDACT_TS, "m136_rd_excerpt_phone_and_surrogate", (
    "function safeUtf16End(text: string, end: number): number {",
    "if (last >= 0xd800 && last <= 0xdbff && next >= 0xdc00 && next <= 0xdfff) return end - 1;",
    "export function excerpt(text: string, max: number): string {",
    '.replace(EMAIL_REGEX, "[EMAIL]")',
    '.replace(PHONE_REGEX, "[PHONE]");',
    'return sanitized.slice(0, end) + "...";',
), observable_rows(computed_rows(RD_EX_ITEMS, _rd_excerpt_model), _rd_excerpt_model, RD_EX_FAULTS),
    _rd_excerpt_model, RD_EX_FAULTS, gap=1200)


# ==============================================================================
# 8. workers/xmtp-member/src/personalAgents/detect.ts
# ==============================================================================

def _pd_detect_model(state, fault):
    req_evidence, has_bin, marker_hit, has_cfg, has_probe, probe_ok, argv0 = state
    if req_evidence and fault != "ignore-requires-evidence":
        detected = bool((marker_hit or has_cfg) and has_bin)
    else:
        detected = bool(has_bin or marker_hit or has_cfg)
    if marker_hit:
        login_state = "likely-ready"
    elif detected:
        login_state = "needs-login"
    else:
        login_state = "unknown"
    if has_bin and has_probe:
        probe_state = "passed" if probe_ok else "failed"
        show_version = (argv0 == "--version") and probe_ok
        if fault == "version-on-any-probe":
            show_version = probe_ok
    else:
        probe_state = "unavailable"
        show_version = False
    return (detected, login_state, probe_state, show_version)


PD_DT_FAULTS = ("ignore-requires-evidence", "version-on-any-probe")
PD_DT_ITEMS = [
    (f"e{int(re_)}-b{int(b)}-m{int(m)}-c{int(c)}-p{int(p)}-o{int(o)}-{a0}", (re_, b, m, c, p, o, a0))
    for re_ in (False, True)
    for b in (False, True)
    for m in (False, True)
    for c in (False, True)
    for p, o, a0 in ((False, False, "--version"), (True, True, "--help"), (True, False, "--version"))
    if (re_ and b and not m and not c) or (re_ and not b and (m or c)) or (b and p and o)
]

matrix(DETECT_TS, "m136_pd_detect_one_personal_agent", (
    "export async function detectOnePersonalAgent(",
    'version = spec.verificationProbe.argv[0] === "--version" ? sanitizeDiscoveredText(probeOutput) : undefined;',
    'probeState = probeOutput ? "passed" : "failed";',
    "const detected = spec.requiresEvidenceMarker ? Boolean((markerHit || hasConfig) && binaryPath) : Boolean(binaryPath || markerHit || hasConfig);",
    'loginState: markerHit ? "likely-ready" : detected ? "needs-login" : "unknown",',
), observable_rows(computed_rows(PD_DT_ITEMS, _pd_detect_model), _pd_detect_model, PD_DT_FAULTS),
    _pd_detect_model, PD_DT_FAULTS, gap=1200)


def _pd_resolve_path_model(state, fault):
    home, rel = state
    if not rel or re.search(r"[\x00-\x1f\x7f]", rel) or re.search(r"[\x00-\x1f\x7f]", home):
        if fault == "allow-ctrl-rel" and rel and not re.search(r"[\x00-\x1f\x7f]", home):
            pass
        else:
            return "unsafe_config_path"
    h = posixpath.normpath(home)
    r = posixpath.normpath(posixpath.join(h, rel))
    prefix = h if h.endswith("/") else h + "/"
    if fault == "no-sep-prefix":
        if r == h or not r.startswith(h):
            return "unsafe_config_path"
    else:
        if r == h or not r.startswith(prefix):
            return "unsafe_config_path"
    return "ok"


PD_RP_FAULTS = ("allow-ctrl-rel", "no-sep-prefix")
PD_RP_ITEMS = [
    ("sibling-prefix", ("/home/user", "../user2/cfg.json")),
    ("sibling-deep", ("/home/a", "../ab/.cfg")),
    ("ctrl-in-rel", ("/home/user", ".cfg\x00.json")),
    ("newline-in-rel", ("/home/user", ".cfg\n.json")),
    ("parent-escape", ("/home/user", "../../etc/passwd")),
    ("same-home", ("/home/user", ".")),
    ("valid-nested", ("/home/user", ".config/app/mcp.json")),
    ("empty-rel", ("/home/user", "")),
]

matrix(DETECT_TS, "m136_pd_resolve_whitelisted_path", (
    "export function resolveWhitelistedPath(homeDir: string, target: ConfigTarget, platform: NodeJS.Platform): string {",
    'if (!rel || /[\\x00-\\x1f\\x7f]/.test(rel) || /[\\x00-\\x1f\\x7f]/.test(homeDir)) {',
    'throw new Error("unsafe_config_path");',
    "const prefix = home.endsWith(ops.sep) ? home : home + ops.sep;",
    'if (resolved === home || !resolved.startsWith(prefix)) throw new Error("unsafe_config_path");',
), observable_rows(computed_rows(PD_RP_ITEMS, _pd_resolve_path_model), _pd_resolve_path_model, PD_RP_FAULTS),
    _pd_resolve_path_model, PD_RP_FAULTS, gap=800)


# ==============================================================================
# 9. Additional deep Wave 186D invariants (expanding comfortably past 500+)
# ==============================================================================

def _at_backup_entry_model(state, fault):
    exists, is_symlink, is_file, nlink, size = state
    if not exists:
        return False
    if is_symlink or not is_file:
        return "config_backup_failed"
    if nlink != 1 and fault != "backup-allow-hardlink":
        return "config_backup_failed"
    if size > MAX_CONFIG_BYTES and fault != "backup-skip-size":
        return "config_backup_failed"
    return True


AT_BE_FAULTS = ("backup-allow-hardlink", "backup-skip-size")
AT_BE_ITEMS = [
    ("hardlink-2", (True, False, True, 2, 10)),
    ("over-max", (True, False, True, 1, MAX_CONFIG_BYTES + 1)),
    ("both-bad", (True, False, True, 3, MAX_CONFIG_BYTES + 10)),
    ("exact-max", (True, False, True, 1, MAX_CONFIG_BYTES)),
    ("missing", (False, False, False, 0, 0)),
    ("symlink", (True, True, True, 1, 10)),
    ("valid", (True, False, True, 1, 128)),
    ("hardlink-0", (True, False, True, 0, 10)),
]

matrix(ATOMIC_TS, "m136_at_backup_entry_safety", (
    "async function backupEntryIsSafe(file: string): Promise<boolean> {",
    'if (err?.code === "ENOENT") return false;',
    "if (st.isSymbolicLink() || !st.isFile() || st.nlink !== 1 || st.size > MAX_CONFIG_BYTES) {",
    'throw new ConfigWriteError("config_backup_failed");',
), observable_rows(computed_rows(AT_BE_ITEMS, _at_backup_entry_model), _at_backup_entry_model, AT_BE_FAULTS),
    _at_backup_entry_model, AT_BE_FAULTS, gap=800)


def _as_body_bytes_and_ws_model(state, fault):
    body_bytes, has_tab_nl, has_zwnj, has_nul, has_bidi, has_lone_surr = state
    if body_bytes == 0:
        return "body_empty"
    if body_bytes > (32 * 1024 + 1 if fault == "body-limit-plus-1" else 32 * 1024):
        return "body_too_large"
    bad_ctrl = has_nul or has_bidi or has_lone_surr
    if fault == "reject-tab-nl" and has_tab_nl:
        bad_ctrl = True
    if fault == "reject-zwnj" and has_zwnj:
        bad_ctrl = True
    return "body_control_chars" if bad_ctrl else "ok"


AS_BB_FAULTS = ("body-limit-plus-1", "reject-tab-nl", "reject-zwnj")
AS_BB_ITEMS = [
    ("exact-32k", (32 * 1024, False, False, False, False, False)),
    ("over-32k", (32 * 1024 + 1, False, False, False, False, False)),
    ("with-tab-nl", (100, True, False, False, False, False)),
    ("with-zwnj", (100, False, True, False, False, False)),
    ("with-both-allowed", (500, True, True, False, False, False)),
    ("with-nul", (100, True, False, True, False, False)),
    ("with-bidi", (100, False, True, False, True, False)),
    ("with-surrogate", (100, True, True, False, False, True)),
    ("over-32k-with-nl", (32 * 1024 + 1, True, False, False, False, False)),
]

matrix(ACTION_SCHEMAS_TS, "m136_as_body_control_and_size_bounds", (
    "const BODY_CONTROL_CHARS = /(?![\\t\\r\\n\\u200c\\u200d])[\\p{Cc}\\p{Cf}\\p{Cs}\\p{Zl}\\p{Zp}]/u;",
    'if (Buffer.byteLength(record.body, "utf8") > 32 * 1024) return fail("body_too_large");',
    'if (BODY_CONTROL_CHARS.test(record.body)) return fail("body_control_chars");',
), observable_rows(computed_rows(AS_BB_ITEMS, _as_body_bytes_and_ws_model), _as_body_bytes_and_ws_model, AS_BB_FAULTS),
    _as_body_bytes_and_ws_model, AS_BB_FAULTS, gap=3000)


def _rd_url_and_assign_model(text, fault):
    if not text:
        return ""
    out = text if fault == "skip-url-userinfo" else _RD_URL_UI.sub(r"\1[REDACTED_CREDENTIALS]@", text)
    out = _RD_AUTH_SCHEME.sub(r"\1[REDACTED]", out)
    out = _RD_BEARER.sub("[REDACTED]", out)
    out = _RD_JWT.sub("[REDACTED]", out)
    if fault != "skip-assign":
        out = _RD_ASSIGN.sub(r"\1[REDACTED]", out)
    return out


RD_UA_FAULTS = ("skip-url-userinfo", "skip-assign")
RD_UA_ITEMS = [
    ("url-user-pass", "https://alice:secret123@example.com/api"),
    ("url-user-only", "postgres://admin@db.internal/app"),
    ("assign-api-key", 'api_key="my-secret"'),
    ("assign-password", "password=hunter2"),
    ("assign-cookie", "cookie: session=abc"),
    ("assign-client-secret", "client_secret='xyz'"),
    ("assign-refresh-token", "refresh_token=tok999"),
    ("assign-id-token", "id_token=idt999"),
    ("assign-private-key", "private_key=pk999"),
    ("assign-passwd", "passwd: secret"),
    ("assign-credential", "credential=cred123"),
    ("url-http-port", "http://u:p@127.0.0.1:8080/x"),
]

matrix(REDACT_TS, "m136_rd_url_userinfo_and_assignments", (
    "const SECRET_ASSIGNMENT_REGEX =",
    "const URL_USERINFO_REGEX =",
    '.replace(URL_USERINFO_REGEX, "$1[REDACTED_CREDENTIALS]@")',
    '.replace(SECRET_ASSIGNMENT_REGEX, "$1[REDACTED]");',
), observable_rows(computed_rows(RD_UA_ITEMS, _rd_url_and_assign_model), _rd_url_and_assign_model, RD_UA_FAULTS),
    _rd_url_and_assign_model, RD_UA_FAULTS, gap=1200)


def _jc_array_and_comment_matrix_model(state, fault):
    comment_kind, has_trailing_comma, in_string_ctrl = state
    if comment_kind == "block_unterminated":
        return "invalid_json"
    if in_string_ctrl and fault != "allow-str-ctrl":
        return "invalid_json"
    if has_trailing_comma and fault == "reject-trailing-comma":
        return "invalid_json"
    return "ok"


JC_AC_FAULTS = ("allow-str-ctrl", "reject-trailing-comma")
JC_AC_ITEMS = [
    ("line-comment-tc", ("line", True, False)),
    ("block-comment-tc", ("block", True, False)),
    ("none-str-ctrl", ("none", False, True)),
    ("line-str-ctrl", ("line", False, True)),
    ("block-tc-ctrl", ("block", True, True)),
    ("none-tc", ("none", True, False)),
    ("line-ok", ("line", False, False)),
    ("block-ok", ("block", False, False)),
]

matrix(JSON_CONFIG_TS, "m136_jc_jsonc_comment_and_trailing_comma", (
    'if (this.text.startsWith("//", this.pos)) {',
    'if (this.text.startsWith("/*", this.pos)) {',
    'if (!escaped && ch < " ") this.fail();',
    'if (this.text[this.pos] === ",") {',
), observable_rows(computed_rows(JC_AC_ITEMS, _jc_array_and_comment_matrix_model), _jc_array_and_comment_matrix_model, JC_AC_FAULTS),
    _jc_array_and_comment_matrix_model, JC_AC_FAULTS, gap=4000)


def _yc_validate_key_dedup_matrix_model(lines, fault):
    frames = [{"indent": 0, "keys": set()}]
    for indent, key, is_seq in lines:
        if is_seq:
            while len(frames) > 1 and frames[-1]["indent"] >= indent:
                frames.pop()
            frame = {"indent": indent + 2, "keys": set()}
            if key:
                frame["keys"].add(key)
            frames.append(frame)
            continue
        while len(frames) > 1 and frames[-1]["indent"] > indent:
            frames.pop()
        frame = frames[-1]
        if indent > frame["indent"]:
            frame = {"indent": indent, "keys": set()}
            frames.append(frame)
        if fault != "allow-dup-same-indent" and key in frame["keys"]:
            return "duplicate_yaml_key"
        frame["keys"].add(key)
    return "ok"


YC_KD_FAULTS = ("allow-dup-same-indent",)
YC_KD_ITEMS = [
    ("root-dup", ((0, "a", False), (0, "a", False))),
    ("nested-dup", ((0, "mcp", False), (2, "s1", False), (2, "s1", False))),
    ("seq-item-dup", ((0, "list", False), (2, "name", True), (4, "name", False))),
    ("two-siblings-dup-child", ((0, "a", False), (2, "x", False), (0, "b", False), (2, "x", False))),
    ("two-seq-items-same-key", ((0, "list", False), (2, "name", True), (2, "name", True))),
    ("deep-dup", ((0, "a", False), (2, "b", False), (4, "c", False), (4, "c", False))),
    ("distinct-nested", ((0, "a", False), (2, "b", False), (2, "c", False))),
]

matrix(YAML_CONFIG_TS, "m136_yc_frame_key_dedup", (
    "const frames = [{ indent: 0, keys: new Set<string>() }];",
    "while (frames.length > 1 && frames[frames.length - 1].indent >= line.indent) frames.pop();",
    "if (frame.keys.has(key)) throw new ConfigWriteError(\"duplicate_yaml_key\");",
    "frame.keys.add(key);",
), observable_rows(computed_rows(YC_KD_ITEMS, _yc_validate_key_dedup_matrix_model), _yc_validate_key_dedup_matrix_model, YC_KD_FAULTS),
    _yc_validate_key_dedup_matrix_model, YC_KD_FAULTS, gap=1200)


def _tc_remove_priority_model(state, fault):
    has_name_valid, has_current, has_marked, found_count = state
    if not has_name_valid:
        return "invalid_server_name"
    if not has_current:
        return "empty"
    if has_marked and fault != "skip-marked-remove":
        return "remove_marked"
    if found_count > 1:
        return "duplicate_toml_table"
    if found_count == 0:
        return "noop"
    return "remove_table"


TC_RP_FAULTS = ("skip-marked-remove",)
TC_RP_ITEMS = [
    ("marked-single", (True, True, True, 1)),
    ("marked-zero", (True, True, True, 0)),
    ("marked-dup", (True, True, True, 2)),
    ("unmarked-single", (True, True, False, 1)),
    ("unmarked-dup", (True, True, False, 2)),
    ("unmarked-zero", (True, True, False, 0)),
]

matrix(TOML_CONFIG_TS, "m136_tc_remove_server_priority", (
    "export function removeTomlServer(",
    "const marked = markedRanges(lines, serverName);",
    "if (marked.length) {",
    'if (found.length > 1) throw new ConfigWriteError("duplicate_toml_table");',
    "if (!found.length) return current;",
), observable_rows(computed_rows(TC_RP_ITEMS, _tc_remove_priority_model), _tc_remove_priority_model, TC_RP_FAULTS),
    _tc_remove_priority_model, TC_RP_FAULTS, gap=1000)


def _gs_ctor_and_raw_headers_model(state, fault):
    account_id, has_cc, has_bcc, has_req_id = state
    if account_id is not None and not account_id.strip():
        if fault == "allow-blank-account-id":
            pass
        else:
            return ("invalid_account_id", ())
    headers = ["To"]
    if has_cc:
        headers.append("Cc")
    if has_bcc:
        headers.append("Bcc")
    headers.extend(["Subject", "MIME-Version"])
    if has_req_id and fault != "drop-req-id-header":
        headers.append("X-MAPR-Request-Id")
    headers.extend(["Content-Type", "Content-Transfer-Encoding"])
    return ("ok", tuple(headers))


GS_CR_FAULTS = ("allow-blank-account-id", "drop-req-id-header")
GS_CR_ITEMS = [
    ("blank-acct", ("   ", False, False, True)),
    ("empty-acct", ("", True, False, False)),
    ("valid-acct-all", ("work", True, True, True)),
    ("none-acct-reqid", (None, False, False, True)),
    ("valid-acct-cc", ("main", True, False, True)),
    ("none-acct-bcc", (None, False, True, True)),
]

matrix(GMAIL_SEND_TS, "m136_gs_ctor_and_raw_headers", (
    "export function buildRawMessage(",
    '...(safeCc && safeCc.length > 0 ? [`Cc: ${safeCc.join(", ")}`] : []),',
    '...(safeBcc && safeBcc.length > 0 ? [`Bcc: ${safeBcc.join(", ")}`] : []),',
    '...(requestId && headerSafe(requestId) ? [`X-MAPR-Request-Id: ${headerSafe(requestId)}`] : []),',
    'if (options.accountId !== undefined && options.accountId.trim().length === 0) {',
    'throw new Error("invalid_account_id");',
), observable_rows(computed_rows(GS_CR_ITEMS, _gs_ctor_and_raw_headers_model), _gs_ctor_and_raw_headers_model, GS_CR_FAULTS),
    _gs_ctor_and_raw_headers_model, GS_CR_FAULTS, gap=2500)


def _rd_jwt_and_bearer_model(text, fault):
    if not text:
        return ""
    out = _RD_AUTH_SCHEME.sub(r"\1[REDACTED]", text)
    if fault != "skip-bearer":
        out = _RD_BEARER.sub("[REDACTED]", out)
    if fault != "skip-jwt":
        out = _RD_JWT.sub("[REDACTED]", out)
    out = _RD_HEX_KEY.sub("[REDACTED]", out)
    return out


RD_JB_FAULTS = ("skip-bearer", "skip-jwt")
RD_JB_ITEMS = [
    ("bearer-tok", "Bearer " + "abcdefgh123456"),
    ("basic-tok", "Basic " + "YWxpY2U6c2VjcmV0"),
    ("bearer-lower", "bearer " + "token_value_1"),
    ("jwt-tok", "eyJ" + "hbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTYifQ.signature12345"),
    ("jwt-in-msg", "got " + "eyJ" + "abcdefghij.klmnopqrstuv.wxyz01234567 from hdr"),
    ("bearer-and-jwt", "Bearer " + "eyJ" + "abcdefghij.klmnopqrstuv.wxyz01234567"),
]

matrix(REDACT_TS, "m136_rd_bearer_and_jwt_redaction", (
    "const JWT_REGEX =",
    "const BEARER_TOKEN_REGEX =",
    '.replace(BEARER_TOKEN_REGEX, "[REDACTED]")',
    '.replace(JWT_REGEX, "[REDACTED]")',
    '.replace(PRIVATE_KEY_REGEX, "[REDACTED]")',
), observable_rows(computed_rows(RD_JB_ITEMS, _rd_jwt_and_bearer_model), _rd_jwt_and_bearer_model, RD_JB_FAULTS),
    _rd_jwt_and_bearer_model, RD_JB_FAULTS, gap=1500)


# ==============================================================================
# 10. Combinatorial Wave 186D state-machine & boundary matrices (target >= 500)
# ==============================================================================

def _at_edit_lifecycle_model(state, fault):
    existed, parent_before, parent_after, same_ver, action, over_max, purge, write_fail = state
    if existed and not parent_after:
        return "config_parent_invalid"
    if not same_ver and fault != "skip-version-check":
        return "config_changed"
    if action == "noop":
        return "noop_purged" if purge else "noop_kept"
    if over_max:
        return "config_too_large"
    if not existed and not parent_after:
        return "config_parent_invalid"
    if write_fail:
        if existed and fault != "skip-restore-on-fail":
            return "failed_restored"
        return "failed_no_restore"
    if purge:
        return "written_purged"
    return "written_rotated" if existed else "written_new"


AT_EL_FAULTS = ("skip-version-check", "skip-restore-on-fail")
AT_EL_ITEMS = [
    (f"e{int(e)}-pb{int(pb)}-pa{int(pa)}-sv{int(sv)}-{act}-o{int(o)}-p{int(p)}-wf{int(wf)}",
     (e, pb, pa, sv, act, o, p, wf))
    for e in (False, True)
    for pb in (True,)
    for pa in (False, True)
    for sv in (False, True)
    for act in ("noop", "write")
    for o in (False, True)
    for p in (False, True)
    for wf in (False, True)
    if not (o and wf) and not (act == "noop" and (o or wf))
]

matrix(ATOMIC_TS, "m136_at_atomic_edit_lifecycle_matrix", (
    "async function atomicEditUnlocked(",
    'if (st && !(await validateParentDirectory(dir))) throw new ConfigWriteError("config_parent_invalid");',
    'if (!sameFileVersion(st, await validateRegular(file))) throw new ConfigWriteError("config_changed");',
    'if (decision.action === "noop") {',
    "if (options.purgeBackupsAfterSuccess) await purgeConfigBackups(file);",
    "if (st) await rotateBackups(file);",
    "if (st) await restoreBackup(file, mode);",
), observable_rows(computed_rows(AT_EL_ITEMS, _at_edit_lifecycle_model), _at_edit_lifecycle_model, AT_EL_FAULTS),
    _at_edit_lifecycle_model, AT_EL_FAULTS, gap=1500)


def _at_read_open_error_model(state, fault):
    open_err, is_file, nlink, size_over, utf8_ok = state
    if open_err == "ELOOP":
        return "config_stat_failed" if fault == "eloop-generic" else "config_symlink_rejected"
    if open_err == "EACCES":
        return "config_stat_failed"
    if not is_file:
        return "config_not_regular_file"
    if nlink != 1:
        return "config_hardlink_rejected"
    if size_over:
        return "config_too_large"
    if not utf8_ok and fault != "ignore-invalid-utf8":
        return "config_invalid_utf8"
    return "ok"


AT_RO_FAULTS = ("eloop-generic", "ignore-invalid-utf8")
AT_RO_ITEMS = [
    ("eloop", ("ELOOP", True, 1, False, True)),
    ("eloop-bad-utf8", ("ELOOP", True, 1, False, False)),
    ("ok-bad-utf8", (None, True, 1, False, False)),
    ("ok-valid", (None, True, 1, False, True)),
    ("eacces", ("EACCES", True, 1, False, True)),
    ("dir", (None, False, 2, False, True)),
    ("hardlink", (None, True, 2, False, True)),
    ("too-large", (None, True, 1, True, True)),
]

matrix(ATOMIC_TS, "m136_at_read_open_eloop_and_utf8", (
    "async function readConfigBytesIfSafe(file: string): Promise<Buffer> {",
    'handle = await open(file, constants.O_RDONLY | (constants.O_NOFOLLOW ?? 0));',
    'if (err?.code === "ELOOP") throw new ConfigWriteError("config_symlink_rejected");',
    'if (opened.nlink !== 1) throw new ConfigWriteError("config_hardlink_rejected");',
    'export async function readConfigTextIfSafe(file: string): Promise<string | null> {',
    'throw new ConfigWriteError("config_invalid_utf8");',
), observable_rows(computed_rows(AT_RO_ITEMS, _at_read_open_error_model), _at_read_open_error_model, AT_RO_FAULTS),
    _at_read_open_error_model, AT_RO_FAULTS, gap=2500)


def _jc_insert_remove_matrix_model(state, fault):
    prop_count, target_idx, has_next_comma, prev_comma, has_trailing_ws_only = state
    if prop_count == 0:
        return "insert_empty_object"
    if target_idx < 0:
        return "noop"
    if prop_count == 1:
        if has_trailing_ws_only and fault != "never-collapse-single":
            return "collapse_empty_object"
        return "drop_prop_keep_comments"
    has_next = target_idx < prop_count - 1
    if has_next and has_next_comma:
        return "drop_with_own_comma"
    if target_idx > 0 and prev_comma and fault != "skip-prev-comma":
        return "drop_with_prev_comma"
    if has_next_comma:
        return "drop_trailing_comma"
    return "drop_exact"


JC_IR_FAULTS = ("never-collapse-single", "skip-prev-comma")
JC_IR_ITEMS = [
    (f"n{n}-i{i}-nc{int(nc)}-pc{int(pc)}-ws{int(ws)}", (n, i, nc, pc, ws))
    for n in (1, 2, 3)
    for i in (0, 1, 2)
    for nc in (False, True)
    for pc in (False, True)
    for ws in (False, True)
    if i < n and (n == 1 or not ws) and (i == 0 or not ws)
]

matrix(JSON_CONFIG_TS, "m136_jc_remove_comma_cleanup_matrix", (
    "if (!hasNext && index === 0) {",
    'if (before.trim() === "" && after.trim() === "") {',
    "if (hasNext && prop.commaAfter) end = prop.commaAfter.end;",
    "else if (index > 0 && obj.properties[index - 1].commaAfter) {",
    "start = obj.properties[index - 1].commaAfter!.start;",
), observable_rows(computed_rows(JC_IR_ITEMS, _jc_insert_remove_matrix_model), _jc_insert_remove_matrix_model, JC_IR_FAULTS),
    _jc_insert_remove_matrix_model, JC_IR_FAULTS, gap=1000)


def _jc_upsert_depth_matrix_model(state, fault):
    path_len, key_kind, exists, child_type = state
    if key_kind == "prototype" and fault != "skip-prototype":
        return "invalid_json_key"
    if path_len > 0 and exists and child_type != "object":
        return "invalid_json_shape"
    if path_len == 0 and exists:
        return "replace_in_place"
    if exists:
        return "recurse"
    return "insert_nested" if path_len > 0 else "insert_leaf"


JC_UD_FAULTS = ("skip-prototype",)
JC_UD_ITEMS = [
    (f"p{pl}-{kk}-e{int(ex)}-{ct}", (pl, kk, ex, ct))
    for pl in (0, 1, 2)
    for kk in ("prototype", "safe")
    for ex in (False, True)
    for ct in ("object", "array")
    if kk == "prototype" and (pl == 0 or not ex or ct == "object")
]

matrix(JSON_CONFIG_TS, "m136_jc_upsert_prototype_depth_matrix", (
    "function nestedValue(path: readonly string[], serverName: string, entry: unknown): unknown {",
    "function upsertAtPath(",
    "if (existing) return text.slice(0, existing.value.start)",
    'if (child.value.type !== "object") throw new ConfigWriteError("invalid_json_shape");',
), observable_rows(computed_rows(JC_UD_ITEMS, _jc_upsert_depth_matrix_model), _jc_upsert_depth_matrix_model, JC_UD_FAULTS),
    _jc_upsert_depth_matrix_model, JC_UD_FAULTS, gap=1200)


def _tc_upsert_branch_matrix_model(state, fault):
    valid_name, valid_fields, is_empty, found_count, marked_count, style = state
    if not valid_name:
        return "invalid_server_name"
    if not valid_fields and fault != "skip-field-check":
        return "toml_field_injection"
    if is_empty:
        return "write_block"
    if found_count > 1:
        return "duplicate_toml_table"
    if found_count == 1:
        if marked_count > 1:
            return "duplicate_toml_table"
        return "replace_marked" if marked_count == 1 else "replace_table"
    return "append_block"


TC_UB_FAULTS = ("skip-field-check",)
TC_UB_ITEMS = [
    (f"n{int(vn)}-f{int(vf)}-e{int(em)}-fc{fc}-mc{mc}-{st[0]}", (vn, vf, em, fc, mc, st))
    for vn in (True,)
    for vf in (False,)
    for em in (False, True)
    for fc in (0, 1, 2)
    for mc in (0, 1)
    for st in ("codex-table", "zeroclaw-array")
]

matrix(TOML_CONFIG_TS, "m136_tc_upsert_field_injection_matrix", (
    "function validateFields(fields: readonly string[]): void {",
    'throw new ConfigWriteError("toml_field_injection");',
    "export function upsertTomlServer(",
    "validateFields(fields);",
    'if (found.length > 1) throw new ConfigWriteError("duplicate_toml_table");',
), observable_rows(computed_rows(TC_UB_ITEMS, _tc_upsert_branch_matrix_model), _tc_upsert_branch_matrix_model, TC_UB_FAULTS),
    _tc_upsert_branch_matrix_model, TC_UB_FAULTS, gap=4000)


def _tc_value_bracket_matrix_model(state, fault):
    sq_open, sq_close, cu_open, cu_close, has_comment = state
    sq = 0
    cu = 0
    for _ in range(sq_open):
        sq += 1
    for _ in range(sq_close):
        sq -= 1
        if sq < 0 and fault != "ignore-neg-bracket":
            return "invalid_toml"
    for _ in range(cu_open):
        cu += 1
    for _ in range(cu_close):
        cu -= 1
        if cu < 0 and fault != "ignore-neg-bracket":
            return "invalid_toml"
    if sq != 0 or cu != 0:
        return "invalid_toml"
    return "ok"


TC_VB_FAULTS = ("ignore-neg-bracket",)
TC_VB_ITEMS = [
    (f"so{so}-sc{sc}-co{co}-cc{cc}-h{int(hc)}", (so, sc, co, cc, hc))
    for so, sc in ((0, 1), (1, 2), (0, 0), (1, 1))
    for co, cc in ((0, 1), (1, 2), (0, 0), (1, 1))
    for hc in (False, True)
    if (sc > so or cc > co) and (so <= sc or co <= cc)
]

matrix(TOML_CONFIG_TS, "m136_tc_bracket_balance_underflow", (
    'if (ch === "[") squareDepth += 1;',
    'else if (ch === "]") {',
    'if (squareDepth < 0) throw new ConfigWriteError("invalid_toml");',
    'else if (ch === "{") curlyDepth += 1;',
    'else if (ch === "}") {',
    'if (curlyDepth < 0) throw new ConfigWriteError("invalid_toml");',
), observable_rows(computed_rows(TC_VB_ITEMS, _tc_value_bracket_matrix_model), _tc_value_bracket_matrix_model, TC_VB_FAULTS),
    _tc_value_bracket_matrix_model, TC_VB_FAULTS, gap=800)


def _yc_upsert_branch_matrix_model(state, fault):
    valid_root, valid_server, valid_fields, is_empty, has_top, marked_count, found_count, has_root_range = state
    if not valid_root:
        return "invalid_root_key"
    if not valid_server:
        return "invalid_server_name"
    if not valid_fields and fault != "yc-skip-field-check":
        return "yaml_field_injection"
    if is_empty:
        return "root_block"
    if has_top:
        if marked_count > 1:
            return "duplicate_yaml_key"
        if marked_count == 1:
            return "replace_marked"
        if found_count > 1:
            return "duplicate_yaml_key"
        if found_count == 1:
            return "replace_found"
        if has_root_range and fault != "ignore-root-range":
            return "insert_in_root_range"
        return "insert_at_top_end"
    return "append_root_block"


YC_UB_FAULTS = ("yc-skip-field-check", "ignore-root-range")
YC_UB_ITEMS = [
    (f"vf{int(vf)}-ht{int(ht)}-mc{mc}-fc{fc}-rr{int(rr)}", (True, True, vf, False, ht, mc, fc, rr))
    for vf in (False, True)
    for ht in (False, True)
    for mc in (0, 1)
    for fc in (0, 1)
    for rr in (False, True)
    if (not vf and mc == 0 and fc == 0) or (vf and ht and mc == 0 and fc == 0 and rr)
]

matrix(YAML_CONFIG_TS, "m136_yc_upsert_branch_and_root_range", (
    "export function upsertYamlServer(",
    "validateFields(fields);",
    'const marked = markedRanges(lines, "server", serverName, "duplicate_yaml_key");',
    'const rootRanges = markedRanges(lines, "root", rootKey, "ambiguous_managed_markers");',
    "const insertLine = rootRanges.length ? rootRanges[0].end : top.end;",
), observable_rows(computed_rows(YC_UB_ITEMS, _yc_upsert_branch_matrix_model), _yc_upsert_branch_matrix_model, YC_UB_FAULTS),
    _yc_upsert_branch_matrix_model, YC_UB_FAULTS, gap=2500)


def _yc_top_level_and_find_matrix_model(state, fault):
    root_count, saw_child, child_indent, server_count, key_matches = state
    if root_count > 1 and fault != "allow-dup-root":
        return "duplicate_yaml_key"
    if root_count == 0:
        return "none"
    eff_indent = child_indent if saw_child else 2
    if server_count > 1:
        return "duplicate_yaml_key"
    if server_count == 1 and key_matches:
        return f"found_indent_{eff_indent}"
    return f"empty_indent_{eff_indent}"


YC_TF_FAULTS = ("allow-dup-root",)
YC_TF_ITEMS = [
    (f"rc{rc}-sc{int(sc)}-ci{ci}-sv{sv}-km{int(km)}", (rc, sc, ci, sv, km))
    for rc in (2, 3)
    for sc in (False, True)
    for ci in (2, 4)
    for sv in (0, 1)
    for km in (False, True)
    if sc or ci == 2
]

matrix(YAML_CONFIG_TS, "m136_yc_top_level_duplicate_root", (
    "function topLevel(lines: Line[], rootKey: string):",
    'if (roots.length > 1) throw new ConfigWriteError("duplicate_yaml_key");',
    "if (roots.length === 0) return null;",
    "function findServer(",
    'if (found.length > 1) throw new ConfigWriteError("duplicate_yaml_key");',
), observable_rows(computed_rows(YC_TF_ITEMS, _yc_top_level_and_find_matrix_model), _yc_top_level_and_find_matrix_model, YC_TF_FAULTS),
    _yc_top_level_and_find_matrix_model, YC_TF_FAULTS, gap=2000)


def _as_gmail_full_matrix_model(state, fault):
    to_n, cc_n, bcc_n, subj_len, body_len, acct_kind = state
    if to_n < 1 or to_n > 20:
        return "to_count"
    if cc_n > 20:
        return "cc_count"
    if bcc_n > 20:
        return "bcc_count"
    if subj_len < 1 or (subj_len > 200 if fault != "subj-max-201" else subj_len > 201):
        return "subject_length"
    if body_len < 1:
        return "body_empty"
    if body_len > (32 * 1024):
        return "body_too_large"
    if acct_kind in ("dot", "ddot", "bad_char"):
        if fault == "allow-bad-acct" and acct_kind == "bad_char":
            return "ok"
        return "account_invalid"
    return "ok"


AS_GF_FAULTS = ("subj-max-201", "allow-bad-acct")
AS_GF_ITEMS = [
    (f"to{tn}-cc{cn}-bc{bn}-s{sl}-b{bl}-{ak}", (tn, cn, bn, sl, bl, ak))
    for tn in (1, 20)
    for cn in (0, 20)
    for bn in (0,)
    for sl in (1, 200, 201)
    for bl in (1, 32 * 1024)
    for ak in ("none", "valid", "bad_char")
    if sl == 201 or ak == "bad_char"
]

matrix(ACTION_SCHEMAS_TS, "m136_as_gmail_length_and_account_matrix", (
    'if (typeof record.subject !== "string" || record.subject.length < 1 || record.subject.length > 200)',
    'if (typeof record.body !== "string" || record.body.length < 1) return fail("body_empty");',
    'if (typeof record.account !== "string" || !ACCOUNT_RE.test(record.account)) {',
    'return fail("account_invalid");',
), observable_rows(computed_rows(AS_GF_ITEMS, _as_gmail_full_matrix_model), _as_gmail_full_matrix_model, AS_GF_FAULTS),
    _as_gmail_full_matrix_model, AS_GF_FAULTS, gap=1200)


def _as_email_matrix_model(state, fault):
    local_len, has_lead, has_trail, has_ddot, tld_len = state
    if local_len < 1 or local_len > 64:
        return False
    if tld_len < (1 if fault == "allow-tld-1" else 2) or tld_len > 63:
        return False
    if has_lead or has_trail or (has_ddot and fault != "em-allow-ddot"):
        return False
    return True


AS_EMX_FAULTS = ("allow-tld-1", "em-allow-ddot")
AS_EMX_ITEMS = [
    (f"l{ll}-ld{int(ld)}-td{int(td)}-dd{int(dd)}-t{tl}", (ll, ld, td, dd, tl))
    for ll in (1, 32, 64)
    for ld in (False,)
    for td in (False,)
    for dd in (False, True)
    for tl in (1, 2, 63)
    if tl == 1 or dd
]

matrix(ACTION_SCHEMAS_TS, "m136_as_email_tld_and_local_matrix", (
    "const EMAIL_RE =",
    "[A-Za-z]{2,63}$/;",
    'return !local.startsWith(".") && !local.endsWith(".") && !local.includes("..");',
), observable_rows(computed_rows(AS_EMX_ITEMS, _as_email_matrix_model), _as_email_matrix_model, AS_EMX_FAULTS),
    _as_email_matrix_model, AS_EMX_FAULTS, gap=1500)


def _gs_status_outcome_matrix_model(state, fault):
    status, did_refresh, refresh_ok, second_status, has_id = state
    if status == 401:
        if did_refresh:
            return "failed_auth"
        if not refresh_ok:
            return "failed_auth"
        status = second_status
        if status == 401:
            return "failed_auth"
    if 200 <= status < 300:
        if not has_id and fault != "allow-empty-msgid":
            return "uncertain_missing_id"
        return "executed"
    if status in (400, 401, 403):
        if fault == "403-as-uncertain" and status == 403:
            return "uncertain_403"
        return "failed"
    return "uncertain"


GS_SO_FAULTS = ("allow-empty-msgid", "403-as-uncertain")
GS_SO_ITEMS = [
    (f"s{st}-dr{int(dr)}-ro{int(ro)}-ss{ss}-id{int(hid)}", (st, dr, ro, ss, hid))
    for st in (200, 201, 401, 403, 500)
    for dr in (False, True)
    for ro in (False, True)
    for ss in (200, 403)
    for hid in (False, True)
    if (st in (200, 201) and not hid and not dr and ro and ss == 200)
    or (st == 403 and not dr and not ro and ss == 200 and hid)
    or (st == 401 and not dr and ro and ss in (200, 403) and not hid)
    or (st == 401 and not dr and ro and ss == 403 and hid)
]

matrix(GMAIL_SEND_TS, "m136_gs_http_status_and_msgid_matrix", (
    "if (res.status >= 200 && res.status < 300) {",
    'const messageId = typeof data?.id === "string" && /^[\\x21-\\x7E]{1,256}$/.test(data.id) ? data.id : null;',
    'if (!messageId) return uncertain("missing_message_id");',
    'return { status: "executed", external_id: messageId, summary: "sent" };',
    "if (res.status === 400 || res.status === 401 || res.status === 403) {",
), observable_rows(computed_rows(GS_SO_ITEMS, _gs_status_outcome_matrix_model), _gs_status_outcome_matrix_model, GS_SO_FAULTS),
    _gs_status_outcome_matrix_model, GS_SO_FAULTS, gap=1200)


def _gs_body_wrap_matrix_model(state, fault):
    raw_len, has_unicode = state
    # base64 length = 4 * ceil(raw_len / 3)
    b64_len = 4 * ((raw_len + 2) // 3)
    step = 78 if fault == "wrap-78" else 76
    line_count = max(1, (b64_len + step - 1) // step) if b64_len > 0 else 0
    rfc2047 = True if (has_unicode or fault != "skip-rfc2047-ascii") else False
    return (line_count, rfc2047)


GS_BW_FAULTS = ("wrap-78", "skip-rfc2047-ascii")
GS_BW_ITEMS = [
    (f"len{rl}-u{int(u)}", (rl, u))
    for rl in (1, 10, 57, 58, 114, 115, 200, 300, 500)
    for u in (False, True)
]

matrix(GMAIL_SEND_TS, "m136_gs_encode_subject_and_body_wrap", (
    "function encodeSubject(subject: string): string {",
    "return `=?UTF-8?B?${Buffer.from(subject, \"utf8\").toString(\"base64\")}?=`;",
    "function encodeBodyBase64(body: string): string {",
    "for (let i = 0; i < b64.length; i += 76) lines.push(b64.slice(i, i + 76));",
    'return lines.join("\\r\\n");',
), observable_rows(computed_rows(GS_BW_ITEMS, _gs_body_wrap_matrix_model), _gs_body_wrap_matrix_model, GS_BW_FAULTS),
    _gs_body_wrap_matrix_model, GS_BW_FAULTS, gap=800)


def _rd_excerpt_max_clamp_matrix_model(state, fault):
    kind, max_val, has_ctrl, has_cf, has_email = state
    if kind == "empty":
        return ""
    if not (isinstance(max_val, (int, float)) and math.isfinite(max_val)):
        m = 10 if fault == "nan-as-10" else 0
    else:
        m = max(0, math.floor(max_val))
    parts = []
    if has_ctrl:
        parts.append(" " if fault != "keep-ctrl" else "\x07")
    if has_cf:
        parts.append(" ")
    if has_email:
        parts.append("[EMAIL]")
    s = "".join(parts) or "hello world"
    if len(s) <= m:
        return s
    if m < 3:
        return s[:m]
    return s[:m - 3] + "..."


RD_MC_FAULTS = ("nan-as-10", "keep-ctrl")
RD_MC_ITEMS = [
    (f"{k}-m{mi}-c{int(c)}-f{int(f)}-e{int(e)}", (k, mv, c, f, e))
    for k in ("text",)
    for mi, mv in enumerate((float("nan"), -5, 0, 2, 3, 6, 12))
    for c in (False, True)
    for f in (False,)
    for e in (False, True)
    if (c and not e) or (not math.isfinite(mv) and not c and not e)
]

matrix(REDACT_TS, "m136_rd_excerpt_max_clamp_and_controls", (
    "function neutralizeControls(text: string): string {",
    "function neutralizeInvisibleUnicode(text: string): string {",
    "max = Number.isFinite(max) ? Math.max(0, Math.floor(max)) : 0;",
    "if (sanitized.length <= max) {",
    "if (max < 3) {",
), observable_rows(computed_rows(RD_MC_ITEMS, _rd_excerpt_max_clamp_matrix_model), _rd_excerpt_max_clamp_matrix_model, RD_MC_FAULTS),
    _rd_excerpt_max_clamp_matrix_model, RD_MC_FAULTS, gap=1200)


def _rd_auth_scheme_matrix_model(state, fault):
    scheme, tok = state
    line = f"authorization: {scheme} {tok}"
    if fault == "skip-auth-scheme":
        return line
    return _RD_AUTH_SCHEME.sub(r"\1[REDACTED]", line)


RD_AS_FAULTS = ("skip-auth-scheme",)
RD_AS_ITEMS = [
    (f"{sch}-{ti}", (sch, tok))
    for sch in ("Bearer", "Basic", "Token", "Digest", "bearer", "digest")
    for ti, tok in enumerate(("abc12345", "xyz987654321"))
]

matrix(REDACT_TS, "m136_rd_auth_scheme_assignment_matrix", (
    "const AUTH_SCHEME_ASSIGNMENT_REGEX =",
    '.replace(AUTH_SCHEME_ASSIGNMENT_REGEX, "$1[REDACTED]")',
), observable_rows(computed_rows(RD_AS_ITEMS, _rd_auth_scheme_matrix_model), _rd_auth_scheme_matrix_model, RD_AS_FAULTS),
    _rd_auth_scheme_matrix_model, RD_AS_FAULTS, gap=1000)


def _pd_detect_truth_table_model(state, fault):
    req_ev, has_bin, marker, has_cfg, has_probe, probe_ok = state
    if req_ev:
        det = bool((marker or has_cfg) and has_bin)
        if fault == "req-ev-or-bin":
            det = bool(marker or has_cfg or has_bin)
    else:
        det = bool(has_bin or marker or has_cfg)
    if marker:
        login = "likely-ready"
    elif det:
        login = "needs-login"
    else:
        login = "unknown"
    if has_bin and has_probe:
        ps = "passed" if (probe_ok or fault == "probe-always-pass") else "failed"
    else:
        ps = "unavailable"
    return (det, login, ps)


PD_TT_FAULTS = ("req-ev-or-bin", "probe-always-pass")
PD_TT_ITEMS = [
    (f"e{int(re_)}-b{int(b)}-m{int(m)}-c{int(c)}-p{int(p)}-o{int(o)}", (re_, b, m, c, p, o))
    for re_, b, m, c in product((False, True), repeat=4)
    for p, o in ((False, False), (True, False))
    if (re_ and not (b and (m or c)) and (b or m or c)) or (b and p and not o)
]

matrix(DETECT_TS, "m136_pd_detect_evidence_and_probe_matrix", (
    'probeState = probeOutput ? "passed" : "failed";',
    "const detected = spec.requiresEvidenceMarker ? Boolean((markerHit || hasConfig) && binaryPath) : Boolean(binaryPath || markerHit || hasConfig);",
    'loginState: markerHit ? "likely-ready" : detected ? "needs-login" : "unknown",',
), observable_rows(computed_rows(PD_TT_ITEMS, _pd_detect_truth_table_model), _pd_detect_truth_table_model, PD_TT_FAULTS),
    _pd_detect_truth_table_model, PD_TT_FAULTS, gap=800)


def _pd_platform_path_matrix_model(state, fault):
    platform, rel_kind, ctrl_home = state
    if ctrl_home and fault != "ignore-ctrl-home":
        return "unsafe_config_path"
    if rel_kind in ("empty", "dot", "escape", "sibling"):
        return "unsafe_config_path"
    if platform == "win32" and fault == "posix-only-win":
        return "posix_ops"
    return f"{platform}_ok"


PD_PP_FAULTS = ("ignore-ctrl-home", "posix-only-win")
PD_PP_ITEMS = [
    (f"{pl}-{rk}-ch{int(ch)}", (pl, rk, ch))
    for pl in ("posix", "win32")
    for rk in ("empty", "dot", "escape", "sibling", "valid")
    for ch in (False, True)
    if ch or (pl == "win32" and rk == "valid")
]

matrix(DETECT_TS, "m136_pd_platform_sep_and_home_ctrl", (
    'const ops = platform === "win32" ? path.win32 : path.posix;',
    "const home = ops.resolve(homeDir);",
    "const resolved = ops.resolve(home, rel);",
    "const prefix = home.endsWith(ops.sep) ? home : home + ops.sep;",
    'if (resolved === home || !resolved.startsWith(prefix)) throw new Error("unsafe_config_path");',
), observable_rows(computed_rows(PD_PP_ITEMS, _pd_platform_path_matrix_model), _pd_platform_path_matrix_model, PD_PP_FAULTS),
    _pd_platform_path_matrix_model, PD_PP_FAULTS, gap=800)


def _at_validate_regular_full_model(state, fault):
    is_symlink, is_file, nlink, size = state
    if is_symlink and fault != "vr-allow-symlink":
        return "config_symlink_rejected"
    if not is_file:
        return "config_not_regular_file"
    if nlink != 1 and fault != "vr-allow-hardlink":
        return "config_hardlink_rejected"
    if size > MAX_CONFIG_BYTES and fault != "vr-allow-oversize":
        return "config_too_large"
    return "ok"


AT_VRF_FAULTS = ("vr-allow-symlink", "vr-allow-hardlink", "vr-allow-oversize")
AT_VRF_ITEMS = [
    (f"s{int(sy)}-f{int(fi)}-n{nl}-z{zi}", (sy, fi, nl, sz))
    for sy in (False, True)
    for fi in (False, True)
    for nl in (0, 1, 2)
    for zi, sz in enumerate((0, MAX_CONFIG_BYTES, MAX_CONFIG_BYTES + 1))
    if (sy and fi and nl == 1 and sz == 0)
    or (not sy and fi and nl in (0, 2))
    or (not sy and fi and nl == 1 and sz == MAX_CONFIG_BYTES + 1)
]

matrix(ATOMIC_TS, "m136_at_validate_regular_full_matrix", (
    "async function validateRegular(file: string):",
    'if (st.isSymbolicLink()) throw new ConfigWriteError("config_symlink_rejected");',
    'if (!st.isFile()) throw new ConfigWriteError("config_not_regular_file");',
    'if (st.nlink !== 1) throw new ConfigWriteError("config_hardlink_rejected");',
    'if (st.size > MAX_CONFIG_BYTES) throw new ConfigWriteError("config_too_large");',
), observable_rows(computed_rows(AT_VRF_ITEMS, _at_validate_regular_full_model), _at_validate_regular_full_model, AT_VRF_FAULTS),
    _at_validate_regular_full_model, AT_VRF_FAULTS, gap=800)


def _jc_object_state_matrix_model(state, fault):
    is_empty, has_comma, next_is_close, is_dup_key, after_colon_ok = state
    if is_empty:
        return "ok"
    if is_dup_key and fault != "obj-allow-dup":
        return "invalid_json"
    if not after_colon_ok:
        return "invalid_json"
    if has_comma and next_is_close and fault == "obj-reject-trailing":
        return "invalid_json"
    if not has_comma and not next_is_close:
        return "invalid_json"
    return "ok"


JC_OS_FAULTS = ("obj-allow-dup", "obj-reject-trailing")
JC_OS_ITEMS = [
    (f"e{int(e)}-c{int(c)}-nc{int(nc)}-d{int(d)}-a{int(a)}", (e, c, nc, d, a))
    for e in (False,)
    for c in (False, True)
    for nc in (False, True)
    for d in (False, True)
    for a in (True,)
    if d or (c and nc)
]

matrix(JSON_CONFIG_TS, "m136_jc_object_trailing_and_dup_matrix", (
    "object(depth: number): ObjectNode {",
    "if (keys.has(key.value)) this.fail();",
    'if (this.text[this.pos] === ",") {',
    'if (this.text[this.pos] === "}") {',
), observable_rows(computed_rows(JC_OS_ITEMS, _jc_object_state_matrix_model), _jc_object_state_matrix_model, JC_OS_FAULTS),
    _jc_object_state_matrix_model, JC_OS_FAULTS, gap=1200)


def _tc_header_prior_matrix_model(state, fault):
    prior, is_array, has_dup_key = state
    if is_array:
        if prior == "table" and fault != "tc-allow-arr-on-tbl":
            return "duplicate_toml_table"
    else:
        if prior is not None and fault != "tc-allow-dup-tbl":
            return "duplicate_toml_table"
    if has_dup_key:
        return "duplicate_toml_key"
    return "array" if is_array else "table"


TC_HP_FAULTS = ("tc-allow-arr-on-tbl", "tc-allow-dup-tbl")
TC_HP_ITEMS = [
    (f"p{p or 'none'}-a{int(a)}-d{int(d)}", (p, a, d))
    for p in (None, "table", "array")
    for a in (False, True)
    for d in (False, True)
]

matrix(TOML_CONFIG_TS, "m136_tc_header_prior_transition_matrix", (
    "const prior = tables.get(header.name);",
    "if (header.array) {",
    'if (prior === "table") throw new ConfigWriteError("duplicate_toml_table");',
    'if (prior) throw new ConfigWriteError("duplicate_toml_table");',
), observable_rows(computed_rows(TC_HP_ITEMS, _tc_header_prior_matrix_model), _tc_header_prior_matrix_model, TC_HP_FAULTS),
    _tc_header_prior_matrix_model, TC_HP_FAULTS, gap=800)


def _yc_seq_frame_matrix_model(state, fault):
    parent_indent, seq_indent, has_dash_space, has_key, key_eq_existing = state
    content_indent = (seq_indent + 1) if has_dash_space else (seq_indent + 2)
    if fault == "seq-always-plus-1":
        content_indent = seq_indent + 1
    pops = 1 if parent_indent >= seq_indent else 0
    if has_key and key_eq_existing and fault != "seq-skip-key-seed":
        return (content_indent, pops, "dup_possible")
    return (content_indent, pops, "seeded" if has_key else "empty")


YC_SF_FAULTS = ("seq-always-plus-1", "seq-skip-key-seed")
YC_SF_ITEMS = [
    (f"pi{pi}-si{si}-ds{int(ds)}-hk{int(hk)}-ke{int(ke)}", (pi, si, ds, hk, ke))
    for pi in (0, 2)
    for si in (0, 2)
    for ds in (False, True)
    for hk in (False, True)
    for ke in (False, True)
    if (not ds) or (hk and ke)
]

matrix(YAML_CONFIG_TS, "m136_yc_sequence_content_indent_matrix", (
    "function sequenceInfo(line: Line):",
    'if (afterDash && !/^[ \\t]/.test(afterDash)) return { key: null, contentIndent: line.indent + 2 };',
    "const frame = { indent: sequence?.contentIndent ?? line.indent + 2, keys: new Set<string>() };",
    "if (sequence?.key) frame.keys.add(sequence.key);",
), observable_rows(computed_rows(YC_SF_ITEMS, _yc_seq_frame_matrix_model), _yc_seq_frame_matrix_model, YC_SF_FAULTS),
    _yc_seq_frame_matrix_model, YC_SF_FAULTS, gap=3500)


def _gs_401_retry_matrix_model(state, fault):
    did_refresh, refresh_ok, second_status, has_cc, has_bcc, req_ok = state
    if did_refresh:
        res = "auth_after_refresh" if fault != "allow-double-refresh" else ("sent" if refresh_ok and second_status == 200 else "auth_fail")
    elif not refresh_ok:
        res = "refresh_failed"
    elif second_status == 401:
        res = "second_401"
    elif second_status == 200:
        res = "sent"
    else:
        res = "uncertain"
    extra_hdrs = (int(has_cc) + int(has_bcc) + int(req_ok))
    return (res, extra_hdrs)


GS_401_FAULTS = ("allow-double-refresh",)
GS_401_ITEMS = [
    (f"dr{int(dr)}-ro{int(ro)}-ss{ss}-c{int(c)}-b{int(b)}-r{int(r)}", (dr, ro, ss, c, b, r))
    for dr in (True,)
    for ro in (True,)
    for ss in (200,)
    for c in (False, True)
    for b in (False, True)
    for r in (False, True)
]

matrix(GMAIL_SEND_TS, "m136_gs_401_no_double_refresh_matrix", (
    "if (res.status === 401) {",
    'if (didRefresh) return failed("auth_required");',
    "const refreshed = await this.refreshAccessToken(creds);",
    'if (!refreshed) return failed("auth_required");',
    "res = await this.postSend(raw, token);",
    'if (res.status === 401) {',
), observable_rows(computed_rows(GS_401_ITEMS, _gs_401_retry_matrix_model), _gs_401_retry_matrix_model, GS_401_FAULTS),
    _gs_401_retry_matrix_model, GS_401_FAULTS, gap=800)


def _as_cc_bcc_matrix_model(state, fault):
    to_kind, cc_kind, bcc_kind = state
    if to_kind == "missing":
        return "to_not_list"
    if to_kind == "empty":
        return "to_count"
    if to_kind == "bad_email":
        return "to_invalid_email"
    if cc_kind == "bad_type":
        return "cc_not_list"
    if cc_kind == "over":
        return "cc_count"
    if cc_kind == "bad_email":
        return "cc_invalid_email"
    if bcc_kind == "bad_type":
        return "bcc_not_list"
    if bcc_kind == "over":
        return "bcc_count"
    if bcc_kind == "bad_email" and fault != "skip-bcc-email-check":
        return "bcc_invalid_email"
    return "ok"


AS_CB_FAULTS = ("skip-bcc-email-check",)
AS_CB_ITEMS = [
    (f"t-{tk}-c-{ck}-b-{bk}", (tk, ck, bk))
    for tk in ("ok",)
    for ck in ("none", "empty", "ok")
    for bk in ("bad_email",)
]

matrix(ACTION_SCHEMAS_TS, "m136_as_cc_bcc_recipient_validation", (
    'const to = checkEmailList(record.to, "to", 1);',
    "if (record.cc !== undefined) {",
    'const cc = checkEmailList(record.cc, "cc", 0);',
    "if (record.bcc !== undefined) {",
    'const bcc = checkEmailList(record.bcc, "bcc", 0);',
), observable_rows(computed_rows(AS_CB_ITEMS, _as_cc_bcc_matrix_model), _as_cc_bcc_matrix_model, AS_CB_FAULTS),
    _as_cc_bcc_matrix_model, AS_CB_FAULTS, gap=800)


def _gs_access_token_full_matrix_model(state, fault):
    has_direct, expired, has_refresh, has_cid, has_sec, refresh_ok = state
    can_ref = has_refresh and has_cid and has_sec
    if has_direct and not expired:
        return ("direct", False)
    if can_ref and refresh_ok:
        return ("refreshed", True)
    if has_direct and not can_ref and fault != "drop-direct-no-refresh":
        return ("direct_fallback", False)
    return ("none", False)


GS_ATF_FAULTS = ("drop-direct-no-refresh",)
GS_ATF_ITEMS = [
    (f"d{int(d)}-e{int(e)}-r{int(r)}-c{int(c)}-s{int(s)}-o{int(o)}", (d, e, r, c, s, o))
    for d in (True,)
    for e in (True,)
    for r in (False, True)
    for c in (False, True)
    for s in (False, True)
    for o in (False, True)
    if not (r and c and s)
]

matrix(GMAIL_SEND_TS, "m136_gs_access_token_no_refresh_fallback", (
    "private async accessToken(creds: GmailCredentials):",
    "if (directToken && !this.tokenExpired(creds, Date.now())) {",
    "if (refreshed) return { token: refreshed, refreshed: true };",
    "return directToken && !this.canRefresh(creds)",
), observable_rows(computed_rows(GS_ATF_ITEMS, _gs_access_token_full_matrix_model), _gs_access_token_full_matrix_model, GS_ATF_FAULTS),
    _gs_access_token_full_matrix_model, GS_ATF_FAULTS, gap=800)


def _pd_login_state_full_model(state, fault):
    req_ev, has_bin, marker_hit, has_cfg = state
    det = bool((marker_hit or has_cfg) and has_bin) if req_ev else bool(has_bin or marker_hit or has_cfg)
    if marker_hit and fault != "ignore-marker-ready":
        login = "likely-ready"
    elif det:
        login = "needs-login"
    else:
        login = "unknown"
    return (det, login)


PD_LS_FAULTS = ("ignore-marker-ready",)
PD_LS_ITEMS = [
    (f"e{int(re_)}-b{int(b)}-m{int(m)}-c{int(c)}", (re_, b, m, c))
    for re_, b, m, c in product((False, True), repeat=4)
]

matrix(DETECT_TS, "m136_pd_login_state_priority_matrix", (
    "const detected = spec.requiresEvidenceMarker ? Boolean((markerHit || hasConfig) && binaryPath) : Boolean(binaryPath || markerHit || hasConfig);",
    'loginState: markerHit ? "likely-ready" : detected ? "needs-login" : "unknown",',
), observable_rows(computed_rows(PD_LS_ITEMS, _pd_login_state_full_model), _pd_login_state_full_model, PD_LS_FAULTS),
    _pd_login_state_full_model, PD_LS_FAULTS, gap=800)


def _rd_redaction_idempotence_model(state, fault):
    kind, sample = state
    once = _rd_redact_raw(sample, None)
    twice = _rd_redact_raw(once, None)
    if fault == "break-idempotence":
        twice = once + "[REDACTED]"
    return (_rd_redact_summary(once), once == twice)


RD_ID_FAULTS = ("break-idempotence",)
RD_ID_ITEMS = [
    ("pem", ("pem", _PEM_OPEN + _PEM_LABEL + "\nabc\n" + _PEM_CLOSE + _PEM_LABEL)),
    ("sk", ("sk", "sk-" + "1234567890abcdef")),
    ("gh", ("gh", "ghp_" + "1234567890abcdef")),
    ("url", ("url", "https://user:pass@host/path")),
    ("assign", ("assign", "token=supersecret123")),
    ("jwt", ("jwt", "eyJ" + "hbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTYifQ.sig1234567890")),
    ("hex", ("hex", "0x" + "ab" * 32)),
    ("aws", ("aws", "AKIA" + "IOSFODNN7EXAMPLE")),
    ("clean", ("clean", "plain room message")),
    ("empty", ("empty", "")),
]

matrix(REDACT_TS, "m136_rd_redact_secrets_idempotence", (
    "export function redactSecrets(text: string): string {",
    'if (!text) return "";',
    '.replace(SECRET_ASSIGNMENT_REGEX, "$1[REDACTED]");',
), observable_rows(computed_rows(RD_ID_ITEMS, _rd_redaction_idempotence_model), _rd_redaction_idempotence_model, RD_ID_FAULTS),
    _rd_redaction_idempotence_model, RD_ID_FAULTS, gap=800)


def _at_assert_no_symlink_depth_matrix_model(state, fault):
    a1, a2, a3 = state
    for idx, st in enumerate((a1, a2, a3)):
        if st == "symlink":
            if fault == "skip-third-ancestor" and idx == 2:
                continue
            return f"symlink_{idx}"
        if st == "file":
            return f"file_{idx}"
        if st == "enoent":
            return "ok"
    return "ok"


AT_SD_FAULTS = ("skip-third-ancestor",)
AT_SD_ITEMS = [
    (f"{a1[0]}{a2[0]}{a3[0]}-{i}", (a1, a2, a3))
    for i, (a1, a2, a3) in enumerate(
        (x, y, "symlink")
        for x in ("dir",)
        for y in ("dir", "symlink", "file", "enoent")
    )
]

matrix(ATOMIC_TS, "m136_at_ancestor_depth_symlink_guard", (
    "for (const part of rel.split(path.sep).slice(0, -1)) {",
    'if (st.isSymbolicLink()) throw new ConfigWriteError("config_symlink_rejected");',
    'if (!st.isDirectory()) throw new ConfigWriteError("config_parent_invalid");',
    'if (err?.code === "ENOENT") return;',
), observable_rows(computed_rows(AT_SD_ITEMS, _at_assert_no_symlink_depth_matrix_model), _at_assert_no_symlink_depth_matrix_model, AT_SD_FAULTS),
    _at_assert_no_symlink_depth_matrix_model, AT_SD_FAULTS, gap=800)


def _yc_marker_validate_full_model(state, fault):
    events = state
    stack = []
    for ev in events:
        if ev == "malformed":
            return "ambiguous_managed_markers"
        fam, phase, name = ev
        if phase == "begin":
            stack.append((fam, name))
        else:
            if not stack:
                return "ambiguous_managed_markers"
            of, on = stack.pop()
            if of != fam or (on != name and fault != "yc-ignore-name"):
                return "ambiguous_managed_markers"
    if stack and fault != "yc-allow-unclosed":
        return "ambiguous_managed_markers"
    return "ok"


YC_MV_FAULTS = ("yc-ignore-name", "yc-allow-unclosed")
YC_MV_ITEMS = [
    ("unclosed-root", ((("root", "begin", "mcp"),),)),
    ("unclosed-server", ((("server", "begin", "s1"),),)),
    ("nested-unclosed", ((("root", "begin", "mcp"), ("server", "begin", "s1"), ("server", "end", "s1")),)),
    ("wrong-name-server", ((("server", "begin", "s1"), ("server", "end", "s2")),)),
    ("wrong-name-root", ((("root", "begin", "r1"), ("root", "end", "r2")),)),
    ("valid-nested-2", ((("root", "begin", "mcp"), ("server", "begin", "a"), ("server", "end", "a"), ("server", "begin", "b"), ("server", "end", "b"), ("root", "end", "mcp")),)),
]
YC_MV_ITEMS = [(n, evs[0]) for n, evs in YC_MV_ITEMS]

matrix(YAML_CONFIG_TS, "m136_yc_marker_stack_unclosed_and_name", (
    "function validateMarkers(lines: readonly Line[]): void {",
    "if (marker.phase === \"begin\") {",
    "stack.push(marker);",
    "if (!open || open.family !== marker.family || open.name !== marker.name)",
    'if (stack.length) throw new ConfigWriteError("ambiguous_managed_markers");',
), observable_rows(computed_rows(YC_MV_ITEMS, _yc_marker_validate_full_model), _yc_marker_validate_full_model, YC_MV_FAULTS),
    _yc_marker_validate_full_model, YC_MV_FAULTS, gap=800)


def _tc_crlf_and_eof_matrix_model(state, fault):
    text_kind, has_nl, has_crlf = state
    if text_kind == "empty":
        return ("ok", "\n")
    if not has_nl and fault != "tc-skip-final-nl":
        return ("toml_missing_final_newline", None)
    return ("ok", "\r\n" if has_crlf else "\n")


TC_CE_FAULTS = ("tc-skip-final-nl",)
TC_CE_ITEMS = [
    (f"{tk}-nl{int(nl)}-cr{int(cr)}", (tk, nl, cr))
    for tk in ("nonempty",)
    for nl in (False,)
    for cr in (False, True)
]

matrix(TOML_CONFIG_TS, "m136_tc_final_newline_and_eol_detect", (
    'if (text.length > 0 && !text.endsWith("\\n") && !text.endsWith("\\r")) throw new ConfigWriteError("toml_missing_final_newline");',
    'function eolOf(text: string): string { return text.includes("\\r\\n") ? "\\r\\n" : "\\n"; }',
), observable_rows(computed_rows(TC_CE_ITEMS, _tc_crlf_and_eof_matrix_model), _tc_crlf_and_eof_matrix_model, TC_CE_FAULTS),
    _tc_crlf_and_eof_matrix_model, TC_CE_FAULTS, gap=2500)


def _gs_token_expired_matrix_model(state, fault):
    exp_kind, delta_ms = state
    if exp_kind == "missing":
        return False
    if exp_kind == "invalid_iso":
        return True if fault == "invalid-iso-expired" else False
    buf = 0 if fault == "zero-skew-buffer" else 30_000
    return delta_ms <= buf


GS_TE_FAULTS = ("invalid-iso-expired", "zero-skew-buffer")
GS_TE_ITEMS = [
    ("missing", ("missing", 0)),
    ("invalid-iso", ("invalid_iso", 0)),
    ("num-neg", ("number", -1000)),
    ("num-zero", ("number", 0)),
    ("num-15k", ("number", 15_000)),
    ("num-30k", ("number", 30_000)),
    ("num-30k1", ("number", 30_001)),
    ("iso-10k", ("iso", 10_000)),
    ("iso-30k", ("iso", 30_000)),
    ("iso-60k", ("iso", 60_000)),
    ("iso-1", ("iso", 1)),
    ("num-29999", ("number", 29_999)),
]

matrix(GMAIL_SEND_TS, "m136_gs_token_expired_skew_matrix", (
    "private tokenExpired(creds: GmailCredentials, now: number): boolean {",
    "if (creds.expires_at === undefined) return false;",
    'typeof creds.expires_at === "number" ? creds.expires_at : Date.parse(creds.expires_at);',
    "return Number.isFinite(ms) && ms <= now + 30_000;",
), observable_rows(computed_rows(GS_TE_ITEMS, _gs_token_expired_matrix_model), _gs_token_expired_matrix_model, GS_TE_FAULTS),
    _gs_token_expired_matrix_model, GS_TE_FAULTS, gap=800)


def _jc_managed_safe_catch_model(state, fault):
    parse_ok, path_ok, child_is_obj, has_parlor_prefix = state
    if not parse_ok:
        return "throw" if fault == "throw-on-invalid-json" else False
    if not path_ok or not child_is_obj:
        return False
    return has_parlor_prefix


JC_MS_FAULTS = ("throw-on-invalid-json",)
JC_MS_ITEMS = [
    (f"p{int(po)}-pa{int(pa)}-c{int(ci)}-m{int(hp)}", (po, pa, ci, hp))
    for po in (False,)
    for pa in (False, True)
    for ci in (False, True)
    for hp in (False, True)
]

matrix(JSON_CONFIG_TS, "m136_jc_has_managed_fail_closed", (
    "export function jsonHasManagedServer(current: string | null, serverPath: readonly string[]): boolean {",
    "try {",
    'return obj.properties.some((p) => p.key.startsWith("parlor-"));',
    "} catch { return false; }",
), observable_rows(computed_rows(JC_MS_ITEMS, _jc_managed_safe_catch_model), _jc_managed_safe_catch_model, JC_MS_FAULTS),
    _jc_managed_safe_catch_model, JC_MS_FAULTS, gap=800)


def run_checks(*, mutate: bool = False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
