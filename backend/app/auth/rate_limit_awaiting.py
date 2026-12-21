"""Bytecode-based sync/async caller detection for rate-limit compatibility."""
from __future__ import annotations

import bisect
from collections import OrderedDict
import dis
import inspect
from typing import Any

# Await detection (dual async/sync dispatch)
# ---------------------------------------------------------------------------

_CODE_INSTRUCTIONS_CACHE: OrderedDict[Any, list[tuple[int, str]]] = OrderedDict()
_CODE_INSTRUCTIONS_CACHE_LIMIT = 512


def _caller_is_awaiting() -> bool:
    """True when the caller of a public helper awaits the returned value.

    The public helpers call this directly, so the frame that matters is two
    levels up (this function -> public helper -> caller).  When the caller
    awaits, the bytecode immediately after the call is ``GET_AWAITABLE`` or
    ``SEND``; otherwise the call was made synchronously.
    """
    frame = inspect.currentframe()
    try:
        if frame is None or frame.f_back is None or frame.f_back.f_back is None:
            return False
        caller = frame.f_back.f_back
        code = caller.f_code
        instructions = _CODE_INSTRUCTIONS_CACHE.get(code)
        if instructions is not None:
            _CODE_INSTRUCTIONS_CACHE.move_to_end(code)
        else:
            instructions = [
                (instruction.offset, instruction.opname)
                for instruction in dis.get_instructions(code)
                if not instruction.opname.startswith("CACHE")
            ]
            while len(_CODE_INSTRUCTIONS_CACHE) >= _CODE_INSTRUCTIONS_CACHE_LIMIT:
                _CODE_INSTRUCTIONS_CACHE.popitem(last=False)
            _CODE_INSTRUCTIONS_CACHE[code] = instructions
        if not isinstance(caller.f_lasti, int) or isinstance(caller.f_lasti, bool) or caller.f_lasti < 0:
            return False
        # Sorts after any real opname, so bisect lands on the first instruction
        # strictly after the call site.
        index = bisect.bisect_right(instructions, (caller.f_lasti, "￿"))
        if index >= len(instructions):
            return False
        return instructions[index][1] in ("GET_AWAITABLE", "SEND")
    except Exception:
        return False
    finally:
        del frame
