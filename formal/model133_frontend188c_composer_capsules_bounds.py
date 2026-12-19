"""Bounded Wave 188C composer capsules, encrypted attachment strip and mobile ergonomics (model133).

Anchors only already-merged production files on main (745039f), Wave 188C:
- frontend/src/lib/domain/composerCapsules.ts
- frontend/src/components/room/Composer.tsx
- frontend/src/components/room/Composer.css
- frontend/src/components/room/RoomPaper.css

All family IDs use the unique prefix ``m133_`` to avoid collisions.
Deliberately excludes all in-flight PR files (#566/#568/#569/#571/#572).
"""

from collections import defaultdict
import math
import re

from model126_backend178b_delivery_routine_share_bounds import register_matrix

MODEL = "wave196a-frontend188c-composer-capsules-bounds"
SOURCE_ANCHORS = defaultdict(list)
CHECKS = []

CAPSULES_TS = "frontend/src/lib/domain/composerCapsules.ts"
COMPOSER_TSX = "frontend/src/components/room/Composer.tsx"
COMPOSER_CSS = "frontend/src/components/room/Composer.css"
ROOM_PAPER_CSS = "frontend/src/components/room/RoomPaper.css"

_CONTROL_OR_BIDI_RE = re.compile(r"[\u0000-\u001f\u007f-\u009f\u202a-\u202e\u2066-\u2069]")
_JARGON_RE = re.compile(
    r"\b(?:AES|XMTP|vault|blob|payload|MIME|token|RPC|WebSocket|ciphertext|envelope|hash|SDK|API|CLI|JSON|chunk|chunks)\b",
    re.IGNORECASE,
)
_SLASH_FOCUS_RE = re.compile(r"(?:^|\n)/[^\s/]*$")

IMAGE_EXTS = ("png", "jpg", "jpeg", "gif", "webp", "svg", "avif", "bmp", "ico", "heic")
CODE_EXTS = (
    "diff", "patch", "ts", "tsx", "js", "jsx", "mjs", "cjs", "py", "go", "rs", "java",
    "kt", "swift", "c", "cc", "cpp", "h", "hpp", "css", "scss", "html", "sql", "sh", "yml", "yaml", "toml",
)
DOC_EXTS = ("pdf", "md", "markdown", "txt", "doc", "docx", "rtf", "xls", "xlsx", "csv", "ppt", "pptx")

EMPTY_NAME = "未命名文件"
PRIVACY_COPY = "文件会先在这台电脑上加锁，再发给房间里的人"
ATTACHMENT_STATUS_COPY = "已在这台设备加密 · 点击查看"
KIND_LABELS = {"image": "图片", "code": "改动", "document": "文档", "file": "文件"}


def matrix(path, family, fragments, rows, evaluate, faults, *, gap=900):
    register_matrix(CHECKS, SOURCE_ANCHORS, path, family, fragments, rows, evaluate, faults, gap=gap)


def observable_rows(rows, evaluate, faults):
    for name, state, expected in rows:
        if any(evaluate(state, fault) != expected for fault in faults):
            yield name, state, expected


def computed_rows(items, evaluate):
    for name, state in items:
        yield name, state, evaluate(state, None)


def _sanitize_name(raw, fallback=EMPTY_NAME):
    step1 = re.sub(r"[\t\n\r]+", " ", raw)
    step2 = _CONTROL_OR_BIDI_RE.sub("", step1)
    step3 = re.sub(r"\s+", " ", step2).strip()
    return step3 if step3 else fallback


def _file_ext(name):
    dot = name.rfind(".")
    if dot <= 0 or dot == len(name) - 1:
        return ""
    return name[dot + 1:].lower()


def _classify(file_name, mime_type=""):
    safe = _sanitize_name(file_name, "")
    ext = _file_ext(safe)
    if ext and ext in IMAGE_EXTS:
        return "image"
    if ext and ext in CODE_EXTS:
        return "code"
    if ext and ext in DOC_EXTS:
        return "document"
    norm = mime_type.strip().lower()
    if norm.startswith("image/"):
        return "image"
    if norm.startswith("text/"):
        return "document"
    if norm == "application/pdf":
        return "document"
    return "file"


def _safe_bytes(val):
    if not isinstance(val, (int, float)) or isinstance(val, bool):
        return 0
    if not math.isfinite(val) or val <= 0:
        return 0
    return math.floor(val)


# ==============================================================================
# 1. frontend/src/lib/domain/composerCapsules.ts
# ==============================================================================

def _sanitize_display_name_model(state, fault):
    raw, fallback = state
    s = raw if fault == "skip-tab-newline" else re.sub(r"[\t\n\r]+", " ", raw)
    if fault != "skip-ctrl-bidi":
        s = _CONTROL_OR_BIDI_RE.sub("", s)
    if fault != "skip-ws-collapse":
        s = re.sub(r"\s+", " ", s)
    if fault != "skip-trim":
        s = s.strip()
    if not s and fault != "skip-fallback":
        return fallback
    return s


SANITIZE_FAULTS = ("skip-tab-newline", "skip-ctrl-bidi", "skip-ws-collapse", "skip-trim", "skip-fallback")
SANITIZE_ITEMS = [
    ("empty", ("", EMPTY_NAME)),
    ("spaces-only", ("   ", EMPTY_NAME)),
    ("tabs-newlines", ("a\t\n\rb", EMPTY_NAME)),
    ("leading-trailing", ("  hello.png  ", EMPTY_NAME)),
    ("multi-space", ("my   report.pdf", EMPTY_NAME)),
    ("nul-char", ("foo\u0000bar.ts", EMPTY_NAME)),
    ("bel-char", ("doc\u0007.md", EMPTY_NAME)),
    ("esc-char", ("note\u001b.txt", EMPTY_NAME)),
    ("del-char", ("x\u007fy.go", EMPTY_NAME)),
    ("c1-ctrl", ("a\u0085b.csv", EMPTY_NAME)),
    ("c1-9f", ("a\u009fb.png", EMPTY_NAME)),
    ("bidi-lre", ("a\u202ab.pdf", EMPTY_NAME)),
    ("bidi-rlo", ("gpj.\u202efdp", EMPTY_NAME)),
    ("bidi-isolate-lri", ("x\u2066y.ts", EMPTY_NAME)),
    ("bidi-isolate-pdi", ("x\u2069y.ts", EMPTY_NAME)),
    ("only-bidi", ("\u202e\u2066\u2069", EMPTY_NAME)),
    ("only-ctrl", ("\u0000\u001f\u007f", "fallback")),
    ("only-tab-cr", ("\t\r\n", "自定义")),
    ("mixed-dirty", ("  a\t\u202e  b\n\u0008c  ", EMPTY_NAME)),
    ("custom-fallback", ("   \u0001  ", "成员")),
    ("zw-adjacent", (" file\u0090name.py ", EMPTY_NAME)),
    ("crlf-inside", ("top\r\nbottom.diff", EMPTY_NAME)),
    ("multi-tab", ("col1\t\tcol2.xlsx", EMPTY_NAME)),
    ("c1-80", ("p\u0080q.js", EMPTY_NAME)),
    ("bidi-rle", ("p\u202bq.rs", EMPTY_NAME)),
    ("bidi-pdf", ("p\u202cq.css", EMPTY_NAME)),
    ("bidi-lro", ("p\u202dq.sh", EMPTY_NAME)),
    ("bidi-rli", ("p\u2067q.toml", EMPTY_NAME)),
    ("bidi-fsi", ("p\u2068q.yaml", EMPTY_NAME)),
    ("empty-fallback", ("", "")),
]

matrix(CAPSULES_TS, "m133_capsules_sanitize_display_name", (
    "export function sanitizeComposerDisplayName(raw: string, fallback = COMPOSER_ATTACHMENT_EMPTY_NAME): string {",
    'const cleaned = raw.replace(/[\\t\\n\\r]+/gu, " ").replace(CONTROL_OR_BIDI_RE, "").replace(/\\s+/gu, " ").trim();',
    "return cleaned || fallback;",
), observable_rows(computed_rows(SANITIZE_ITEMS, _sanitize_display_name_model), _sanitize_display_name_model, SANITIZE_FAULTS),
    _sanitize_display_name_model, SANITIZE_FAULTS, gap=360)


def _file_ext_model(state, fault):
    name = state
    dot = name.rfind(".")
    if fault == "allow-leading-dot":
        if dot < 0 or dot == len(name) - 1:
            return ""
    elif fault == "allow-trailing-dot":
        if dot <= 0:
            return ""
    else:
        if dot <= 0 or dot == len(name) - 1:
            return ""
    ext = name[dot + 1:]
    return ext if fault == "skip-lowercase" else ext.lower()


FILE_EXT_FAULTS = ("allow-leading-dot", "allow-trailing-dot", "skip-lowercase")
FILE_EXT_ITEMS = [
    ("dotfile-env", ".env"),
    ("dotfile-gitignore", ".gitignore"),
    ("dotfile-png", ".png"),
    ("trailing-dot", "report."),
    ("trailing-dot-a", "a."),
    ("upper-png", "PHOTO.PNG"),
    ("mixed-pdf", "Spec.PdF"),
    ("upper-tsx", "App.TSX"),
    ("upper-diff", "FIX.DIFF"),
    ("upper-md", "README.MD"),
    ("upper-yaml", "CONF.YAML"),
    ("upper-heic", "IMG_01.HEIC"),
    ("multi-dot-upper", "archive.tar.GZ"),
    ("single-dot-upper", "A.PY"),
]

matrix(CAPSULES_TS, "m133_capsules_file_extension", (
    "function fileExtension(fileName: string): string {",
    'const dot = fileName.lastIndexOf(".");',
    'if (dot <= 0 || dot === fileName.length - 1) return "";',
    "return fileName.slice(dot + 1).toLocaleLowerCase();",
), observable_rows(computed_rows(FILE_EXT_ITEMS, _file_ext_model), _file_ext_model, FILE_EXT_FAULTS),
    _file_ext_model, FILE_EXT_FAULTS, gap=360)


def _classify_model(state, fault):
    file_name, mime_type = state
    safe = file_name if fault == "skip-sanitize" else _sanitize_name(file_name, "")
    ext = _file_ext(safe)
    if ext and ext in IMAGE_EXTS and fault != "skip-image-ext":
        return "image"
    if ext and ext in CODE_EXTS and fault != "skip-code-ext":
        return "code"
    if ext and ext in DOC_EXTS and fault != "skip-doc-ext":
        return "document"
    norm = mime_type if fault == "skip-mime-norm" else mime_type.strip().lower()
    if norm.startswith("image/") and fault != "skip-mime-image":
        return "image"
    if norm.startswith("text/") and fault != "skip-mime-text":
        return "document"
    if norm == "application/pdf" and fault != "skip-mime-pdf":
        return "document"
    return "file"


CLASSIFY_FAULTS = (
    "skip-sanitize", "skip-image-ext", "skip-code-ext", "skip-doc-ext",
    "skip-mime-norm", "skip-mime-image", "skip-mime-text", "skip-mime-pdf",
)
CLASSIFY_ITEMS = (
    [(f"img-ext-{e}", (f"a.{e}", "")) for e in IMAGE_EXTS]
    + [(f"code-ext-{e}", (f"a.{e}", "")) for e in CODE_EXTS]
    + [(f"doc-ext-{e}", (f"a.{e}", "")) for e in DOC_EXTS]
    + [
        ("mime-image-plain", ("blob", "image/png")),
        ("mime-image-upper-pad", ("blob", "  IMAGE/WEBP  ")),
        ("mime-image-jpeg", ("noext", "image/jpeg")),
        ("mime-text-plain", ("blob", "text/plain")),
        ("mime-text-upper-pad", ("blob", "  TEXT/CSV ")),
        ("mime-text-md", ("noext", "text/markdown")),
        ("mime-pdf-exact", ("blob", "application/pdf")),
        ("mime-pdf-upper-pad", ("blob", " APPLICATION/PDF ")),
        ("dirty-ext-img", ("shot.png\u202e", "")),
        ("dirty-ext-code", ("patch.ts\u0000", "")),
        ("dirty-ext-doc", ("spec.pdf\n", "")),
        ("dot-img-ext-mime", (".png", "image/png")),
        ("dot-doc-ext-mime", (".md", "text/plain")),
        ("unknown-pdf-mime", ("file.bin", "application/pdf")),
        ("ext-overrides-mime-img", ("a.png", "text/plain")),
        ("ext-overrides-mime-code", ("a.py", "image/png")),
        ("ext-overrides-mime-doc", ("a.pdf", "image/png")),
    ]
)

matrix(CAPSULES_TS, "m133_capsules_classify_attachment", (
    'export function classifyComposerAttachment(fileName: string, mimeType = ""): ComposerAttachmentKind {',
    'const safeName = sanitizeComposerDisplayName(fileName, "");',
    'if (ext && IMAGE_EXTS.has(ext)) return "image";',
    'if (ext && CODE_EXTS.has(ext)) return "code";',
    'if (ext && DOC_EXTS.has(ext)) return "document";',
    'if (normalizedMime.startsWith("image/")) return "image";',
    'if (normalizedMime.startsWith("text/")) return "document";',
    'if (normalizedMime === "application/pdf") return "document";',
    'return "file";',
), observable_rows(computed_rows(CLASSIFY_ITEMS, _classify_model), _classify_model, CLASSIFY_FAULTS),
    _classify_model, CLASSIFY_FAULTS, gap=500)


def _safe_bytes_model(state, fault):
    val = state
    if fault == "skip-finite-check":
        return 0 if val <= 0 else int(val)
    if fault == "allow-negative":
        return math.floor(val) if math.isfinite(val) else 0
    if fault == "skip-floor":
        return 0 if (not math.isfinite(val) or val <= 0) else val
    if not math.isfinite(val) or val <= 0:
        return 0
    return math.floor(val)


SAFE_BYTES_FAULTS = ("skip-finite-check", "allow-negative", "skip-floor")
SAFE_BYTES_ITEMS = [
    ("neg-1", -1),
    ("neg-1024", -1024),
    ("neg-frac", -0.5),
    ("neg-huge", -999999),
    ("pos-frac-01", 0.1),
    ("pos-frac-09", 0.9),
    ("pos-frac-15", 1.5),
    ("pos-frac-99", 99.99),
    ("pos-frac-1024", 1024.7),
    ("pos-frac-4096", 4096.25),
    ("pos-frac-65535", 65535.9),
    ("pos-frac-1m", 1048576.4),
    ("neg-001", -0.01),
    ("neg-42", -42),
]

matrix(CAPSULES_TS, "m133_capsules_safe_byte_size", (
    "export function safeAttachmentByteSize(byteSize: number): number {",
    "if (!Number.isFinite(byteSize) || byteSize <= 0) return 0;",
    "return Math.floor(byteSize);",
), observable_rows(computed_rows(SAFE_BYTES_ITEMS, _safe_bytes_model), _safe_bytes_model, SAFE_BYTES_FAULTS),
    _safe_bytes_model, SAFE_BYTES_FAULTS, gap=240)


def _describe_attachment_model(state, fault):
    file_name, byte_size, mime_type = state
    display = file_name if fault == "skip-name-sanitize" else _sanitize_name(file_name)
    kind = _classify(display, mime_type)
    kind_label = kind if fault == "raw-kind-label" else KIND_LABELS[kind]
    size = byte_size if fault == "skip-byte-clamp" else _safe_bytes(byte_size)
    open_aria = f"open {display}" if fault == "wrong-open-aria" else f"查看加密附件 {display}"
    remove_aria = f"remove {display}" if fault == "wrong-remove-aria" else f"移除附件 {display}"
    return (display, kind, kind_label, size, ATTACHMENT_STATUS_COPY, PRIVACY_COPY, open_aria, remove_aria)


DESC_ATT_FAULTS = ("skip-name-sanitize", "raw-kind-label", "skip-byte-clamp", "wrong-open-aria", "wrong-remove-aria")
DESC_ATT_ITEMS = [
    ("img-clean", ("shot.png", 1024, "image/png")),
    ("code-clean", ("fix.diff", 2048, "")),
    ("doc-clean", ("plan.pdf", 4096, "application/pdf")),
    ("file-clean", ("data.bin", 512, "")),
    ("empty-name", ("", 100, "")),
    ("dirty-name", ("a\u202e\tb.png", 500, "")),
    ("neg-bytes", ("notes.md", -50, "")),
    ("frac-bytes", ("app.ts", 12.9, "")),
    ("mime-img", ("unnamed", 300, "image/webp")),
    ("mime-txt", ("unnamed", 300, "text/plain")),
    ("mime-pdf", ("unnamed", 300, "application/pdf")),
    ("trim-name", ("  hi.go  ", 80, "")),
    ("ctrl-name", ("x\u0000y.csv", 10, "")),
    ("ws-only", ("   ", 0, "")),
    ("upper-ext", ("IMG.JPG", 999, "")),
    ("upper-code", ("MAIN.RS", 1234, "")),
    ("upper-doc", ("SPEC.DOCX", 5678, "")),
    ("zero-bytes", ("empty.txt", 0, "")),
]

matrix(CAPSULES_TS, "m133_capsules_describe_attachment", (
    "export function describeComposerAttachment(input: {",
    "const displayName = sanitizeComposerDisplayName(input.fileName);",
    "const kind = classifyComposerAttachment(displayName, input.mimeType);",
    "const byteSize = safeAttachmentByteSize(input.byteSize);",
    "statusLabel: COMPOSER_ATTACHMENT_STATUS_COPY,",
    "privacyNote: COMPOSER_PRIVACY_COPY,",
    "openAriaLabel: `查看加密附件 ${displayName}`,",
    "removeAriaLabel: `移除附件 ${displayName}`,",
), observable_rows(computed_rows(DESC_ATT_ITEMS, _describe_attachment_model), _describe_attachment_model, DESC_ATT_FAULTS),
    _describe_attachment_model, DESC_ATT_FAULTS, gap=500)


def _summarize_pending_model(state, fault):
    sizes = state
    if len(sizes) == 0:
        return (0, 0, None) if fault == "no-null-on-empty" else None
    total = sum(sizes) if fault == "skip-safe-sum" else sum(_safe_bytes(s) for s in sizes)
    if fault == "always-plural":
        plural = True
    elif fault == "always-singular":
        plural = False
    else:
        plural = len(sizes) > 1
    tag = "plural" if plural else "singular"
    return (len(sizes), total, tag)


SUM_ATT_FAULTS = ("no-null-on-empty", "skip-safe-sum", "always-plural", "always-singular")
SUM_ATT_ITEMS = [
    ("empty", ()),
    ("single-100", (100,)),
    ("single-0", (0,)),
    ("single-neg", (-10,)),
    ("single-frac", (12.8,)),
    ("two-pos", (100, 200)),
    ("two-mixed-neg", (100, -50)),
    ("two-frac", (10.6, 20.9)),
    ("three-pos", (10, 20, 30)),
    ("three-with-neg", (-5, 50, -1)),
    ("four-items", (1, 2, 3, 4)),
    ("all-neg", (-1, -2, -3)),
]

matrix(CAPSULES_TS, "m133_capsules_summarize_pending_attachments", (
    "export function summarizePendingAttachments(",
    "if (items.length === 0) return null;",
    "const totalBytes = items.reduce((sum, item) => sum + safeAttachmentByteSize(item.byteSize), 0);",
    "const label = items.length === 1",
    "? `1 个加密文件 · ${formatAttachmentBytes(totalBytes)}`",
    ": `${items.length} 个加密文件 · 共 ${formatAttachmentBytes(totalBytes)}`;",
), observable_rows(computed_rows(SUM_ATT_ITEMS, _summarize_pending_model), _summarize_pending_model, SUM_ATT_FAULTS),
    _summarize_pending_model, SUM_ATT_FAULTS, gap=360)


def _dedupe_recipients_model(state, fault):
    items = state
    seen = set()
    out = []
    for key, label in items:
        clean = label if fault == "skip-label-sanitize" else _sanitize_name(label, "")
        if not key and fault != "allow-empty-key":
            continue
        if not clean and fault != "allow-empty-label":
            continue
        if key in seen and fault != "allow-dup-key":
            continue
        seen.add(key)
        out.append((key, clean))
    return tuple(out)


DEDUPE_FAULTS = ("skip-label-sanitize", "allow-empty-key", "allow-empty-label", "allow-dup-key")
DEDUPE_ITEMS = [
    ("dup-two", (("a", "Alice"), ("a", "Alice2"))),
    ("dup-three", (("a", "First"), ("b", "Mid"), ("a", "Dup"))),
    ("empty-key", (("", "Alice"), ("b", "Bob"))),
    ("empty-label", (("a", ""), ("b", "Bob"))),
    ("ws-label", (("a", "   "), ("b", "Bob"))),
    ("ctrl-only-label", (("a", "\u0000\u202e"), ("b", "Bob"))),
    ("dirty-label", (("a", "  Al\tice\u202e  "),)),
    ("dirty-dup", (("a", "Al\nice"), ("a", "Other"))),
    ("empty-both", (("", ""), ("x", "X"))),
    ("only-empty-key", (("", "Ghost"),)),
    ("only-empty-label", (("k", "\t\n"),)),
    ("multi-dup", (("k1", "A"), ("k1", "B"), ("k2", "C"), ("k2", "D"))),
    ("tab-label", (("a", "Bot\t1"),)),
    ("bidi-label", (("a", "Bot\u20662\u2069"),)),
]

matrix(CAPSULES_TS, "m133_capsules_dedupe_recipients", (
    "export function dedupeRecipients(recipients: readonly RecipientRef[]): RecipientRef[] {",
    'const label = sanitizeComposerDisplayName(item.label, "");',
    "if (!item.key || !label || seen.has(item.key)) continue;",
    "seen.add(item.key);",
    "result.push({ ...item, label });",
), observable_rows(computed_rows(DEDUPE_ITEMS, _dedupe_recipients_model), _dedupe_recipients_model, DEDUPE_FAULTS),
    _dedupe_recipients_model, DEDUPE_FAULTS, gap=360)


def _describe_recipient_pill_model(state, fault):
    key, raw_label, kind = state
    label = raw_label if fault == "skip-sanitize" else _sanitize_name(raw_label, "成员")
    if fault == "key-only-all":
        is_all = key == "all"
    elif fault == "label-only-all":
        is_all = label == "全体"
    else:
        is_all = key == "all" or label == "全体"
    if is_all:
        kind_label = "全体"
    elif kind == "human" and fault != "human-as-assistant":
        kind_label = "成员"
    else:
        kind_label = "助手"
    return (label, f"给 {label}", kind_label, is_all, f"不再发给 {label}")


PILL_FAULTS = ("skip-sanitize", "key-only-all", "label-only-all", "human-as-assistant")
PILL_ITEMS = [
    ("all", ("all", "全体", "assistant")),
    ("all-custom-label", ("all", "All Agents", "assistant")),
    ("quick-all-label", ("quick:全体", "全体", "assistant")),
    ("human-alice", ("u1", "Alice", "human")),
    ("human-dirty", ("u2", "  Bob\u202e ", "human")),
    ("human-empty", ("u3", "", "human")),
    ("human-ws", ("u4", "   ", "human")),
    ("assistant-codex", ("a1", "Codex", "assistant")),
    ("assistant-dirty", ("a2", "C\tlau\nde", "assistant")),
    ("assistant-empty", ("a3", "", "assistant")),
    ("all-human-kind", ("all", "所有人", "human")),
    ("label-all-human", ("x", "全体", "human")),
    ("ctrl-label-human", ("u5", "\u0007\u001f", "human")),
    ("ctrl-label-assistant", ("a4", "\u202e\u2066", "assistant")),
]

matrix(CAPSULES_TS, "m133_capsules_describe_recipient_pill", (
    "export function describeRecipientPill(recipient: RecipientRef): RecipientPillView {",
    'const label = sanitizeComposerDisplayName(recipient.label, "成员");',
    'const isAllShortcut = recipient.key === "all" || label === "全体";',
    'const kindLabel = isAllShortcut ? "全体" : recipient.kind === "human" ? "成员" : "助手";',
    "displayText: `给 ${label}`,",
    "removeAriaLabel: `不再发给 ${label}`,",
), observable_rows(computed_rows(PILL_ITEMS, _describe_recipient_pill_model), _describe_recipient_pill_model, PILL_FAULTS),
    _describe_recipient_pill_model, PILL_FAULTS, gap=360)


def _describe_draft_model(state, fault):
    text, has_att, threshold = state
    norm = text if fault == "skip-crlf" else text.replace("\r\n", "\n")
    trimmed = norm.strip()
    chars = len(trimmed)
    lines = (0 if len(norm) == 0 else len(norm.split("\n"))) if fault != "empty-is-one-line" else len(norm.split("\n"))
    is_empty = len(trimmed) == 0
    can_send = (not is_empty) if fault == "ignore-attachment" else ((not is_empty) or has_att)
    is_long = (chars > threshold) if fault == "strict-gt-threshold" else (chars >= threshold)
    if is_long:
        meta = f"{lines} 行 · {chars} 字"
    elif lines >= 3 and fault != "skip-3line-meta":
        meta = f"{lines} 行"
    else:
        meta = None
    return (chars, lines, is_empty, can_send, is_long, meta)


DRAFT_FAULTS = ("skip-crlf", "empty-is-one-line", "ignore-attachment", "strict-gt-threshold", "skip-3line-meta")
DRAFT_ITEMS = [
    ("empty-no-att", ("", False, 400)),
    ("empty-with-att", ("", True, 400)),
    ("ws-with-att", ("   \n  ", True, 400)),
    ("ws-no-att", ("   ", False, 400)),
    ("two-lines-short", ("a\nb", False, 400)),
    ("three-lines-short", ("a\nb\nc", False, 400)),
    ("four-lines-short", ("1\n2\n3\n4", False, 400)),
    ("crlf-three-lines", ("a\r\nb\r\nc", False, 400)),
    ("crlf-two-lines", ("a\r\nb", False, 400)),
    ("exact-threshold-400", ("x" * 400, False, 400)),
    ("exact-threshold-10", ("y" * 10, False, 10)),
    ("exact-threshold-5", ("z" * 5, False, 5)),
    ("exact-threshold-1", ("a", False, 1)),
    ("over-threshold-att", ("a" * 10, True, 8)),
    ("crlf-long", ("a\r\nb\r\nc\r\nd", False, 4)),
    ("three-lines-with-att", ("x\ny\nz", True, 400)),
    ("five-lines-short", ("a\nb\nc\nd\ne", False, 400)),
    ("crlf-single", ("hello\r\nworld", False, 100)),
]

matrix(CAPSULES_TS, "m133_capsules_describe_draft", (
    "export function describeComposerDraft(input: {",
    'const normalized = input.text.replace(/\\r\\n/gu, "\\n");',
    'const lineCount = normalized.length === 0 ? 0 : normalized.split("\\n").length;',
    "const canSend = !isEmpty || input.hasAttachment;",
    "const isLong = charCount >= threshold;",
    "? `${lineCount} 行 · ${charCount} 字`",
    ": lineCount >= 3",
), observable_rows(computed_rows(DRAFT_ITEMS, _describe_draft_model), _describe_draft_model, DRAFT_FAULTS),
    _describe_draft_model, DRAFT_FAULTS, gap=500)


def _format_hint_model(state, fault):
    intent = state
    if fault == "always-chat":
        intent = "chat"
    elif fault == "always-handoff":
        intent = "handoff"
    primary = "/ 快捷动作 · @ 喊助手 · Enter 交办" if intent == "handoff" else "/ 快捷动作 · @ 喊助手 · Enter 发送"
    secondary = "Shift+Enter 换行"
    return (primary, secondary, f"{primary} · {secondary}")


HINT_FAULTS = ("always-chat", "always-handoff")
HINT_ITEMS = [
    ("chat-mode", "chat"),
    ("handoff-mode", "handoff"),
]

matrix(CAPSULES_TS, "m133_capsules_format_hint", (
    "export function formatComposerHint(intent: ComposerIntent): ComposerHintCopy {",
    'const primary = intent === "handoff"',
    "? COMPOSER_HINT_COPY.handoffPrimary",
    ": COMPOSER_HINT_COPY.chatPrimary;",
    "combined: `${primary} · ${COMPOSER_HINT_COPY.secondary}`,",
), observable_rows(computed_rows(HINT_ITEMS, _format_hint_model), _format_hint_model, HINT_FAULTS),
    _format_hint_model, HINT_FAULTS, gap=360)


def _plan_slash_model(state, fault):
    text, cursor = state
    bounded = cursor if fault == "skip-clamp" else max(0, min(cursor, len(text)))
    before = text[:bounded]
    if _SLASH_FOCUS_RE.search(before) and fault != "skip-focus-existing":
        return ("focus-existing", text, bounded)
    if not text:
        return ("open", "/", 1)
    needs_nl = (len(text) > 0 and not text.endswith("\n")) if fault != "always-newline" else True
    token = "\n/" if needs_nl else "/"
    nxt = f"{text}{token}"
    return ("open", nxt, len(nxt))


SLASH_FAULTS = ("skip-clamp", "skip-focus-existing", "always-newline")
SLASH_ITEMS = [
    ("empty-0", ("", 0)),
    ("empty-neg", ("", -5)),
    ("empty-over", ("", 10)),
    ("existing-slash-start", ("/", 1)),
    ("existing-slash-query", ("/he", 3)),
    ("existing-slash-nl", ("hi\n/", 4)),
    ("existing-slash-nl-query", ("hi\n/att", 7)),
    ("append-after-text", ("hello", 5)),
    ("append-after-nl", ("hello\n", 6)),
    ("append-after-two-nl", ("a\nb\n", 4)),
    ("cursor-mid-slash", ("hello\n/cmd", 99)),
    ("cursor-neg-nonempty", ("hello", -3)),
    ("slash-in-url-not-focus", ("https://a/b", 11)),
    ("trailing-nl-cursor-0", ("line\n", 0)),
    ("single-word-cursor-end", ("draft", 5)),
    ("slash-then-space-append", ("/ done", 6)),
]

matrix(CAPSULES_TS, "m133_capsules_plan_slash_trigger", (
    "export function planSlashQuickTrigger(text: string, cursor: number): SlashTriggerPlan {",
    "const bounded = Math.max(0, Math.min(cursor, text.length));",
    r"if (/(?:^|\n)\/[^\s/]*$/u.test(before)) {",
    'return { kind: "focus-existing", nextText: text, nextCursor: bounded };',
    'return { kind: "open", nextText: "/", nextCursor: 1 };',
    'const needsNewline = text.length > 0 && !text.endsWith("\\n");',
), observable_rows(computed_rows(SLASH_ITEMS, _plan_slash_model), _plan_slash_model, SLASH_FAULTS),
    _plan_slash_model, SLASH_FAULTS, gap=360)


def _capsule_state_model(state, fault):
    disabled, has_mention, has_command, intent = state
    m_act = has_mention if fault == "ignore-disabled-mention" else (not disabled and has_mention)
    a_act = has_command if fault == "ignore-disabled-actions" else (not disabled and has_command)
    note = ("只聊天" if fault == "wrong-mode-note" else "交给助手做") if intent == "handoff" else "只聊天"
    return (m_act, a_act, disabled, note)


CAPSULE_FAULTS = ("ignore-disabled-mention", "ignore-disabled-actions", "wrong-mode-note")
CAPSULE_ITEMS = [
    (f"d{int(d)}-m{int(m)}-c{int(c)}-{i}", (d, m, c, i))
    for d in (False, True)
    for m in (False, True)
    for c in (False, True)
    for i in ("chat", "handoff")
]

matrix(CAPSULES_TS, "m133_capsules_compute_state", (
    "export function computeComposerCapsuleState(input: {",
    "mentionActive: !input.disabled && input.hasMentionMenu,",
    "actionsActive: !input.disabled && input.hasCommandMenu,",
    "disabled: input.disabled,",
    'modeNote: input.intent === "handoff"',
), observable_rows(computed_rows(CAPSULE_ITEMS, _capsule_state_model), _capsule_state_model, CAPSULE_FAULTS),
    _capsule_state_model, CAPSULE_FAULTS, gap=360)


def _jargon_model(state, fault):
    text = state
    if fault == "always-false":
        return False
    if fault == "case-sensitive":
        return bool(re.search(
            r"\b(?:AES|XMTP|vault|blob|payload|MIME|token|RPC|WebSocket|ciphertext|envelope|hash|SDK|API|CLI|JSON|chunk|chunks)\b",
            text,
        ))
    return bool(_JARGON_RE.search(text))


JARGON_FAULTS = ("always-false", "case-sensitive")
JARGON_ITEMS = [
    ("aes-lower", "aes key"),
    ("xmtp-lower", "xmtp room"),
    ("vault-upper", "VAULT"),
    ("blob-upper", "BLOB"),
    ("payload-upper", "PAYLOAD"),
    ("mime-lower", "mime type"),
    ("token-upper", "TOKEN"),
    ("rpc-lower", "rpc call"),
    ("websocket-lower", "websocket"),
    ("ciphertext-upper", "CIPHERTEXT"),
    ("envelope-upper", "ENVELOPE"),
    ("hash-upper", "HASH"),
    ("sdk-lower", "sdk"),
    ("api-lower", "api"),
    ("cli-lower", "cli"),
    ("json-lower", "json"),
    ("chunk-upper", "CHUNK"),
    ("chunks-upper", "CHUNKS"),
]

matrix(CAPSULES_TS, "m133_capsules_engineering_jargon", (
    "export function hasComposerEngineeringJargon(text: string): boolean {",
    "return ENGINEERING_JARGON_RE.test(text);",
), observable_rows(computed_rows(JARGON_ITEMS, _jargon_model), _jargon_model, JARGON_FAULTS),
    _jargon_model, JARGON_FAULTS, gap=240)


# ==============================================================================
# 2. frontend/src/components/room/Composer.tsx
# ==============================================================================

def _is_submit_keydown_model(state, fault):
    key, shift_key, is_composing = state
    if key != "Enter" and fault != "accept-any-key":
        return False
    if shift_key and fault != "allow-shift-enter":
        return False
    if is_composing and fault != "allow-composing-enter":
        return False
    return True


SUBMIT_KEY_FAULTS = ("accept-any-key", "allow-shift-enter", "allow-composing-enter")
SUBMIT_KEY_ITEMS = [
    (f"k-{k}-s{int(s)}-c{int(c)}", (k, s, c))
    for k in ("Enter", "Space", "Escape", "Tab", "a")
    for s in (False, True)
    for c in (False, True)
]

matrix(COMPOSER_TSX, "m133_composer_is_submit_keydown", (
    "export function isSubmitKeyDown(e: {",
    'return e.key === "Enter" && !e.shiftKey && !e.nativeEvent?.isComposing;',
), observable_rows(computed_rows(SUBMIT_KEY_ITEMS, _is_submit_keydown_model), _is_submit_keydown_model, SUBMIT_KEY_FAULTS),
    _is_submit_keydown_model, SUBMIT_KEY_FAULTS, gap=240)


def _attempt_send_model(state, fault):
    text, outcome = state
    pending = text if fault == "skip-trim" else text.strip()
    if not pending:
        return "skipped"
    if outcome == "throws":
        return "throws" if fault == "propagate-throw" else "failed"
    return "sent" if outcome == "ok" else "failed"


ATTEMPT_FAULTS = ("skip-trim", "propagate-throw")
ATTEMPT_ITEMS = [
    ("ws-ok", ("   ", "ok")),
    ("tab-nl-ok", ("\t\n ", "ok")),
    ("ws-fail", ("  ", "fail")),
    ("ws-throws", (" ", "throws")),
    ("text-throws", ("hi", "throws")),
    ("trimmed-throws", ("  hi  ", "throws")),
]

matrix(COMPOSER_TSX, "m133_composer_attempt_send", (
    "export async function attemptSend(input: {",
    "const pending = input.text.trim();",
    'if (!pending) return "skipped";',
    'return ok ? "sent" : "failed";',
    'return "failed";',
), observable_rows(computed_rows(ATTEMPT_ITEMS, _attempt_send_model), _attempt_send_model, ATTEMPT_FAULTS),
    _attempt_send_model, ATTEMPT_FAULTS, gap=280)


def _menu_suppression_model(state, fault):
    dismissed, menu_dismissed_at_matches, has_query, disabled = state
    suppressed = dismissed if fault == "skip-pos-dismiss" else (dismissed or menu_dismissed_at_matches)
    if suppressed and fault != "ignore-suppressed":
        return False
    if not has_query:
        return False
    if disabled and fault != "ignore-disabled":
        return False
    return True


SUPP_FAULTS = ("skip-pos-dismiss", "ignore-suppressed", "ignore-disabled")
SUPP_ITEMS = [
    (f"dm{int(dm)}-pos{int(pm)}-q{int(q)}-dis{int(dis)}", (dm, pm, q, dis))
    for dm in (False, True)
    for pm in (False, True)
    for q in (False, True)
    for dis in (False, True)
]

matrix(COMPOSER_TSX, "m133_composer_menu_suppression", (
    "const mentionSuppressed = dismissed || (menuDismissedAt !== null && menuDismissedAt.text === text && menuDismissedAt.cursor === cursor);",
    "const hasPicker = Boolean(mention && !disabled);",
    "const commandSuppressed = commandDismissed || (menuDismissedAt !== null && menuDismissedAt.text === text && menuDismissedAt.cursor === cursor);",
    "const hasCommandMenu = Boolean(actionQuery && commandMatches.length > 0 && !disabled);",
), observable_rows(computed_rows(SUPP_ITEMS, _menu_suppression_model), _menu_suppression_model, SUPP_FAULTS),
    _menu_suppression_model, SUPP_FAULTS, gap=500)


def _send_button_state_model(state, fault):
    has_text, has_att, disabled, online, sending = state
    can_send = (has_text or has_att) if fault != "text-only-send" else has_text
    send_state = "sending" if sending else ("ready" if can_send else "empty")
    if fault == "ignore-offline":
        btn_disabled = disabled or sending or not can_send
    elif fault == "ignore-sending":
        btn_disabled = disabled or not online or not can_send
    elif fault == "ignore-disabled":
        btn_disabled = not online or sending or not can_send
    else:
        btn_disabled = disabled or not online or sending or not can_send
    return (can_send, send_state, btn_disabled)


SEND_BTN_FAULTS = ("text-only-send", "ignore-offline", "ignore-sending", "ignore-disabled")
SEND_BTN_ITEMS = [
    (f"t{int(t)}-a{int(a)}-d{int(d)}-o{int(o)}-s{int(s)}", (t, a, d, o, s))
    for t in (False, True)
    for a in (False, True)
    for d in (False, True)
    for o in (False, True)
    for s in (False, True)
]

matrix(COMPOSER_TSX, "m133_composer_send_button_state", (
    "const canSend = Boolean(text.trim() || pendingAttachment);",
    'const sendState = sending ? "sending" : canSend ? "ready" : "empty";',
    "disabled={disabled || !online || sending || !canSend}",
), observable_rows(computed_rows(SEND_BTN_ITEMS, _send_button_state_model), _send_button_state_model, SEND_BTN_FAULTS),
    _send_button_state_model, SEND_BTN_FAULTS, gap=16000)


def _recovery_transition_model(state, fault):
    next_online, was_offline, has_draft, has_att, current_kind = state
    if not next_online:
        return "offline"
    if was_offline and ((has_draft or has_att) if fault != "ignore-att-on-reconnect" else has_draft):
        return "online-returned"
    if current_kind == "offline" and fault != "keep-offline-banner":
        return "none"
    return current_kind


REC_FAULTS = ("ignore-att-on-reconnect", "keep-offline-banner")
REC_ITEMS = [
    ("reconnect-att-only", (True, True, False, True, "offline")),
    ("reconnect-att-only-none", (True, True, False, True, "none")),
    ("reconnect-empty-from-offline", (True, True, False, False, "offline")),
    ("stay-online-from-offline-empty", (True, False, False, False, "offline")),
    ("stay-online-from-offline-draft", (True, False, True, False, "offline")),
    ("reconnect-att-from-failed", (True, True, False, True, "send-failed")),
]

matrix(COMPOSER_TSX, "m133_composer_recovery_transition", (
    'setRecovery({ kind: "offline" });',
    "const wasOffline = offlineSinceRef.current !== null;",
    "if (wasOffline && (draftTextRef.current.trim() || pendingAttachmentRef.current)) {",
    'setRecovery({ kind: "online-returned" });',
    'setRecovery((current) => current.kind === "offline" ? { kind: "none" } : current);',
), observable_rows(computed_rows(REC_ITEMS, _recovery_transition_model), _recovery_transition_model, REC_FAULTS),
    _recovery_transition_model, REC_FAULTS, gap=500)


def _submit_guard_model(state, fault):
    has_text, has_att, disabled, in_flight, online, encrypted = state
    if (not has_text and not has_att) or disabled or (in_flight and fault != "allow-double-send"):
        return "blocked-local"
    if not online and fault != "allow-offline-send":
        return "offline"
    if has_att and not encrypted and fault != "allow-plaintext-att":
        return "blocked-unencrypted"
    return "proceed"


SUBMIT_GUARD_FAULTS = ("allow-double-send", "allow-offline-send", "allow-plaintext-att")
SUBMIT_GUARD_ITEMS = [
    ("inflight-text", (True, False, False, True, True, True)),
    ("inflight-att", (False, True, False, True, True, True)),
    ("offline-text", (True, False, False, False, False, True)),
    ("offline-att", (False, True, False, False, False, True)),
    ("offline-both", (True, True, False, False, False, True)),
    ("unenc-att-only", (False, True, False, False, True, False)),
    ("unenc-att-text", (True, True, False, False, True, False)),
    ("offline-unenc-att", (True, True, False, False, False, False)),
    ("inflight-offline", (True, False, False, True, False, True)),
]

matrix(COMPOSER_TSX, "m133_composer_submit_guards", (
    "if ((!visibleText.trim() && !attachment) || disabled || sendInFlight.current) return;",
    "if (!navigator.onLine) {",
    'setRecovery({ kind: "offline" });',
    "if (attachment) {",
    "if (!encrypted) {",
    'setAttachmentSendError("这间房间还没有完成私密连接，附件暂时不能发送。请稍后再试。");',
), observable_rows(computed_rows(SUBMIT_GUARD_ITEMS, _submit_guard_model), _submit_guard_model, SUBMIT_GUARD_FAULTS),
    _submit_guard_model, SUBMIT_GUARD_FAULTS, gap=900)


def _keydown_guard_model(state, fault):
    default_prevented, composing, native_composing, key_code, alt, ctrl, meta, shift, code = state
    if default_prevented or (composing and fault != "ignore-state-composing") or native_composing or (key_code == 229 and fault != "ignore-keycode-229"):
        return "ignored"
    if code == "KeyM" and alt and (not ctrl and not meta and not shift if fault != "allow-mod-alt-m" else True):
        return "toggle-intent"
    return "continue"


KD_FAULTS = ("ignore-state-composing", "ignore-keycode-229", "allow-mod-alt-m")
KD_ITEMS = [
    ("composing-state", (False, True, False, 13, False, False, False, False, "Enter")),
    ("composing-key229", (False, False, False, 229, False, False, False, False, "KeyA")),
    ("composing-229-altm", (False, False, False, 229, True, False, False, False, "KeyM")),
    ("altm-with-ctrl", (False, False, False, 77, True, True, False, False, "KeyM")),
    ("altm-with-meta", (False, False, False, 77, True, False, True, False, "KeyM")),
    ("altm-with-shift", (False, False, False, 77, True, False, False, True, "KeyM")),
    ("altm-ctrl-shift", (False, False, False, 77, True, True, False, True, "KeyM")),
]

matrix(COMPOSER_TSX, "m133_composer_keydown_ime_alt_m", (
    "if (e.defaultPrevented || composing || e.nativeEvent.isComposing || e.keyCode === 229) return;",
    'if (e.code === "KeyM" && e.altKey && !e.ctrlKey && !e.metaKey && !e.shiftKey) {',
    'setIntent((current) => current === "chat" ? "handoff" : "chat");',
), observable_rows(computed_rows(KD_ITEMS, _keydown_guard_model), _keydown_guard_model, KD_FAULTS),
    _keydown_guard_model, KD_FAULTS, gap=280)


def _backspace_pop_model(state, fault):
    key, recipient_count, sel_start, sel_end = state
    if key != "Backspace":
        return False
    if recipient_count <= 0:
        return False
    if sel_start != 0:
        return False
    if sel_end != 0 and fault != "ignore-sel-end":
        return False
    return True


BS_FAULTS = ("ignore-sel-end",)
BS_ITEMS = [
    (f"r{r}-end{e}", ("Backspace", r, 0, e))
    for r in (1, 2, 3)
    for e in (1, 2, 5, 10)
]

matrix(COMPOSER_TSX, "m133_composer_backspace_recipient_pop", (
    'e.key === "Backspace"',
    "&& recipients.length > 0",
    "&& e.currentTarget.selectionStart === 0",
    "&& e.currentTarget.selectionEnd === 0",
    "setRecipients((previous) => previous.slice(0, -1));",
), observable_rows(computed_rows(BS_ITEMS, _backspace_pop_model), _backspace_pop_model, BS_FAULTS),
    _backspace_pop_model, BS_FAULTS, gap=280)


def _room_switch_reset_model(state, fault):
    prev_room, next_room, has_att, has_preview, has_err, intent, recip_count = state
    if prev_room == next_room:
        return (has_att, has_preview, has_err, intent, recip_count)
    att = has_att if fault == "keep-attachment" else False
    prev = has_preview if fault == "keep-preview" else False
    err = has_err if fault == "keep-error" else False
    nt = intent if fault == "keep-intent" else "chat"
    rc = recip_count if fault == "keep-recipients" else 0
    return (att, prev, err, nt, rc)


RESET_FAULTS = ("keep-attachment", "keep-preview", "keep-error", "keep-intent", "keep-recipients")
RESET_ITEMS = [
    ("switch-all-dirty", ("r1", "r2", True, True, True, "handoff", 2)),
    ("switch-att-only", ("r1", "r2", True, False, False, "chat", 0)),
    ("switch-preview-only", ("r1", "r2", False, True, False, "chat", 0)),
    ("switch-err-only", ("r1", "r2", False, False, True, "chat", 0)),
    ("switch-intent-only", ("r1", "r2", False, False, False, "handoff", 0)),
    ("switch-recip-only", ("r1", "r2", False, False, False, "chat", 3)),
    ("switch-att-intent", ("a", "b", True, False, False, "handoff", 0)),
    ("switch-err-recip", ("a", "b", False, False, True, "chat", 1)),
    ("switch-prev-err", ("a", "b", False, True, True, "chat", 0)),
    ("switch-empty-to-room", ("", "r1", True, True, True, "handoff", 1)),
    ("switch-room-to-empty", ("r1", "", True, True, True, "handoff", 1)),
]

matrix(COMPOSER_TSX, "m133_composer_room_switch_reset", (
    "if (previousRoomKey !== roomKey) {",
    "setRecipients([]);",
    'setIntent("chat");',
    "setPendingAttachment(null);",
    "setAttachmentPreviewOpen(false);",
    "setAttachmentSendError(null);",
), observable_rows(computed_rows(RESET_ITEMS, _room_switch_reset_model), _room_switch_reset_model, RESET_FAULTS),
    _room_switch_reset_model, RESET_FAULTS, gap=500)


def _attachment_icon_and_role_model(state, fault):
    kind, rec_kind = state
    icon = {"image": "ImageIcon", "code": "FileCode2", "document": "FileText"}.get(kind, "Paperclip")
    if fault == "collapse-code-icon" and kind == "code":
        icon = "Paperclip"
    role = "status" if fault == "always-status-role" else ("alert" if rec_kind == "send-failed" else "status")
    return (icon, role)


ICON_ROLE_FAULTS = ("collapse-code-icon", "always-status-role")
ICON_ROLE_ITEMS = [
    (f"{k}-{rk}", (k, rk))
    for k in ("image", "code", "document", "file")
    for rk in ("send-failed", "offline", "online-returned")
]

matrix(COMPOSER_TSX, "m133_composer_icon_and_recovery_role", (
    'const AttachmentIcon = pendingAttachmentView?.kind === "image"',
    "? ImageIcon",
    ': pendingAttachmentView?.kind === "code"',
    "? FileCode2",
    ': pendingAttachmentView?.kind === "document"',
    "? FileText",
    ": Paperclip;",
), observable_rows(computed_rows(ICON_ROLE_ITEMS, _attachment_icon_and_role_model), _attachment_icon_and_role_model, ICON_ROLE_FAULTS),
    _attachment_icon_and_role_model, ICON_ROLE_FAULTS, gap=240)


def _placeholder_model(state, fault):
    disabled, intent = state
    if disabled and fault != "ignore-disabled":
        return "等待加密连接就绪…"
    if intent == "handoff" and fault != "ignore-handoff":
        return "说清要助手做成什么样…"
    return "发消息，输入 @ 呼叫助手…"


PH_FAULTS = ("ignore-disabled", "ignore-handoff")
PH_ITEMS = [
    (f"d{int(d)}-{i}", (d, i))
    for d in (False, True)
    for i in ("chat", "handoff")
]

matrix(COMPOSER_TSX, "m133_composer_placeholder_copy", (
    "placeholder={disabled",
    '? "等待加密连接就绪…"',
    ': intent === "handoff"',
    '? "说清要助手做成什么样…"',
    ': "发消息，输入 @ 呼叫助手…"}',
), observable_rows(computed_rows(PH_ITEMS, _placeholder_model), _placeholder_model, PH_FAULTS),
    _placeholder_model, PH_FAULTS, gap=240)


def _intent_radio_key_model(state, fault):
    key = state
    if key in ("ArrowLeft", "Home"):
        return "handoff" if fault == "invert-arrows" else "chat"
    if key in ("ArrowRight", "End"):
        return "chat" if fault == "invert-arrows" else "handoff"
    return None


RADIO_FAULTS = ("invert-arrows",)
RADIO_ITEMS = [
    ("left", "ArrowLeft"),
    ("right", "ArrowRight"),
    ("home", "Home"),
    ("end", "End"),
]

matrix(COMPOSER_TSX, "m133_composer_intent_radio_keyboard", (
    'if (event.key !== "ArrowLeft" && event.key !== "ArrowRight" && event.key !== "Home" && event.key !== "End") return;',
    'const next: ComposerIntent = event.key === "Home" || event.key === "ArrowLeft" ? "chat" : "handoff";',
    "setIntent(next);",
), observable_rows(computed_rows(RADIO_ITEMS, _intent_radio_key_model), _intent_radio_key_model, RADIO_FAULTS),
    _intent_radio_key_model, RADIO_FAULTS, gap=240)


def _open_mentions_token_model(state, fault):
    text, selection = state
    before = text[:selection]
    needs_space = bool(selection) and not bool(re.search(r"\s$", before))
    token = ("@" if fault == "drop-leading-space" else " @") if needs_space else "@"
    return token


MENTION_TOK_FAULTS = ("drop-leading-space",)
MENTION_TOK_ITEMS = [
    ("after-word", ("hi", 2)),
    ("after-char", ("a", 1)),
    ("mid-word", ("hello", 3)),
    ("after-digit", ("v1", 2)),
    ("after-punct", ("ok,", 3)),
    ("after-cjk", ("你好", 2)),
]

matrix(COMPOSER_TSX, "m133_composer_open_mentions_token", (
    'const token = selection && !/\\s/u.test(text[selection - 1]) ? " @" : "@";',
    "updateText(text.slice(0, selection) + token + text.slice(selection), selection + token.length);",
), observable_rows(computed_rows(MENTION_TOK_ITEMS, _open_mentions_token_model), _open_mentions_token_model, MENTION_TOK_FAULTS),
    _open_mentions_token_model, MENTION_TOK_FAULTS, gap=240)


def _controls_aria_model(state, fault):
    has_cmd, has_picker = state
    parts = []
    if has_cmd and fault != "omit-cmd":
        parts.append("cmd")
    if has_picker and fault != "omit-picker":
        parts.append("picker")
    return " ".join(parts) or None


ARIA_CTRL_FAULTS = ("omit-cmd", "omit-picker")
ARIA_CTRL_ITEMS = [
    ("both", (True, True)),
    ("cmd-only", (True, False)),
    ("picker-only", (False, True)),
]

matrix(COMPOSER_TSX, "m133_composer_aria_controls", (
    "const controls = [",
    'hasCommandMenu ? commandMenuId : "",',
    'hasPicker ? pickerId : "",',
    '].filter(Boolean).join(" ") || undefined;',
), observable_rows(computed_rows(ARIA_CTRL_ITEMS, _controls_aria_model), _controls_aria_model, ARIA_CTRL_FAULTS),
    _controls_aria_model, ARIA_CTRL_FAULTS, gap=240)


def _imperative_open_model(state, fault):
    has_input, disabled, composing, menu, has_value = state
    if not has_input or disabled or (composing and fault != "allow-composing-open"):
        return "rejected"
    if menu == "mention":
        return "open-mentions"
    if not has_value:
        return "insert-slash"
    return "focus-only"


IMP_OPEN_FAULTS = ("allow-composing-open",)
IMP_OPEN_ITEMS = [
    ("comp-mention-empty", (True, False, True, "mention", False)),
    ("comp-mention-filled", (True, False, True, "mention", True)),
    ("comp-slash-empty", (True, False, True, "slash", False)),
    ("comp-slash-filled", (True, False, True, "slash", True)),
]

matrix(COMPOSER_TSX, "m133_composer_imperative_open_guard", (
    "if (!input || input.disabled || composing) return false;",
    'if (menu === "mention") openMentions();',
    "else if (!input.value) {",
    'updateText("/", 1);',
), observable_rows(computed_rows(IMP_OPEN_ITEMS, _imperative_open_model), _imperative_open_model, IMP_OPEN_FAULTS),
    _imperative_open_model, IMP_OPEN_FAULTS, gap=240)


def _textarea_height_cap_model(state, fault):
    scroll_height = state
    cap = 9999 if fault == "uncapped-height" else 160
    height = min(scroll_height, cap)
    overflow = "auto" if scroll_height > cap else "hidden"
    return (height, overflow)


HEIGHT_FAULTS = ("uncapped-height",)
HEIGHT_ITEMS = [
    ("h161", 161),
    ("h200", 200),
    ("h240", 240),
    ("h320", 320),
    ("h480", 480),
    ("h600", 600),
]

matrix(COMPOSER_TSX, "m133_composer_textarea_height_cap", (
    "const nextHeight = Math.min(el.scrollHeight, 160);",
    "el.style.height = `${nextHeight}px`;",
    'el.style.overflowY = el.scrollHeight > 160 ? "auto" : "hidden";',
), observable_rows(computed_rows(HEIGHT_ITEMS, _textarea_height_cap_model), _textarea_height_cap_model, HEIGHT_FAULTS),
    _textarea_height_cap_model, HEIGHT_FAULTS, gap=240)


def _composer_write_event_model(state, fault):
    event_room, active_room, text = state
    if event_room != active_room and fault != "accept-cross-room":
        return "ignored"
    if not text.strip():
        return "ignored"
    return "appended"


WRITE_EVT_FAULTS = ("accept-cross-room",)
WRITE_EVT_ITEMS = [
    ("cross-room-1", ("r2", "r1", "hello")),
    ("cross-room-2", ("other", "main", "draft")),
    ("cross-room-3", ("", "r1", "msg")),
    ("cross-room-4", ("r1", "", "msg")),
    ("cross-room-5", ("room-a", "room-b", "note")),
    ("cross-room-6", ("x", "y", "patch")),
]

matrix(COMPOSER_TSX, "m133_composer_write_event_room_scope", (
    "const onWrite = (event: Event) => {",
    "if (detail?.roomId !== roomKey || typeof detail.text !== \"string\" || !detail.text.trim()) return;",
    "onRequestFocus?.();",
), observable_rows(computed_rows(WRITE_EVT_ITEMS, _composer_write_event_model), _composer_write_event_model, WRITE_EVT_FAULTS),
    _composer_write_event_model, WRITE_EVT_FAULTS, gap=280)


def _mobile_capsule_order_model(state, fault):
    control = state
    order = {
        "attachment-dock": 0,
        "mention-trigger": 1,
        "action-trigger": 2,
        "bar-break": 3,
        "composer-intent": 4,
        "composer-mode-note": 5,
        "wb-send": 6,
    }
    if fault == "swap-send-intent":
        order["composer-intent"], order["wb-send"] = order["wb-send"], order["composer-intent"]
    return order[control]


ORDER_FAULTS = ("swap-send-intent",)
ORDER_ITEMS = [
    ("intent-order", "composer-intent"),
    ("send-order", "wb-send"),
]

# ==============================================================================
# 3. frontend/src/components/room/Composer.css
# ==============================================================================

matrix(COMPOSER_CSS, "m133_composer_css_mobile_bar_order", (
    ".wb-composer__bar > .wb-composer__bar-break {",
    "order: 3;",
    ".wb-composer .composer-attachment-dock {",
    "order: 0;",
    ".wb-composer .wb-mention-trigger {",
    "order: 1;",
    ".wb-composer .wb-action-trigger {",
    "order: 2;",
    ".wb-composer .composer-mode-note {",
    "order: 5;",
    ".wb-composer .wb-send,",
    "order: 6;",
), observable_rows(computed_rows(ORDER_ITEMS, _mobile_capsule_order_model), _mobile_capsule_order_model, ORDER_FAULTS),
    _mobile_capsule_order_model, ORDER_FAULTS, gap=1200)


def _touch_target_model(state, fault):
    breakpoint, element = state
    if breakpoint == "desktop":
        return 40 if fault != "shrink-desktop" else 32
    return 44 if fault != "shrink-mobile" else 36


TT_FAULTS = ("shrink-desktop", "shrink-mobile")
TT_ITEMS = [
    (f"{bp}-{el}", (bp, el))
    for bp in ("desktop", "mobile", "tablet")
    for el in ("mention", "actions", "intent", "send", "remove", "open")
]

matrix(COMPOSER_CSS, "m133_composer_css_touch_targets", (
    ".wb-composer .wb-composer-capsule {",
    "min-width: 40px;",
    "height: 40px;",
    ".wb-composer .wb-mention-trigger {",
    "min-width: 44px;",
    "height: 44px;",
    ".wb-composer .wb-action-trigger {",
    "min-width: 44px;",
    "height: 44px;",
), observable_rows(computed_rows(TT_ITEMS, _touch_target_model), _touch_target_model, TT_FAULTS),
    _touch_target_model, TT_FAULTS, gap=5000)


def _pill_ellipsis_model(state, fault):
    kind = state
    if fault == "allow-overflow":
        return ("visible", "clip", "normal")
    return ("hidden", "ellipsis", "nowrap")


ELLIPSIS_FAULTS = ("allow-overflow",)
ELLIPSIS_ITEMS = [
    ("pill-label", "pill"),
    ("att-strong", "strong"),
    ("att-small", "small"),
]

matrix(COMPOSER_CSS, "m133_composer_css_pill_truncation", (
    ".composer-attachment-pill__copy strong {",
    "overflow: hidden;",
    "text-overflow: ellipsis;",
    "white-space: nowrap;",
    ".composer-attachment-pill__copy small {",
    "overflow: hidden;",
    "text-overflow: ellipsis;",
    "white-space: nowrap;",
), observable_rows(computed_rows(ELLIPSIS_ITEMS, _pill_ellipsis_model), _pill_ellipsis_model, ELLIPSIS_FAULTS),
    _pill_ellipsis_model, ELLIPSIS_FAULTS, gap=400)


def _capsule_visual_state_model(state, fault):
    active, disabled = state
    if disabled:
        return (1.0 if fault == "full-opacity-disabled" else 0.48, "default")
    if active:
        return (1.0, "pointer-active")
    return (1.0, "pointer-idle")


CAP_VIS_FAULTS = ("full-opacity-disabled",)
CAP_VIS_ITEMS = [
    ("disabled-idle", (False, True)),
    ("disabled-active", (True, True)),
]

matrix(COMPOSER_CSS, "m133_composer_css_capsule_states", (
    ".wb-composer .wb-composer-capsule--active,",
    '.wb-composer .wb-composer-capsule[data-active="true"] {',
    "background: var(--bg-muted);",
    ".wb-composer .wb-composer-capsule:disabled {",
    "cursor: default;",
    "opacity: 0.48;",
), observable_rows(computed_rows(CAP_VIS_ITEMS, _capsule_visual_state_model), _capsule_visual_state_model, CAP_VIS_FAULTS),
    _capsule_visual_state_model, CAP_VIS_FAULTS, gap=400)


def _css_reduced_motion_model(state, fault):
    reduced = state
    return "none" if (reduced and fault != "keep-transition") else "auto"


RM_FAULTS = ("keep-transition",)
RM_ITEMS = [("reduced-true", True)]

matrix(COMPOSER_CSS, "m133_composer_css_reduced_motion", (
    "@media (prefers-reduced-motion: reduce) {",
    ".composer-pill__remove {",
    "transition: none;",
), observable_rows(computed_rows(RM_ITEMS, _css_reduced_motion_model), _css_reduced_motion_model, RM_FAULTS),
    _css_reduced_motion_model, RM_FAULTS, gap=240)


def _css_mobile_meta_hide_model(state, fault):
    mobile, stat_empty = state
    if mobile and stat_empty and fault != "show-empty-meta":
        return "none"
    return "flex"


META_HIDE_FAULTS = ("show-empty-meta",)
META_HIDE_ITEMS = [("mobile-empty-stat", (True, True))]

matrix(COMPOSER_CSS, "m133_composer_css_mobile_meta_collapse", (
    ".wb-composer__meta:has(.wb-composer__draft-stat:empty) {",
    "display: none;",
), observable_rows(computed_rows(META_HIDE_ITEMS, _css_mobile_meta_hide_model), _css_mobile_meta_hide_model, META_HIDE_FAULTS),
    _css_mobile_meta_hide_model, META_HIDE_FAULTS, gap=240)


def _css_tablet_targets_model(state, fault):
    selector = state
    return 40 if fault == "drop-tablet-44" else 44


TAB_FAULTS = ("drop-tablet-44",)
TAB_ITEMS = [
    ("intent-btn", "intent"),
    ("send-btn", "send"),
    ("mention-btn", "mention"),
    ("action-btn", "action"),
    ("attach-btn", "attach"),
    ("jump-btn", "jump"),
]

matrix(COMPOSER_CSS, "m133_composer_css_tablet_touch_targets", (
    "@media (min-width: 768px) and (max-width: 1023px) {",
    ".wb-room .wb-composer :is(.composer-intent button, .wb-send, .wb-mention-trigger, .wb-action-trigger, .composer-attachment-dock__trigger) {",
    "min-width: 44px;",
    "min-height: 44px;",
    ".wb-room .wb-stream-jump {",
    "min-height: 44px;",
), observable_rows(computed_rows(TAB_ITEMS, _css_tablet_targets_model), _css_tablet_targets_model, TAB_FAULTS),
    _css_tablet_targets_model, TAB_FAULTS, gap=800)


def _css_recovery_layout_model(state, fault):
    mobile, ok = state
    if mobile:
        return "1-col" if fault == "keep-row-mobile" else "2-col-grid"
    return "jade" if ok else "warn"


REC_CSS_FAULTS = ("keep-row-mobile",)
REC_CSS_ITEMS = [
    ("mobile-warn", (True, False)),
    ("mobile-ok", (True, True)),
]

matrix(COMPOSER_CSS, "m133_composer_css_recovery_mobile_grid", (
    "@media (max-width: 767px) {",
    ".composer-recovery {",
    "flex-direction: column;",
    ".composer-recovery__actions {",
    "display: grid;",
    "grid-template-columns: minmax(0, 1fr) minmax(0, 1fr);",
), observable_rows(computed_rows(REC_CSS_ITEMS, _css_recovery_layout_model), _css_recovery_layout_model, REC_CSS_FAULTS),
    _css_recovery_layout_model, REC_CSS_FAULTS, gap=500)


# ==============================================================================
# 4. frontend/src/components/room/RoomPaper.css
# ==============================================================================

def _paper_intent_indicator_model(state, fault):
    intent = state
    if intent == "handoff":
        return "translateX(0)" if fault == "stick-indicator" else "translateX(100%)"
    return "translateX(0)"


IND_FAULTS = ("stick-indicator",)
IND_ITEMS = [("handoff-slides", "handoff")]

matrix(ROOM_PAPER_CSS, "m133_paper_css_intent_slider", (
    ".wb-paper-room .composer-intent::before {",
    "transform: translateX(0);",
    ".wb-paper-room .wb-composer--handoff .composer-intent::before { transform: translateX(100%); }",
), observable_rows(computed_rows(IND_ITEMS, _paper_intent_indicator_model), _paper_intent_indicator_model, IND_FAULTS),
    _paper_intent_indicator_model, IND_FAULTS, gap=400)


def _paper_composer_radius_model(state, fault):
    viewport = state
    if viewport == "mobile":
        return 26 if fault == "keep-desktop-radius" else 24
    return 26


RAD_FAULTS = ("keep-desktop-radius",)
RAD_ITEMS = [("mobile-radius", "mobile")]

matrix(ROOM_PAPER_CSS, "m133_paper_css_composer_radius", (
    ".wb-paper-room .wb-chat .wb-composer {",
    "max-width: var(--composer-max);",
    "border-radius: 26px;",
    ".wb-paper-room .wb-chat .wb-composer { border-radius: 24px; }",
), observable_rows(computed_rows(RAD_ITEMS, _paper_composer_radius_model), _paper_composer_radius_model, RAD_FAULTS),
    _paper_composer_radius_model, RAD_FAULTS, gap=1600)


def _paper_container_hint_model(state, fault):
    width = state
    if width <= 510 and fault != "keep-hint-narrow":
        return "none"
    return "inline"


CONT_FAULTS = ("keep-hint-narrow",)
CONT_ITEMS = [
    ("w-510", 510),
    ("w-480", 480),
    ("w-390", 390),
    ("w-320", 320),
]

matrix(ROOM_PAPER_CSS, "m133_paper_css_container_hint_hide", (
    ".wb-paper-room .wb-composer__bar { container-type: inline-size; }",
    "@container (max-width: 510px) {",
    ".wb-paper-room .wb-composer__bar .wb-composer__hint { display: none; }",
), observable_rows(computed_rows(CONT_ITEMS, _paper_container_hint_model), _paper_container_hint_model, CONT_FAULTS),
    _paper_container_hint_model, CONT_FAULTS, gap=300)


def _paper_ios_input_font_model(state, fault):
    width = state
    if width <= 1023 and fault != "allow-small-font":
        return (44, 16)
    return (40, 14)


IOS_FAULTS = ("allow-small-font",)
IOS_ITEMS = [
    ("w-1023", 1023),
    ("w-768", 768),
    ("w-390", 390),
]

matrix(ROOM_PAPER_CSS, "m133_paper_css_ios_input_zoom_guard", (
    "@media (max-width: 1023px) {",
    ".wb-paper-room .wb-composer .wb-composer__input { min-height: 44px; font-size: max(var(--fs-chat), 16px); }",
), observable_rows(computed_rows(IOS_ITEMS, _paper_ios_input_font_model), _paper_ios_input_font_model, IOS_FAULTS),
    _paper_ios_input_font_model, IOS_FAULTS, gap=240)


def _paper_checklist_pane_model(state, fault):
    is_open = state
    if is_open:
        return 0 if fault == "zero-when-open" else 352
    return 0


PANE_FAULTS = ("zero-when-open",)
PANE_ITEMS = [("pane-open", True)]

matrix(ROOM_PAPER_CSS, "m133_paper_css_checklist_pane_width", (
    ".wb-checklist-pane {",
    "width: 0;",
    '.wb-checklist-pane[data-open="true"] { width: 352px; }',
), observable_rows(computed_rows(PANE_ITEMS, _paper_checklist_pane_model), _paper_checklist_pane_model, PANE_FAULTS),
    _paper_checklist_pane_model, PANE_FAULTS, gap=360)


def _paper_reduced_motion_model(state, fault):
    target = state
    return "running" if fault == "keep-animation" else "none"


PRM_FAULTS = ("keep-animation",)
PRM_ITEMS = [
    ("pane", "pane"),
    ("indicator", "indicator"),
    ("drawer", "drawer"),
]

matrix(ROOM_PAPER_CSS, "m133_paper_css_reduced_motion", (
    "@media (prefers-reduced-motion: reduce) {",
    ".wb-checklist-pane, .wb-paper-room .composer-intent::before { transition: none; }",
    ".wb-checklist-drawer { animation: none; }",
), observable_rows(computed_rows(PRM_ITEMS, _paper_reduced_motion_model), _paper_reduced_motion_model, PRM_FAULTS),
    _paper_reduced_motion_model, PRM_FAULTS, gap=240)


def _paper_mobile_header_model(state, fault):
    item = state
    if fault == "show-mobile-noise":
        return "visible"
    return "hidden"


MH_FAULTS = ("show-mobile-noise",)
MH_ITEMS = [
    ("inspector-pill", "pill"),
    ("encryption-badge", "badge"),
    ("back-button", "back"),
    ("hint", "hint"),
]

matrix(ROOM_PAPER_CSS, "m133_paper_css_mobile_header_compact", (
    ".wb-paper-room .wb-inspector-status-pill-wrap { display: none; }",
    ".wb-paper-room .wb-room-head__title .wb-encryption__badge { display: none; }",
    ".wb-paper-room .wb-room-head .wb-room-back { display: none; }",
), observable_rows(computed_rows(MH_ITEMS, _paper_mobile_header_model), _paper_mobile_header_model, MH_FAULTS),
    _paper_mobile_header_model, MH_FAULTS, gap=700)


def _paper_mobile_bar_targets_model(state, fault):
    return 40 if fault == "shrink-paper-mobile-target" else 44


PMT_FAULTS = ("shrink-paper-mobile-target",)
PMT_ITEMS = [
    ("intent-btn", "intent"),
    ("send-btn", "send"),
    ("mention-trigger", "mention"),
    ("action-trigger", "action"),
    ("attachment-dock", "attachment"),
]

matrix(ROOM_PAPER_CSS, "m133_paper_css_mobile_composer_targets", (
    "@media (max-width: 767px) {",
    ".wb-paper-room .wb-composer :is(.composer-intent button, .wb-send, .wb-mention-trigger, .wb-action-trigger, .composer-attachment-dock__trigger) { min-width: 44px; min-height: 44px; }",
), observable_rows(computed_rows(PMT_ITEMS, _paper_mobile_bar_targets_model), _paper_mobile_bar_targets_model, PMT_FAULTS),
    _paper_mobile_bar_targets_model, PMT_FAULTS, gap=1500)


def _paper_mobile_stream_padding_model(state, fault):
    return 0 if fault == "drop-fade-clearance" else 56


PAD_FAULTS = ("drop-fade-clearance",)
PAD_ITEMS = [("mobile-bottom-pad", "mobile")]

matrix(ROOM_PAPER_CSS, "m133_paper_css_mobile_stream_clearance", (
    ".wb-room.wb-paper-room .wb-chat .wb-stream__inner { padding-bottom: 56px; }",
), observable_rows(computed_rows(PAD_ITEMS, _paper_mobile_stream_padding_model), _paper_mobile_stream_padding_model, PAD_FAULTS),
    _paper_mobile_stream_padding_model, PAD_FAULTS, gap=240)


# Extra cross-product matrices on composerCapsules.ts for full boundary saturation
def _describe_attachment_ext_matrix_model(state, fault):
    ext, byte_size = state
    kind = _classify(f"sample.{ext}", "")
    if fault == "collapse-all-file":
        kind = "file"
    safe_sz = byte_size if fault == "allow-neg-size" else _safe_bytes(byte_size)
    return (kind, KIND_LABELS[kind], safe_sz)


EXT_MAT_FAULTS = ("collapse-all-file", "allow-neg-size")
EXT_MAT_ITEMS = [
    (f"{e}-b{b}", (e, b))
    for e in ("png", "webp", "svg", "ts", "tsx", "py", "diff", "pdf", "md", "csv")
    for b in (-1, 0, 1.9, 1024, 65536)
]

matrix(CAPSULES_TS, "m133_capsules_attachment_ext_size_cross", (
    "const IMAGE_EXTS = new Set([",
    "const CODE_EXTS = new Set([",
    "const DOC_EXTS = new Set([",
    "const ATTACHMENT_KIND_LABELS: Record<ComposerAttachmentKind, string> = {",
), observable_rows(computed_rows(EXT_MAT_ITEMS, _describe_attachment_ext_matrix_model), _describe_attachment_ext_matrix_model, EXT_MAT_FAULTS),
    _describe_attachment_ext_matrix_model, EXT_MAT_FAULTS, gap=1200)


def _capsule_disabled_matrix_model(state, fault):
    intent, disabled, mention_open, cmd_open = state
    m = mention_open if fault == "leak-mention" else (mention_open and not disabled)
    c = cmd_open if fault == "leak-cmd" else (cmd_open and not disabled)
    return (m, c, "交给助手做" if intent == "handoff" else "只聊天")


CAP_DIS_FAULTS = ("leak-mention", "leak-cmd")
CAP_DIS_ITEMS = [
    (f"{i}-d{int(d)}-m{int(m)}-c{int(c)}", (i, d, m, c))
    for i in ("chat", "handoff")
    for d in (True,)
    for m in (False, True)
    for c in (False, True)
]

matrix(CAPSULES_TS, "m133_capsules_disabled_blocks_active_flags", (
    "export function computeComposerCapsuleState(input: {",
    "mentionActive: !input.disabled && input.hasMentionMenu,",
    "actionsActive: !input.disabled && input.hasCommandMenu,",
), observable_rows(computed_rows(CAP_DIS_ITEMS, _capsule_disabled_matrix_model), _capsule_disabled_matrix_model, CAP_DIS_FAULTS),
    _capsule_disabled_matrix_model, CAP_DIS_FAULTS, gap=360)


def _composer_command_handoff_toggle_model(state, fault):
    current = state
    if fault == "stick-handoff":
        return "handoff"
    return "chat" if current == "handoff" else "handoff"


TOGGLE_FAULTS = ("stick-handoff",)
TOGGLE_ITEMS = [("handoff-to-chat", "handoff")]

matrix(COMPOSER_TSX, "m133_composer_handoff_command_toggle", (
    'if (commandMatch.command.type === "intent.handoff") {',
    'setIntent((current) => current === "handoff" ? "chat" : "handoff");',
    "cleanup();",
), observable_rows(computed_rows(TOGGLE_ITEMS, _composer_command_handoff_toggle_model), _composer_command_handoff_toggle_model, TOGGLE_FAULTS),
    _composer_command_handoff_toggle_model, TOGGLE_FAULTS, gap=240)


def _composer_active_index_wrap_model(state, fault):
    index, length, direction = state
    if length == 0:
        return 0
    if fault == "no-wrap":
        return max(0, min(length - 1, index + direction))
    return (index + direction + length) % length


WRAP_FAULTS = ("no-wrap",)
WRAP_ITEMS = [
    ("wrap-forward-3", (2, 3, 1)),
    ("wrap-back-3", (0, 3, -1)),
    ("wrap-forward-5", (4, 5, 1)),
    ("wrap-back-5", (0, 5, -1)),
    ("wrap-forward-2", (1, 2, 1)),
    ("wrap-back-2", (0, 2, -1)),
    ("wrap-forward-10", (9, 10, 1)),
    ("wrap-back-10", (0, 10, -1)),
]

matrix(COMPOSER_TSX, "m133_composer_command_index_wrap", (
    'const direction = action === "next" ? 1 : -1;',
    "setCommandActiveIndex((commandActiveIndex + direction + commandMatches.length) % commandMatches.length);",
), observable_rows(computed_rows(WRAP_ITEMS, _composer_active_index_wrap_model), _composer_active_index_wrap_model, WRAP_FAULTS),
    _composer_active_index_wrap_model, WRAP_FAULTS, gap=240)


def _composer_online_agents_all_chip_model(state, fault):
    count = state
    return (count >= 1) if fault == "show-all-for-one" else (count >= 2)


ALL_CHIP_FAULTS = ("show-all-for-one",)
ALL_CHIP_ITEMS = [("one-agent", 1)]

matrix(COMPOSER_TSX, "m133_composer_all_chip_requires_two_agents", (
    "{onlineAgents.length >= 2 && (",
    'className="mention-btn mention-btn--all"',
    'onClick={() => insertMention("全体")}',
), observable_rows(computed_rows(ALL_CHIP_ITEMS, _composer_online_agents_all_chip_model), _composer_online_agents_all_chip_model, ALL_CHIP_FAULTS),
    _composer_online_agents_all_chip_model, ALL_CHIP_FAULTS, gap=240)


def _composer_menu_keys_esc_model(state, fault):
    has_picker, key = state
    if has_picker and key == "Escape" and fault != "skip-esc-dismiss":
        return "dismiss-picker"
    return "position-suppress-only"


ESC_FAULTS = ("skip-esc-dismiss",)
ESC_ITEMS = [("picker-esc", (True, "Escape"))]

matrix(COMPOSER_TSX, "m133_composer_escape_dismisses_picker", (
    'if (hasPicker && e.key === "Escape") setDismissed(true);',
    "setMenuDismissedAt({ text: e.currentTarget.value, cursor: e.currentTarget.selectionStart });",
), observable_rows(computed_rows(ESC_ITEMS, _composer_menu_keys_esc_model), _composer_menu_keys_esc_model, ESC_FAULTS),
    _composer_menu_keys_esc_model, ESC_FAULTS, gap=240)


def _composer_clear_draft_race_guard_model(state, fault):
    active_matches, draft_matches, text_matches = state
    if not active_matches and fault != "ignore-room-change":
        return "skip"
    if not draft_matches and fault != "ignore-draft-change":
        return "skip"
    if not text_matches and fault != "overwrite-newer-text":
        return "clear-meta-only"
    return "clear-all"


RACE_FAULTS = ("ignore-room-change", "ignore-draft-change", "overwrite-newer-text")
RACE_ITEMS = [
    (f"ar{int(ar)}-dm{int(dm)}-tm{int(tm)}", (ar, dm, tm))
    for ar in (False, True)
    for dm in (False, True)
    for tm in (False, True)
]

matrix(COMPOSER_TSX, "m133_composer_send_settlement_race_guard", (
    "if (activeRoomKey.current !== sendRoomKey) return;",
    'if (result === "sent" && sendingDraft === draftRef.current) {',
    "if (draftTextRef.current === visibleText) {",
    'saveDraft("");',
    "setInputState(EMPTY_INPUT);",
), observable_rows(computed_rows(RACE_ITEMS, _composer_clear_draft_race_guard_model), _composer_clear_draft_race_guard_model, RACE_FAULTS),
    _composer_clear_draft_race_guard_model, RACE_FAULTS, gap=360)


def _composer_attachment_dock_disabled_model(state, fault):
    disabled, encrypted = state
    return disabled if fault == "ignore-encrypted-gate" else (disabled or not encrypted)


DOCK_FAULTS = ("ignore-encrypted-gate",)
DOCK_ITEMS = [
    ("enabled-unenc", (False, False)),
]

matrix(COMPOSER_TSX, "m133_composer_attachment_dock_encrypted_gate", (
    '<ComposerAttachmentDock key={roomKey || "roomless"} disabled={disabled || !encrypted} onReady={attachmentReady} triggerRef={attachmentTriggerRef} />',
), observable_rows(computed_rows(DOCK_ITEMS, _composer_attachment_dock_disabled_model), _composer_attachment_dock_disabled_model, DOCK_FAULTS),
    _composer_attachment_dock_disabled_model, DOCK_FAULTS, gap=240)


def _composer_remove_text_range_model(state, fault):
    text, start, end = state
    if fault == "off-by-one-end":
        return text[:start] + text[end + 1:]
    return text[:start] + text[end:]


REM_RANGE_FAULTS = ("off-by-one-end",)
REM_RANGE_ITEMS = [
    ("cut-prefix", ("@bot hello", 0, 4)),
    ("cut-mid", ("hi @bot ok", 3, 7)),
    ("cut-suffix", ("hi @bot", 3, 7)),
    ("cut-single", ("abc", 1, 2)),
    ("cut-empty", ("hello", 2, 2)),
    ("cut-slash", ("/handoff next", 0, 8)),
]

matrix(COMPOSER_TSX, "m133_composer_remove_text_range", (
    "function removeTextRange(text: string, start: number, end: number): string {",
    "return text.slice(0, start) + text.slice(end);",
), observable_rows(computed_rows(REM_RANGE_ITEMS, _composer_remove_text_range_model), _composer_remove_text_range_model, REM_RANGE_FAULTS),
    _composer_remove_text_range_model, REM_RANGE_FAULTS, gap=240)


def _composer_close_recovery_guard_model(state, fault):
    save_ok = state
    if save_ok or fault == "dismiss-without-save":
        return "none"
    return "keep"


CLOSE_REC_FAULTS = ("dismiss-without-save",)
CLOSE_REC_ITEMS = [("save-failed-keeps-banner", False)]

matrix(COMPOSER_TSX, "m133_composer_close_recovery_requires_save", (
    "const closeRecovery = () => {",
    'if (saveDraft(inputRef.current?.value ?? text)) setRecovery({ kind: "none" });',
), observable_rows(computed_rows(CLOSE_REC_ITEMS, _composer_close_recovery_guard_model), _composer_close_recovery_guard_model, CLOSE_REC_FAULTS),
    _composer_close_recovery_guard_model, CLOSE_REC_FAULTS, gap=240)


def _composer_send_aria_label_model(state, fault):
    sending, intent = state
    if sending and fault != "ignore-sending-label":
        return "发送中"
    return "交办" if intent == "handoff" else "发送"


SEND_ARIA_FAULTS = ("ignore-sending-label",)
SEND_ARIA_ITEMS = [
    ("sending-chat", (True, "chat")),
    ("sending-handoff", (True, "handoff")),
]

matrix(COMPOSER_TSX, "m133_composer_send_aria_label", (
    'aria-label={sending ? "发送中" : intent === "handoff" ? "交办" : "发送"}',
    "aria-busy={sending || undefined}",
), observable_rows(computed_rows(SEND_ARIA_ITEMS, _composer_send_aria_label_model), _composer_send_aria_label_model, SEND_ARIA_FAULTS),
    _composer_send_aria_label_model, SEND_ARIA_FAULTS, gap=240)


def _composer_add_recipient_dedupe_model(state, fault):
    existing_keys, new_key = state
    if new_key in existing_keys and fault != "allow-dup-append":
        return existing_keys
    return existing_keys + (new_key,)


ADD_REC_FAULTS = ("allow-dup-append",)
ADD_REC_ITEMS = [
    ("dup-first", (("a", "b"), "a")),
    ("dup-second", (("a", "b"), "b")),
    ("dup-singleton", (("quick:codex",), "quick:codex")),
    ("dup-all", (("all", "u1"), "all")),
]

matrix(COMPOSER_TSX, "m133_composer_add_recipient_dedupe", (
    "const addRecipient = (recipient: RecipientRef) => {",
    "previous.some((item) => item.key === recipient.key) ? previous : [...previous, recipient]",
), observable_rows(computed_rows(ADD_REC_ITEMS, _composer_add_recipient_dedupe_model), _composer_add_recipient_dedupe_model, ADD_REC_FAULTS),
    _composer_add_recipient_dedupe_model, ADD_REC_FAULTS, gap=240)


def _composer_choose_disabled_candidate_model(state, fault):
    has_mention, item_disabled = state
    if (not has_mention or item_disabled) and fault != "allow-disabled-mention":
        return "ignored"
    return "selected"


CHOOSE_FAULTS = ("allow-disabled-mention",)
CHOOSE_ITEMS = [
    ("disabled-with-mention", (True, True)),
    ("disabled-no-mention", (False, True)),
]

matrix(COMPOSER_TSX, "m133_composer_choose_ignores_disabled_mention", (
    "const choose = (item: MentionCandidate) => {",
    "if (!mention || item.disabled) return;",
    "addRecipient(recipientRefFromMentionCandidate(item));",
), observable_rows(computed_rows(CHOOSE_ITEMS, _composer_choose_disabled_candidate_model), _composer_choose_disabled_candidate_model, CHOOSE_FAULTS),
    _composer_choose_disabled_candidate_model, CHOOSE_FAULTS, gap=240)


def run_checks(*, mutate: bool = False):
    return [case.run(MODEL, mutate=mutate) for case in CHECKS]
