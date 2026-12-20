"""Shared bounded JSON shape checks for HTTP, WebSocket, and JSON-RPC inputs."""
from __future__ import annotations

from decimal import Decimal
import math
import re

MAX_JSON_DEPTH = 32
MAX_HTTP_JSON_BODY_BYTES = 1024 * 1024


def _check_max_depth(max_depth: int) -> None:
    if isinstance(max_depth, bool) or not isinstance(max_depth, int) or max_depth < 0:
        raise ValueError("max_depth must be a non-negative integer")


def json_depth_exceeded(source: str | bytes | bytearray, max_depth: int = MAX_JSON_DEPTH) -> bool:
    """Lexically bound nested arrays/objects without allocating the parsed value."""
    _check_max_depth(max_depth)
    if isinstance(source, str):
        data = source.encode("utf-8", "surrogatepass")
    else:
        data = bytes(source)
    depth = 0
    in_string = False
    escaped = False
    for byte in data:
        if in_string:
            if escaped:
                escaped = False
            elif byte == 0x5C:
                escaped = True
            elif byte == 0x22:
                in_string = False
            continue
        if byte == 0x22:
            in_string = True
        elif byte in (0x5B, 0x7B):
            depth += 1
            if depth > max_depth:
                return True
        elif byte in (0x5D, 0x7D):
            depth = max(0, depth - 1)
    return False


def json_text_has_forbidden_escape(source: str | bytes | bytearray) -> bool:
    """Detect escaped NUL or unpaired UTF-16 surrogate halves before JSON parsing."""
    data = source.encode("utf-8", "surrogatepass") if isinstance(source, str) else bytes(source)
    lowered = data.lower()
    # Raw NUL also blocks UTF-16/32 from bypassing the byte-oriented checks.
    if b"\x00" in data:
        return True
    # Reject raw unpaired UTF-16 surrogate code points (str or CESU-8 bytes).
    if isinstance(source, str) and any(0xD800 <= ord(ch) <= 0xDFFF for ch in source):
        return True
    for i in range(len(data) - 2):
        if data[i] == 0xED and 0xA0 <= data[i + 1] <= 0xBF and 0x80 <= data[i + 2] <= 0xBF:
            return True
    escapes = []
    pos = 0
    while pos + 6 <= len(lowered):
        if lowered[pos:pos + 2] != b"\\u":
            pos += 1
            continue
        slashes = 0
        cursor = pos - 1
        while cursor >= 0 and lowered[cursor] == 0x5C:
            slashes += 1
            cursor -= 1
        try:
            value = int(lowered[pos + 2:pos + 6], 16)
        except ValueError:
            pos += 2
            continue
        if slashes % 2 == 0:
            escapes.append((pos, value))
        pos += 6
    index = 0
    while index < len(escapes):
        pos, value = escapes[index]
        if value == 0:
            return True
        if 0xD800 <= value <= 0xDBFF:
            if (
                index + 1 < len(escapes)
                and escapes[index + 1][0] == pos + 6
                and 0xDC00 <= escapes[index + 1][1] <= 0xDFFF
            ):
                index += 2
                continue
            return True
        if 0xDC00 <= value <= 0xDFFF:
            return True
        index += 1
    return False


_JSON_NONDECIMAL_CONSTANT_RE = re.compile(rb"NaN|-?Infinity")
_JSON_SIGNED_NONDECIMAL_RE = re.compile(rb"[+-]NaN|\+Infinity")
_JSON_NUMBER_RE = re.compile(rb"-?(?:0|[1-9][0-9]*)(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?")


def _json_outside_strings(data: bytes) -> bytes:
    outside = bytearray()
    in_string = False
    escaped = False
    for byte in data:
        if in_string:
            if escaped:
                escaped = False
            elif byte == 0x5C:
                escaped = True
            elif byte == 0x22:
                in_string = False
            continue
        if byte == 0x22:
            in_string = True
            continue
        outside.append(byte)
    return bytes(outside)


def json_text_has_nonfinite_number(source: str | bytes | bytearray) -> bool:
    """Detect Python-only JSON constants or decimal/exponent overflow before parsing."""
    data = source.encode("utf-8", "surrogatepass") if isinstance(source, str) else bytes(source)
    outside = _json_outside_strings(data)
    if _JSON_NONDECIMAL_CONSTANT_RE.search(outside):
        return True
    if _JSON_SIGNED_NONDECIMAL_RE.search(outside):
        return True
    for match in _JSON_NUMBER_RE.finditer(outside):
        token = match.group(0)
        if b"." not in token and b"e" not in token.lower():
            continue
        try:
            if not math.isfinite(float(token)):
                return True
        except (OverflowError, ValueError):
            return True
    return False


def _is_nonfinite_extra_number(node: object) -> bool:
    if isinstance(node, Decimal):
        return not node.is_finite()
    if isinstance(node, complex):
        return not (math.isfinite(node.real) and math.isfinite(node.imag))
    return False


def json_tree_has_nonfinite_number(value: object) -> bool:
    """Whether a parsed JSON tree contains NaN or an infinity."""
    stack: list[object] = [value]
    seen_containers: set[int] = set()
    while stack:
        node = stack.pop()
        if isinstance(node, float):
            if not math.isfinite(node):
                return True
        elif isinstance(node, dict):
            identity = id(node)
            if identity in seen_containers:
                continue
            seen_containers.add(identity)
            stack.extend(node.keys())
            stack.extend(node.values())
        elif isinstance(node, (list, tuple, set, frozenset)):
            identity = id(node)
            if identity in seen_containers:
                continue
            seen_containers.add(identity)
            stack.extend(node)
        elif _is_nonfinite_extra_number(node):
            return True
    return False
