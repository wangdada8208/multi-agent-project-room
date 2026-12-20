"""Properties for auth rate limiting across Redis/fallback transitions.

Historical source: 2cce62d and Group A audit remediation (atomic reservation,
unique same-timestamp members, fallback merge, and no budget reset on outage).
"""

from __future__ import annotations

import asyncio
import time
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from hypothesis import given, settings, strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule

from app.auth import rate_limit
from app.auth.rate_limit import BLOCK_SECONDS, MAX_ATTEMPTS, WINDOW_SECONDS


class Clock:
    def __init__(self, now=10_000.0):
        self.now = float(now)
        self.monotonic = 1

    def time(self):
        return self.now

    def monotonic_ns(self):
        self.monotonic += 1
        return self.monotonic


class FakeRedis:
    """Small async Redis double implementing the limiter's Lua contract."""

    def __init__(self):
        self.fail = False
        self.zsets = {}
        self.lockouts = {}
        self.expire_at = {}
        self.now = time.time

    def _raise_if_down(self):
        if self.fail:
            raise ConnectionError("simulated Redis outage")

    def _purge_key(self, key, now):
        expiry = self.expire_at.get(key)
        if expiry is not None and expiry <= now:
            self.zsets.pop(key, None)
            self.expire_at.pop(key, None)

    async def eval(self, script, numkeys, *keys_and_args):
        self._raise_if_down()
        keys = list(keys_and_args[:numkeys])
        args = list(keys_and_args[numkeys:])
        if "ZADD" in script and "ZCARD" in script:
            now = float(args[0])
            window = float(args[1])
            max_attempts = int(args[2])
            block_seconds = float(args[3])
            member = str(args[4])
            pairs = [(keys[index], keys[index + 1]) for index in range(0, len(keys), 2)]
            for lockout_key, _ in pairs:
                if self.lockouts.get(lockout_key, 0.0) > now:
                    return 1
                self.lockouts.pop(lockout_key, None)
            cutoff = now - window
            for _, attempts_key in pairs:
                self._purge_key(attempts_key, now)
                zset = self.zsets.setdefault(attempts_key, {})
                for existing, score in list(zset.items()):
                    if score <= cutoff:
                        del zset[existing]
            for lockout_key, attempts_key in pairs:
                if len(self.zsets.get(attempts_key, {})) >= max_attempts:
                    self.lockouts[lockout_key] = now + block_seconds
                    return 2
            for _, attempts_key in pairs:
                self.zsets.setdefault(attempts_key, {})[member] = now
                self.expire_at[attempts_key] = now + window + block_seconds
            return 0
        if "ZREM" in script:
            member = str(args[0])
            for key in keys:
                self.zsets.get(key, {}).pop(member, None)
            return 0
        raise AssertionError("unexpected Lua script")

    async def zadd(self, key, mapping):
        self._raise_if_down()
        self.zsets.setdefault(key, {}).update({str(member): float(score) for member, score in mapping.items()})
        return 0

    async def zrem(self, key, *members):
        self._raise_if_down()
        zset = self.zsets.get(key, {})
        removed = 0
        for member in members:
            removed += int(zset.pop(str(member), None) is not None)
        return removed

    async def expire(self, key, seconds):
        self._raise_if_down()
        self.expire_at[key] = self.now() + seconds
        return True

    async def delete(self, *keys):
        self._raise_if_down()
        for key in keys:
            self.zsets.pop(key, None)
            self.lockouts.pop(key, None)
            self.expire_at.pop(key, None)
        return len(keys)

    async def aclose(self):
        return None



class RateLimitMachine(RuleBasedStateMachine):
    """The public limiter must preserve one sliding-window budget through outages."""

    def __init__(self):
        super().__init__()
        self.runner = asyncio.Runner()
        self.clock = Clock()
        self.fake = FakeRedis()
        self.fake.now = lambda: self.clock.now
        self.endpoint = "login"
        self.ip = "203.0.113.77"
        self.request = SimpleNamespace(
            client=SimpleNamespace(host=self.ip),
            headers={"X-Forwarded-For": ""},
        )
        self.handles = []
        self.locked_until = 0.0
        self._original_time = rate_limit.time
        self._original_get = rate_limit._get_redis_async

        async def get_fake():
            return self.fake

        rate_limit.time = self.clock
        rate_limit._get_redis_async = get_fake
        rate_limit._attempts.clear()
        rate_limit._blocked_until.clear()
        rate_limit._pending_releases.clear()
        rate_limit._pending_clears.clear()
        rate_limit._redis_state = rate_limit._STATE_CLOSED
        rate_limit._redis_sync_client = None
        rate_limit._redis_async_client = None
        rate_limit._redis_async_loop = None

    def teardown(self):
        rate_limit._attempts.clear()
        rate_limit._blocked_until.clear()
        rate_limit._pending_releases.clear()
        rate_limit._pending_clears.clear()
        rate_limit.time = self._original_time
        rate_limit._get_redis_async = self._original_get
        rate_limit._redis_state = rate_limit._STATE_CLOSED
        rate_limit._redis_sync_client = None
        rate_limit._redis_async_client = None
        rate_limit._redis_async_loop = None
        self.runner.close()

    def run(self, awaitable):
        return self.runner.run(awaitable)

    def active_entries(self):
        cutoff = self.clock.now - WINDOW_SECONDS
        return [
            entry for entry in self.handles
            if not entry["released"] and entry["time"] > cutoff
        ]

    async def public_check(self):
        return await rate_limit.check_rate_limit(self.request, self.endpoint)

    @rule(fail=st.booleans())
    def redis_availability(self, fail):
        self.fake.fail = fail

    @rule(seconds=st.integers(min_value=0, max_value=950))
    def advance_time(self, seconds):
        self.clock.now += seconds

    @rule()
    def probe_once(self):
        now = self.clock.now
        active_before = len(self.active_entries())
        locked = now < self.locked_until
        try:
            handle = self.run(self.public_check())
        except HTTPException as exc:
            assert exc.status_code == 429
            assert locked or active_before >= MAX_ATTEMPTS
            if active_before >= MAX_ATTEMPTS and not locked:
                self.locked_until = now + BLOCK_SECONDS
        else:
            assert not locked
            assert active_before < MAX_ATTEMPTS
            self.handles.append({"time": now, "released": False, "handle": handle})
            assert len(self.active_entries()) <= MAX_ATTEMPTS

    @rule(index=st.integers(min_value=0, max_value=19))
    def release_reservation(self, index):
        if not self.handles:
            return
        entry = self.handles[index % len(self.handles)]
        if entry["released"]:
            return
        self.run(entry["handle"].release())
        entry["released"] = True

    @invariant()
    def active_window_never_exceeds_threshold(self):
        assert len(self.active_entries()) <= MAX_ATTEMPTS

    @invariant()
    def fallback_store_never_exceeds_threshold_for_this_key(self):
        key = f"{self.endpoint}:ip:{self.ip}"
        entries = rate_limit._attempts.get(key, [])
        cutoff = self.clock.now - WINDOW_SECONDS
        live = [entry for entry in entries if rate_limit._entry_timestamp(entry) > cutoff]
        assert len(live) <= MAX_ATTEMPTS


TestRateLimitMachine = RateLimitMachine.TestCase


@pytest.mark.asyncio
@given(outage_during_release=st.booleans())
@settings(max_examples=4)
async def test_release_during_outage_is_not_lost_after_redis_recovers(outage_during_release):
    with pytest.MonkeyPatch.context() as monkeypatch:
        fake = FakeRedis()

        async def get_fake():
            return fake

        monkeypatch.setattr(rate_limit, "_get_redis_async", get_fake)
        rate_limit._attempts.clear()
        rate_limit._blocked_until.clear()
        rate_limit._pending_releases.clear()
        rate_limit._pending_clears.clear()
        rate_limit._redis_state = rate_limit._STATE_CLOSED
        rate_limit._redis_sync_client = None
        rate_limit._redis_async_client = None
        rate_limit._redis_async_loop = None
        request = SimpleNamespace(
            client=SimpleNamespace(host="203.0.113.55"),
            headers={"X-Forwarded-For": ""},
        )

        async def public_check():
            return await rate_limit.check_rate_limit(request, "login")

        first = await public_check()
        if outage_during_release:
            fake.fail = True
        await first.release()
        fake.fail = False

        admitted = 0
        rejected = 0
        for _ in range(MAX_ATTEMPTS):
            try:
                await public_check()
            except HTTPException as exc:
                assert exc.status_code == 429
                rejected += 1
            else:
                admitted += 1
        assert admitted == MAX_ATTEMPTS
        assert rejected == 0

        rate_limit._attempts.clear()
        rate_limit._blocked_until.clear()


@pytest.mark.asyncio
@given(outage_during_clear=st.booleans())
@settings(max_examples=4)
async def test_clear_during_outage_does_not_restore_old_account_failures(outage_during_clear):
    with pytest.MonkeyPatch.context() as monkeypatch:
        fake = FakeRedis()

        async def get_fake():
            return fake

        monkeypatch.setattr(rate_limit, "_get_redis_async", get_fake)
        rate_limit._attempts.clear()
        rate_limit._blocked_until.clear()
        rate_limit._pending_releases.clear()
        rate_limit._pending_clears.clear()
        rate_limit._redis_state = rate_limit._STATE_CLOSED
        rate_limit._redis_sync_client = None
        rate_limit._redis_async_client = None
        rate_limit._redis_async_loop = None
        request = SimpleNamespace(
            client=SimpleNamespace(host="198.51.100.99"),
            headers={"X-Forwarded-For": ""},
        )
        identifier = "clear-victim"

        async def public_check():
            return await rate_limit.check_rate_limit(request, "login", identifier=identifier)

        async def public_clear():
            return await rate_limit.clear_attempts(request, "login", identifier=identifier)

        reservation = await public_check()
        account_key = f"mapr:ratelimit:attempts:login:acc:{identifier}"
        assert reservation.member in fake.zsets.get(account_key, {})

        if outage_during_clear:
            fake.fail = True
        await public_clear()
        fake.fail = False
        await public_check()

        assert reservation.member not in fake.zsets.get(account_key, {})
        rate_limit._attempts.clear()
        rate_limit._blocked_until.clear()
        rate_limit._pending_releases.clear()
        rate_limit._pending_clears.clear()


@given(
    st.text(alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789 _.-", min_size=1, max_size=40).filter(lambda s: bool(s.strip())),
    st.text(alphabet=" \t\n", max_size=4),
)
@settings(max_examples=40)
def test_rate_limit_account_key_uses_one_normalized_identity(identifier, padding):
    padded = padding + identifier + padding
    keys_a = rate_limit._rate_limit_keys("login", "198.51.100.8", padded)
    keys_b = rate_limit._rate_limit_keys("login", "198.51.100.8", padded.upper())
    assert keys_a[0] == "login:ip:198.51.100.8"
    assert len(keys_a) == 2
    assert keys_a[1] == f"login:acc:{padded.strip().casefold()}"
    # Unicode case folding is canonical; ASCII upper() must never select a
    # different account bucket for ASCII-only generated identifiers.
    if identifier.isascii():
        assert keys_b[1] == keys_a[1]


@given(st.one_of(st.integers(), st.floats(allow_nan=False), st.text(max_size=30), st.none(), st.booleans()))
@settings(max_examples=40)
def test_entry_timestamp_never_raises_for_adversarial_values(entry):
    parsed = rate_limit._entry_timestamp(entry)
    assert isinstance(parsed, float)
    if isinstance(entry, str) and entry and entry[0] not in "0123456789+-.":
        assert parsed == 0.0
