"""Loop-local PostgreSQL wakeup fan-out for A2A SSE subscribers."""
from __future__ import annotations

import asyncio
import logging
import math
import weakref

import anyio
from contextlib import asynccontextmanager

from sqlalchemy.engine import make_url

from app.chat.pg_wakeup import PgWakeup

logger = logging.getLogger(__name__)


def _validate_wakeup_timeout(timeout: float) -> float:
    if (
        isinstance(timeout, bool)
        or not isinstance(timeout, (int, float))
        or not math.isfinite(timeout)
        or timeout < 0
    ):
        raise ValueError("timeout must be a non-negative finite number")
    return float(timeout)


class NullWakeupSubscription:
    async def wait(self, timeout: float) -> bool:
        timeout = _validate_wakeup_timeout(timeout)
        await asyncio.sleep(timeout)
        return False


class WakeupSubscription:
    def __init__(self):
        self._queue = asyncio.Queue(maxsize=1)

    def notify(self) -> None:
        try:
            self._queue.put_nowait(True)
        except asyncio.QueueFull:
            pass

    async def wait(self, timeout: float) -> bool:
        timeout = _validate_wakeup_timeout(timeout)
        try:
            await asyncio.wait_for(self._queue.get(), timeout)
            return True
        except asyncio.TimeoutError:
            return False


class A2ASSEWakeupBus:
    def __init__(self, database_url):
        self._wakeup = PgWakeup(database_url, callback_timeout=1.0)
        self._subscribers: dict[str, set[WakeupSubscription]] = {}
        self._lock = asyncio.Lock()
        self._started = False

    async def subscribe(self, room_id: str) -> WakeupSubscription:
        subscription = WakeupSubscription()
        async with self._lock:
            if not self._started:
                await self._wakeup.start(self._on_hint, self._on_reconcile)
                self._started = True
            self._subscribers.setdefault(room_id, set()).add(subscription)
        loop = asyncio.get_running_loop()
        deadline = loop.time() + 0.5
        while not self._wakeup.listening and loop.time() < deadline:
            await asyncio.sleep(0.005)
        return subscription

    async def unsubscribe(self, room_id: str, subscription: WakeupSubscription) -> None:
        async with self._lock:
            subscribers = self._subscribers.get(room_id)
            if subscribers is not None:
                subscribers.discard(subscription)
                if not subscribers:
                    self._subscribers.pop(room_id, None)
            if not self._subscribers and self._started:
                self._started = False
                await self._wakeup.stop()

    async def _on_hint(self, hint) -> None:
        if hint is None or not hasattr(hint, "kind") or not _is_valid_wakeup_room_id(getattr(hint, "id", None)):
            return
        if hint.kind != "room":
            return
        async with self._lock:
            targets = list(self._subscribers.get(hint.id, ()))
        for target in targets:
            target.notify()

    async def _on_reconcile(self) -> None:
        return None


_loop_buses = weakref.WeakKeyDictionary()


def session_database_url(db):
    bind = getattr(db, "bind", None)
    url = getattr(bind, "url", None)
    if url is not None:
        return url
    try:
        bind = db.get_bind()
    except Exception:
        return None
    return getattr(bind, "url", None)


def _buses_for_current_loop():
    loop = asyncio.get_running_loop()
    return _loop_buses.setdefault(loop, {})


@asynccontextmanager
async def task_wakeup_subscription(database_url, room_id):
    if database_url is None or not room_id:
        yield NullWakeupSubscription()
        return
    try:
        url = make_url(database_url)
    except Exception:
        yield NullWakeupSubscription()
        return
    if url.get_backend_name() not in {"postgresql", "postgres"}:
        yield NullWakeupSubscription()
        return
    key = url.render_as_string(hide_password=False)
    buses = _buses_for_current_loop()
    bus = buses.get(key)
    if bus is None:
        bus = A2ASSEWakeupBus(url)
        buses[key] = bus
    if not _is_valid_wakeup_room_id(room_id):
        yield NullWakeupSubscription()
        return
    subscription = await bus.subscribe(room_id)
    try:
        yield subscription
    finally:
        try:
            with anyio.move_on_after(2.0, shield=True):
                await bus.unsubscribe(room_id, subscription)
        except Exception:
            logger.warning("A2A SSE wakeup unsubscribe failed")


def _is_valid_wakeup_room_id(room_id) -> bool:
    return (
        isinstance(room_id, str)
        and bool(room_id)
        and not any(ord(ch) < 32 or ord(ch) == 127 or 0xD800 <= ord(ch) <= 0xDFFF for ch in room_id)
    )
