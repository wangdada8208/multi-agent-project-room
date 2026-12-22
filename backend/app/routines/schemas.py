"""Room Routines definition validation + preset constants (Wave 128B, 0 migrations).

Definitions live in ``rooms.settings_json["routines"]`` (array, <=4 per room).
A definition only ever carries a short, user-confirmed instruction template
(<=240 chars, same class as ``team_config_markdown``) — never message bodies.
Preset prompts are backend constants: the client sends only ``preset_id`` so
no free-form long text can be smuggled onto the Hub through a preset.
"""
from __future__ import annotations

import re
import unicodedata

from fastapi import HTTPException

from app.core.text import (
    has_invisible_metadata_chars,
    has_visually_blank_chars,
    is_invisible_unicode_modifier,
)

MAX_ROUTINES_PER_ROOM = 4
MAX_ROUTINE_ID_CHARS = 36
MAX_ROUTINE_NAME_CHARS = 40
MAX_SEAT_REF_CHARS = 64
MAX_PROMPT_TEMPLATE_CHARS = 240
MAX_RUNS_PER_DAY_CEILING = 24
DEFAULT_MAX_RUNS_PER_DAY = 3

CADENCE_KINDS = frozenset({"daily", "weekdays", "weekly", "interval_hours"})
ROUTINE_MODES = frozenset({"execute", "monitor"})
OUTPUT_KINDS = frozenset({"conclusion", "checklist"})

# Backend-constant preset prompts (ids shared with the frontend preset cards).
# Rendered server-side with {date} / {room_name} placeholders only.
PRESET_PROMPTS: dict[str, str] = {
    "morning_digest": "请汇总本房间昨天的进展，列出待办与结论（{date}）。",
    "stall_reminder": "请检查本房间停滞的车道，说明停在哪一步并给出下一步（{date}）。",
    "friday_review": "请复盘本周的交付与未决事项，列出下周建议（{date}）。",
}

# Monitor-mode dispatch prompt: a fixed backend constant. Only metadata
# counts are interpolated — never any message body.
MONITOR_PROMPT_TEMPLATE = (
    "请检查并汇报变化：待拍板 {pending_approvals} 项，"
    "新增加入申请 {pending_applications} 项，房间动态 {activity_count} 条。"
)

_ROUTINE_KEYS = frozenset({
    "id", "name", "seat_ref", "preset_id", "prompt_template", "cadence",
    "mode", "enabled", "max_runs_per_day", "output_kind",
})
_CADENCE_KEYS = frozenset({"kind", "hour", "weekday", "interval_hours"})


def _reject(detail: str) -> HTTPException:
    return HTTPException(status_code=422, detail=detail)


def _is_int(value) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


_JOINERS = frozenset({"\u200c", "\u200d"})
_FORBIDDEN_CATEGORIES = frozenset({"Cc", "Cf", "Cs", "Zl", "Zp"})


def _has_forbidden_control(value: str, *, allow_newline: bool = False) -> bool:
    """True for controls, format chars, or blank glyphs invalid in metadata.

    ``\\t\\n\\r`` stay allowed when ``allow_newline`` (multi-line templates);
    ZWJ/ZWNJ joiners stay allowed everywhere (legitimate emoji/script text).
    """
    for char in value:
        if char in _JOINERS or (allow_newline and char in "\t\n\r"):
            continue
        if unicodedata.category(char) in _FORBIDDEN_CATEGORIES:
            return True
    return has_visually_blank_chars(value)


def _is_clean_identifier(value, max_chars: int) -> bool:
    if isinstance(max_chars, bool) or not isinstance(max_chars, int) or max_chars < 1:
        return False
    return (
        isinstance(value, str)
        and bool(value.strip())
        and value == value.strip()
        and len(value) <= max_chars
        and not _has_forbidden_control(value)
        and not has_invisible_metadata_chars(value)
    )


def validate_cadence(value) -> dict:
    """Validate one cadence object (closed field set, per-kind requirements)."""
    if not isinstance(value, dict):
        raise _reject("routines[].cadence must be an object")
    if any(not isinstance(k, str) or k not in _CADENCE_KEYS for k in value):
        raise _reject("routines[].cadence contains unsupported keys")
    kind = value.get("kind")
    if not isinstance(kind, str) or kind not in CADENCE_KINDS:
        raise _reject("routines[].cadence.kind is invalid")
    hour = value.get("hour")
    weekday = value.get("weekday")
    interval = value.get("interval_hours")
    if kind in ("daily", "weekdays", "weekly"):
        if not _is_int(hour) or not 0 <= hour <= 23:
            raise _reject("routines[].cadence.hour must be 0-23 for daily/weekdays/weekly")
    elif hour is not None:
        raise _reject("routines[].cadence.hour is not allowed for interval_hours")
    if kind == "weekly":
        if not _is_int(weekday) or not 0 <= weekday <= 6:
            raise _reject("routines[].cadence.weekday must be 0-6 for weekly")
    elif weekday is not None:
        raise _reject("routines[].cadence.weekday is only allowed for weekly")
    if kind == "interval_hours":
        if not _is_int(interval) or not 1 <= interval <= 168:
            raise _reject("routines[].cadence.interval_hours must be 1-168")
    elif interval is not None:
        raise _reject("routines[].cadence.interval_hours is only allowed for interval_hours")
    return value


def validate_routines(value) -> list:
    """Validate the ``routines`` settings value. Closed sets, bounded sizes.

    Raises 422 on any violation; callers must not write anything when this
    raises (settings PATCH validates before assigning, so the stored
    settings_json and settings_version stay untouched).
    """
    if not isinstance(value, list):
        raise _reject("routines must be a list")
    if len(value) > MAX_ROUTINES_PER_ROOM:
        raise _reject("routines exceeds the per-room limit")
    seen_ids: set[str] = set()
    for item in value:
        if not isinstance(item, dict):
            raise _reject("routines[] must be an object")
        if any(not isinstance(k, str) or k not in _ROUTINE_KEYS for k in item):
            raise _reject("routines[] contains unsupported keys")
        rid = item.get("id")
        if not _is_clean_identifier(rid, MAX_ROUTINE_ID_CHARS):
            raise _reject("routines[].id must be a bounded non-empty string")
        if rid in seen_ids:
            raise _reject("routines[].id must be unique per room")
        seen_ids.add(rid)
        name = item.get("name")
        if (
            not isinstance(name, str)
            or not name.strip()
            or len(name) > MAX_ROUTINE_NAME_CHARS
            or _has_forbidden_control(name)
            or all(ch.isspace() or is_invisible_unicode_modifier(ch) or ch in ("\u200c", "\u200d") for ch in name)
        ):
            raise _reject("routines[].name must be a bounded non-empty string")
        seat_ref = item.get("seat_ref")
        if not _is_clean_identifier(seat_ref, MAX_SEAT_REF_CHARS):
            raise _reject("routines[].seat_ref must be a bounded non-empty string")
        preset_id = item.get("preset_id")
        if preset_id is not None and (not isinstance(preset_id, str) or preset_id not in PRESET_PROMPTS):
            raise _reject("routines[].preset_id is not a known preset")
        template = item.get("prompt_template")
        if template is not None:
            if (
                not isinstance(template, str)
                or not template.strip()
                or len(template) > MAX_PROMPT_TEMPLATE_CHARS
                or "\0" in template
                or _has_forbidden_control(template, allow_newline=True)
                or all(ch.isspace() or is_invisible_unicode_modifier(ch) or ch in ("\u200c", "\u200d") for ch in template)
            ):
                raise _reject("routines[].prompt_template must be a short bounded string")
        if preset_id is None and template is None:
            raise _reject("routines[] needs preset_id or prompt_template")
        if "cadence" not in item:
            raise _reject("routines[].cadence is required")
        validate_cadence(item["cadence"])
        mode = item.get("mode")
        if not isinstance(mode, str) or mode not in ROUTINE_MODES:
            raise _reject("routines[].mode must be execute or monitor")
        enabled = item.get("enabled", True)
        if not isinstance(enabled, bool):
            raise _reject("routines[].enabled must be a boolean")
        max_runs = item.get("max_runs_per_day", DEFAULT_MAX_RUNS_PER_DAY)
        if not _is_int(max_runs) or not 1 <= max_runs <= MAX_RUNS_PER_DAY_CEILING:
            raise _reject("routines[].max_runs_per_day must be 1-24")
        output_kind = item.get("output_kind", "conclusion")
        if not isinstance(output_kind, str) or output_kind not in OUTPUT_KINDS:
            raise _reject("routines[].output_kind is invalid")
    return value


def effective_prompt_template(routine: dict) -> str:
    """Custom template wins; otherwise the backend preset constant."""
    template = routine.get("prompt_template")
    if template:
        return template
    return PRESET_PROMPTS[routine["preset_id"]]


_PROMPT_PLACEHOLDER_RE = re.compile(r"\{(?:room_name|date)\}")


def render_prompt(template: str, *, room_name: str, slot_date: str) -> str:
    """Render only {date}/{room_name} in a single pass; substituted values stay literal."""
    if not all(isinstance(v, str) for v in (template, room_name, slot_date)):
        raise ValueError("render_prompt inputs must be strings")
    replacements = {"{room_name}": room_name, "{date}": slot_date}
    return _PROMPT_PLACEHOLDER_RE.sub(lambda m: replacements[m.group(0)], template)
