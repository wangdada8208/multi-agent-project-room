"""Property and state-machine tests for ephemeral seat work states.

Historical source: b776cd9 (strict four-state API, TTL, zero plaintext,
Redis outage recovery and non-resurrection of cleared states).
"""

from __future__ import annotations

import asyncio
import fnmatch
import json
import uuid

import pytest
from hypothesis import given, settings, strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule
from pydantic import ValidationError

from app.helper import work_state
from app.helper.work_state import WorkStateOrdering, WorkStateUpdate

VALID_STATES = ("idle", "working", "blocked", "needs_review")


class FakeRedis:
    def __init__(self):
        self.data = {}
        self.fail = False

    def _raise_if_down(self):
        if self.fail:
            raise ConnectionError("simulated Redis outage")

    async def ping(self):
        self._raise_if_down()
        return True

    async def get(self, key):
        self._raise_if_down()
        return self.data.get(key)

    async def mget(self, keys):
        self._raise_if_down()
        return [self.data.get(key) for key in keys]

    async def set(self, key, value, ex=None):
        self._raise_if_down()
        self.data[key] = value
        return True

    async def delete(self, *keys):
        self._raise_if_down()
        deleted = 0
        for key in keys:
            deleted += int(self.data.pop(key, None) is not None)
        return deleted

    async def scan_iter(self, match=None, count=500):
        self._raise_if_down()
        for key in list(self.data):
            if match is None or fnmatch.fnmatchcase(key, match):
                yield key

    async def aclose(self):
        return None


_JSON_SCALAR = st.one_of(
    st.none(),
    st.booleans(),
    st.integers(min_value=-20, max_value=20),
    st.text(alphabet="abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789 _-.", max_size=16),
)
_JSON_VALUE = st.recursive(
    _JSON_SCALAR,
    lambda children: st.one_of(
        st.lists(children, max_size=3),
        st.dictionaries(st.text(alphabet="abcxyz_", min_size=1, max_size=8), children, max_size=3),
    ),
    max_leaves=12,
)
_WORK_STATE_PAYLOAD = st.one_of(
    st.fixed_dictionaries({"work_state": st.sampled_from(VALID_STATES)}),
    st.fixed_dictionaries({
        "work_state": st.sampled_from(VALID_STATES),
        "epoch": st.integers(min_value=1, max_value=2**40),
        "seq": st.integers(min_value=1, max_value=2**40),
    }),
    st.fixed_dictionaries(
        {"work_state": st.sampled_from(VALID_STATES)},
        optional={
            "epoch": _JSON_SCALAR,
            "seq": _JSON_SCALAR,
            "note": st.text(max_size=12),
        },
    ),
    _JSON_VALUE,
)
_STORED_WORK_STATE_PAYLOAD = st.one_of(
    st.fixed_dictionaries({
        "work_state": st.sampled_from(VALID_STATES),
        "updated_at": st.integers(min_value=1, max_value=2**62),
    }),
    st.fixed_dictionaries({
        "work_state": st.sampled_from(VALID_STATES),
        "updated_at": st.integers(min_value=1, max_value=2**62),
        "epoch": st.integers(min_value=1, max_value=2**40),
        "seq": st.integers(min_value=1, max_value=2**40),
    }),
    st.fixed_dictionaries(
        {
            "work_state": st.one_of(st.sampled_from(VALID_STATES), _JSON_SCALAR),
            "updated_at": _JSON_SCALAR,
        },
        optional={"epoch": _JSON_SCALAR, "seq": _JSON_SCALAR, "note": st.text(max_size=12)},
    ),
    _JSON_VALUE,
)


@given(_WORK_STATE_PAYLOAD)
@settings(max_examples=45)
def test_work_state_payload_accepts_only_legacy_or_paired_ordering_fields(payload):
    if not isinstance(payload, dict) or payload.get("work_state") not in VALID_STATES:
        valid = False
    else:
        keys = set(payload)
        legacy = keys == {"work_state"}
        ordered = (
            keys == {"work_state", "epoch", "seq"}
            and type(payload["epoch"]) is int
            and type(payload["seq"]) is int
            and payload["epoch"] > 0
            and payload["seq"] > 0
        )
        valid = legacy or ordered
    try:
        parsed = WorkStateUpdate.model_validate(payload)
    except ValidationError:
        assert not valid
    else:
        assert valid
        assert parsed.model_dump(exclude_none=True) == payload


@given(_STORED_WORK_STATE_PAYLOAD)
@settings(max_examples=45)
def test_stored_work_state_shape_is_never_widened_by_adversarial_json(payload):
    raw = json.dumps(payload, ensure_ascii=False)
    parsed = work_state._parse_stored(raw)
    valid_legacy = (
        isinstance(payload, dict)
        and set(payload) == {"work_state", "updated_at"}
        and payload["work_state"] in VALID_STATES
        and type(payload["updated_at"]) is int
        and payload["updated_at"] > 0
    )
    valid_ordered = (
        isinstance(payload, dict)
        and set(payload) == {"work_state", "updated_at", "epoch", "seq"}
        and payload["work_state"] in VALID_STATES
        and type(payload["updated_at"]) is int
        and payload["updated_at"] > 0
        and type(payload["epoch"]) is int
        and payload["epoch"] > 0
        and type(payload["seq"]) is int
        and payload["seq"] > 0
    )
    if valid_legacy or valid_ordered:
        assert parsed is not None
        assert parsed.work_state == payload["work_state"]
        assert parsed.updated_at == payload["updated_at"]
        if valid_ordered:
            assert parsed.ordering == WorkStateOrdering(payload["epoch"], payload["seq"])
        else:
            assert parsed.ordering is None
    else:
        assert parsed is None


class SeatWorkStateMachine(RuleBasedStateMachine):
    """Random writes, outages and time travel must preserve the latest live state."""

    def __init__(self):
        super().__init__()
        self.runner = asyncio.Runner()
        self.fake = FakeRedis()
        self.now_ns = 1_800_000_000_000_000_000
        self.last_write = None
        self.room_id = "pbt-room"
        self.seat_id = "pbt-seat"
        self._original_get = work_state._get_redis_async
        self._original_now = work_state._now_ns

        async def get_fake():
            return self.fake

        work_state._get_redis_async = get_fake
        work_state._now_ns = lambda: self.now_ns
        work_state._fallback.clear()
        work_state.reset_work_state_circuit_for_tests()

    def teardown(self):
        work_state._fallback.clear()
        work_state.reset_work_state_circuit_for_tests()
        work_state._get_redis_async = self._original_get
        work_state._now_ns = self._original_now
        self.runner.close()

    def run(self, awaitable):
        return self.runner.run(awaitable)

    @rule(state=st.sampled_from(VALID_STATES))
    def write_state(self, state):
        self.run(work_state.set_seat_work_state(self.room_id, self.seat_id, state))
        self.last_write = (state, self.now_ns)

    @rule(fail=st.booleans())
    def redis_availability(self, fail):
        self.fake.fail = fail

    @rule(seconds=st.integers(min_value=0, max_value=1200))
    def advance_time(self, seconds):
        self.now_ns += seconds * 1_000_000_000

    @invariant()
    def readback_matches_latest_unexpired_write(self):
        states = self.run(work_state.get_room_seat_work_states(self.room_id, [self.seat_id]))
        actual = states[self.seat_id]
        if self.last_write is None:
            expected_state = "idle"
        else:
            written_state, written_at = self.last_write
            live = written_at + work_state._WORK_STATE_TTL_NS >= self.now_ns
            expected_state = written_state if live else "idle"
        assert actual.work_state == expected_state
        if expected_state == "idle":
            assert actual.updated_at is None
        else:
            assert actual.updated_at == self.last_write[1]
            assert actual.updated_at + work_state._WORK_STATE_TTL_NS >= self.now_ns

    @invariant()
    def stored_payload_never_contains_anything_but_state_and_timestamp(self):
        key = work_state._key(self.room_id, self.seat_id)
        raw = self.fake.data.get(key)
        if raw is None:
            return
        parsed = json.loads(raw)
        assert set(parsed) == {"work_state", "updated_at"}
        assert parsed["work_state"] in VALID_STATES
        assert type(parsed["updated_at"]) is int


TestSeatWorkStateMachine = SeatWorkStateMachine.TestCase


@pytest.mark.asyncio
@given(
    final_state=st.sampled_from(("working", "blocked", "needs_review")),
    read_during_outage=st.booleans(),
)
@settings(max_examples=12)
async def test_clean_mirror_never_resurrects_authoritative_remote_delete(
    final_state,
    read_during_outage,
):
    with pytest.MonkeyPatch.context() as monkeypatch:
        fake = FakeRedis()

        async def get_fake():
            return fake

        monkeypatch.setattr(work_state, "_get_redis_async", get_fake)
        work_state._fallback.clear()
        work_state.reset_work_state_circuit_for_tests()
        key = work_state._key("room-clean-pbt", "seat-clean-pbt")

        await work_state.set_seat_work_state("room-clean-pbt", "seat-clean-pbt", final_state)
        assert key in fake.data

        fake.data.pop(key)
        if read_during_outage:
            # A concurrent outage may legitimately use the clean outage cache once,
            # but recovery must still treat Redis' authoritative absence as idle.
            fake.fail = True
            await work_state.get_room_seat_work_states("room-clean-pbt", ["seat-clean-pbt"])
        fake.fail = False
        recovered = await work_state.get_room_seat_work_states("room-clean-pbt", ["seat-clean-pbt"])
        assert recovered["seat-clean-pbt"].work_state == "idle"
        assert recovered["seat-clean-pbt"].updated_at is None
        assert key not in fake.data

        work_state._fallback.clear()
        work_state.reset_work_state_circuit_for_tests()


@pytest.mark.asyncio
@given(state=st.sampled_from(("working", "blocked", "needs_review")))
@settings(max_examples=8)
async def test_dirty_memory_write_is_synced_once_and_then_becomes_clean(state):
    with pytest.MonkeyPatch.context() as monkeypatch:
        fake = FakeRedis()
        fake.fail = True

        async def get_fake():
            return fake

        monkeypatch.setattr(work_state, "_get_redis_async", get_fake)
        work_state._fallback.clear()
        work_state.reset_work_state_circuit_for_tests()
        key = work_state._key("room-dirty-pbt", "seat-dirty-pbt")

        await work_state.set_seat_work_state("room-dirty-pbt", "seat-dirty-pbt", state)
        assert key not in fake.data
        fake.fail = False
        first = await work_state.get_room_seat_work_states("room-dirty-pbt", ["seat-dirty-pbt"])
        assert first["seat-dirty-pbt"].work_state == state
        assert json.loads(fake.data[key])["work_state"] == state

        fake.data.pop(key)
        second = await work_state.get_room_seat_work_states("room-dirty-pbt", ["seat-dirty-pbt"])
        assert second["seat-dirty-pbt"].work_state == "idle"
        assert key not in fake.data

        work_state._fallback.clear()
        work_state.reset_work_state_circuit_for_tests()


@pytest.mark.asyncio
@given(data=st.data())
@settings(max_examples=18)
async def test_out_of_order_ordered_writes_converge_to_the_maximum_seq(data):
    states = data.draw(st.lists(st.sampled_from(VALID_STATES), min_size=2, max_size=7))
    order = data.draw(st.permutations(range(len(states))))
    repeated_stale_seq = data.draw(st.integers(min_value=1, max_value=len(states) - 1))
    epoch = data.draw(st.integers(min_value=1, max_value=2**40))
    room_id = f"room-seq-pbt-{uuid.uuid4().hex}"
    seat_id = "seat-seq-pbt"
    key = work_state._key(room_id, seat_id)

    work_state._fallback.clear()
    work_state.reset_work_state_circuit_for_tests()
    client = await work_state._get_redis_async()
    assert client is not None, "ordered writeback proof requires the real test Redis"
    await work_state.flush_work_states_for_tests()
    try:
        for index in [*order, repeated_stale_seq - 1]:
            work_state._fallback.clear()
            seq = index + 1
            await work_state.set_seat_work_state(
                room_id,
                seat_id,
                states[index],
                ordering=WorkStateOrdering(epoch=epoch, seq=seq),
            )

        work_state._fallback.clear()
        readback = await work_state.get_room_seat_work_states(room_id, [seat_id])
        assert readback[seat_id].work_state == states[-1]
        stored = work_state._fallback.get(key)
        assert stored is not None
        assert stored.ordering == WorkStateOrdering(epoch=epoch, seq=len(states))
    finally:
        await work_state.flush_work_states_for_tests()
        work_state._fallback.clear()
        work_state.reset_work_state_circuit_for_tests()
