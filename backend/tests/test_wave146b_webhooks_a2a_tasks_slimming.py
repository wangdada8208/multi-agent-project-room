"""Wave 146B: webhooks/A2A egress, task state, and notification boundaries.

Fixed-seed Hypothesis + real-DB regressions. Every defect pinned here was
reproduced against the pre-fix code first:

* ``sanitize_payload`` leaked the tail of base64 bearer credentials
  (``abc+/def==``), ``Authorization`` values across schemes, lowercase
  PEM private-key blocks, URL userinfo, vendor tokens (``ghp_``, ``AKIA``,
  ``xoxb-``), exact-name-only ``token=`` assignments missed composite
  environment variables (``AWS_SECRET_ACCESS_KEY``, ``OPENAI_API_KEY``),
  quoted dict-repr assignments, unterminated PEM tails, hex private
  keys, Google/helper bearer token shapes, and multi-value Cookie header
  lines; header-style sensitive keys (``x-api-key``, ``pass_word``,
  ``private-key``) were also missed. Deeply nested payloads crashed it
  with RecursionError. Task failure results stored the raw,
  unsanitized error (including remote exception text) in ``A2ATask.result``.
* Agent-card URL validation accepted raw spaces/tabs/Unicode control or
  format characters inside the URL, which urlsplit silently strips or
  httpx later rejects with a non-policy error. (Exact lowercase scheme
  prefixes stay anchored.)
* IPv4-mapped IPv6 peers (``::ffff:10.0.0.1``) missed IPv4 trusted-proxy
  networks, IPv4-mapped trusted-proxy CIDRs missed their plain IPv4 peers,
  and one client split across two rate-limit buckets.
* The task-list page token honored forged JSON shapes (string/float/huge
  pages, non-string context/status filters reach SQL binds), and list /
  event / expiry service boundaries raised PG errors (negative OFFSET,
  TypeError) on non-int or negative inputs instead of clamping.
* Agent discovery registration crashed when a reachable agent answered the
  card probe with a non-object JSON body.
* Remote task routing fetched and deduplicated every active agent per
  submit; the task read path refetched the task row even when its expiry
  sweep changed nothing; the dialogue sender awaited a no-op ``close``
  in a finally block around a stateless per-request client.
"""

from __future__ import annotations

import base64
import json
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from hypothesis import HealthCheck, given, settings as hyp_settings, strategies as st
from sqlalchemy import event
from sqlalchemy.engine import Engine

from app.a2a import discovery as discovery_module
from app.a2a import dialogue_loop
from app.a2a import routes as task_routes
from app.a2a import task_manager as tm
from app.a2a.client import A2AClient
from app.a2a.discovery import AgentDiscovery, _card_skills
from app.a2a.models import A2ATask
from app.a2a.server import TaskServiceTaskStore
from app.a2a.task_service import TaskService, sanitize_payload
from app.a2a.task_store import _VALID_TOKEN_STATUSES, _decode_page_token
from app.a2a.url_policy import SSRFValidationError, validate_agent_card_url
from app.auth import rate_limit_proxy
from app.models.agent_card import AgentCardRecord
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User

HYP = dict(
    derandomize=True,
    database=None,
    deadline=None,
    max_examples=60,
    suppress_health_check=[HealthCheck.function_scoped_fixture],
)

_BEARER_TAIL = "def=="


def _flatten(payload) -> str:
    return json.dumps(payload)


@contextmanager
def _capture_sql():
    statements: list[str] = []

    def capture(conn, cursor, statement, parameters, context, executemany):
        statements.append(statement)

    event.listen(Engine, "before_cursor_execute", capture)
    try:
        yield statements
    finally:
        event.remove(Engine, "before_cursor_execute", capture)


# ── sanitize_payload: credential shapes ────────────────────────────────


@pytest.mark.parametrize(
    "secret_text,leaked_fragment",
    [
        ("Bearer abc+/def== tail", "abc+/def=="),
        ("Bearer abc/def+ghi=", "abc/def+ghi="),
        ("Authorization: Basic dXNlcjp=password", "dXNlcjp=password"),
        (
            "Authorization: Digest username=\"u\", response=\"abcdef0123456789\"",
            "abcdef0123456789",
        ),
        (
            "Authorization: AWS4-HMAC-SHA256 Credential=AKIAIOSFODNN7EXAMPLE/20261213/us-east-1/s3/aws4_request, SignedHeaders=host, Signature=abc123SECRET",
            "SignedHeaders",
        ),
        ("Proxy-Authorization: Basic cHJveHk6c2VjcmV0", "cHJveHk6c2VjcmV0"),
        ("-----begin rsa private key-----\nKEYBODY\n-----end rsa private key-----", "KEYBODY"),
        ("-----BEGIN PRIVATE KEY-----\nKEYBODY\n-----END PRIVATE KEY-----", "KEYBODY"),
        ("https://user:password@example.com/x", "user:password"),
        ("token=abc+/def==", "abc+/def=="),
        ("api_key: abcdefghijklmnop", "abcdefghijklmnop"),
        ("ghp_1234567890abcdefghijklmnopqrstuv", "1234567890abcdefghijklmnopqrstuv"),
        ("AKIAIOSFODNN7EXAMPLE", "AKIAIOSFODNN7EXAMPLE"),
        ("xoxb-1234567890-abcdefghijkl", "1234567890-abcdefghijkl"),
        ("AWS_SECRET_ACCESS_KEY=abc123SECRET", "abc123SECRET"),
        ("OPENAI_API_KEY: abc123SECRET", "abc123SECRET"),
        ("private_key = abc123SECRET", "abc123SECRET"),
        ("session=abc123SECRET", "abc123SECRET"),
        ("otp=abc123SECRET", "abc123SECRET"),
        ("'github_token': 'abc123SECRET'", "abc123SECRET"),
        ('\"GITHUB_TOKEN\": \"abc123SECRET\"', "abc123SECRET"),
        ("-----BEGIN PRIVATE KEY-----\nUNTERMINATED_KEYBODY", "UNTERMINATED_KEYBODY"),
        ("0x" + "a" * 64, "a" * 64),
        ("0X" + "A" * 64, "A" * 64),
        ("f" * 64, "f" * 64),
        ("ya29." + "g0gleOauthToken123", "g0gleOauthToken123"),
        ("mhp_helperid.secretToken123", "secretToken123"),
        ("mpc_pairid.secretToken123", "secretToken123"),
        ("mjt_ticketid.secretToken123", "secretToken123"),
        ("Cookie: session=abc123SECRET; other=def", "other=def"),
        ("Set-Cookie: session=abc123SECRET; Path=/", "Path=/"),
        (
            "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.signaturepart123",
            "signaturepart123",
        ),
    ],
)
def test_sanitize_scrubs_credential_shapes(secret_text, leaked_fragment):
    out_text = _flatten(sanitize_payload({"note": secret_text}))
    assert leaked_fragment not in out_text, secret_text
    assert "[REDACTED" in out_text, secret_text


@pytest.mark.parametrize(
    "key",
    ["x-api-key", "X-Api-Key", "api-key", "pass_word", "passwd", "pwd",
     "private-key", "cookie", "set-cookie", "credential", "credentials",
     "client_secret", "password", "session_id", "session_token"],
)
def test_sanitize_redacts_header_style_sensitive_keys(key):
    out = sanitize_payload({key: "SENTINELVALUE12345", "safe_field": "public_data"})
    assert out[key] == "[REDACTED]"
    assert out["safe_field"] == "public_data"


def test_sanitize_preserves_safe_text():
    payload = {"note": "deploy the container please", "count": 3, "ok": True}
    assert sanitize_payload(payload) == payload


def test_sanitize_deep_nesting_truncates_without_recursion():
    deep: dict = {}
    cursor = deep
    for _ in range(5000):
        cursor["a"] = {}
        cursor = cursor["a"]
    cursor["bearer"] = "Bearer abc+/def=="
    out = sanitize_payload(deep)
    rendered = _flatten(out)  # must be JSON-serializable, not a RecursionError
    assert "[TRUNCATED]" in rendered
    assert _BEARER_TAIL not in rendered


@hyp_settings(**HYP)
@given(keys=st.lists(st.sampled_from(
    ["x-api-key", "pass_word", "passwd", "private-key", "cookie", "token", "safe_key"]
), unique=True))
def test_sanitize_keys_property(keys):
    payload = {k: "SENTINELVALUE12345" for k in keys}
    out = sanitize_payload(payload)
    for key in keys:
        if key == "safe_key":
            assert out[key] == "SENTINELVALUE12345"
        else:
            assert out[key] == "[REDACTED]"


@hyp_settings(**HYP)
@given(text=st.text(alphabet="abcd ", max_size=40))
def test_sanitize_safe_strings_property(text):
    # Strings without credential markers survive untouched.
    assert sanitize_payload({"note": text}) == {"note": text}


@hyp_settings(**HYP)
@given(
    key=st.sampled_from([
        "token", "client_secret", "AWS_SECRET_ACCESS_KEY", "OPENAI_API_KEY",
        "github_token", "private_key", "session", "otp", "safe_field",
    ]),
    separator=st.sampled_from(["=", ":", " = ", ": "]),
    quote=st.sampled_from(["", "'", '\"']),
)
def test_sanitize_assignment_property(key, separator, quote):
    text = f"{quote}{key}{quote}{separator}SENTINELVALUE12345"
    out = sanitize_payload({"note": text})["note"]
    if key == "safe_field":
        assert "SENTINELVALUE12345" in out
    else:
        assert "SENTINELVALUE12345" not in out
        assert key in out


# ── Task failure error storage ───────────────────────────────────────────


@pytest.mark.asyncio
async def test_fail_task_sanitizes_stored_error(db):
    task, _ = await TaskService.create_task(db, query="remote call")
    await db.commit()
    task_id = task.id
    secret_error = (
        "delivery failed: Bearer abc+/def== "
        "https://user:password@agent.example/rpc"
    )
    failed, _, code = await TaskService.fail_task(db, task_id, secret_error)
    await db.commit()
    assert code == "failed"
    stored = await db.get(A2ATask, task_id)
    rendered = _flatten(stored.result)
    assert _BEARER_TAIL not in rendered
    assert "password" not in rendered
    assert failed.status == "failed"


# ── Egress URL policy ────────────────────────────────────────────────────


def test_url_policy_exact_scheme_prefixes_only():
    # Anchored invariant (m47/m78): only the exact lowercase scheme
    # prefixes are accepted before parsing.
    target = validate_agent_card_url("http://8.8.8.8/x")
    assert target.scheme == "http" and target.pinned_ip == "8.8.8.8"
    with pytest.raises(SSRFValidationError):
        validate_agent_card_url("HTTP://8.8.8.8/x")


@pytest.mark.parametrize(
    "url",
    ["http://8.8.8.8/a b", "http://8.8.8.8/a\tb", "http://8.8.8.8/a\nb",
     "http://8.8.8.8/a\rb", "http://8.8.8.8/a\x7fb", "http://8.8.8.8/a\u0085b",
     "http://8.8.8.8/a\u2028b", "http://8.8.8.8/a\u00a0b", "http://8.8.8.8/a\u200bb"],
)
def test_url_policy_rejects_embedded_whitespace_and_controls(url):
    with pytest.raises(SSRFValidationError):
        validate_agent_card_url(url)


@hyp_settings(**HYP)
@given(ch=st.characters(categories=("Cc", "Cf", "Zl", "Zp", "Zs")))
def test_url_policy_control_characters_property(ch):
    with pytest.raises(SSRFValidationError):
        validate_agent_card_url(f"http://8.8.8.8/a{ch}b")


def test_url_policy_percent_encoded_path_still_accepted():
    target = validate_agent_card_url("http://8.8.8.8/a%20b%09c")
    assert target.base_path == "/a%20b%09c"


# ── Trusted-proxy / rate-limit bucket normalization ─────────────────────


def test_client_ip_bucket_unwraps_ipv4_mapped(monkeypatch):
    monkeypatch.setattr(
        rate_limit_proxy, "_effective_trusted_proxies", lambda: ["10.0.0.0/8"]
    )

    def request_for(xff):
        return SimpleNamespace(
            client=SimpleNamespace(host="10.0.0.1"),
            headers={"X-Forwarded-For": xff},
        )

    assert rate_limit_proxy._client_ip(request_for("10.1.2.3")) == "10.1.2.3"
    assert rate_limit_proxy._client_ip(request_for("::ffff:10.1.2.3")) == "10.1.2.3"
    direct = SimpleNamespace(client=SimpleNamespace(host="::ffff:10.1.2.3"), headers={})
    assert rate_limit_proxy._client_ip(direct) == "10.1.2.3"
    # The generic literal canonicalizer keeps its older family-preserving
    # contract; only the client-identity layer collapses the mapped spelling.
    assert rate_limit_proxy._rate_limit_bucket_key("::ffff:10.1.2.3") == (
        "::ffff:10.1.2.3"
    )


def test_trusted_proxy_unwraps_ipv4_mapped(monkeypatch):
    monkeypatch.setattr(
        rate_limit_proxy, "_effective_trusted_proxies", lambda: ["10.0.0.0/8"]
    )
    assert rate_limit_proxy._is_trusted_proxy("::ffff:10.1.2.3") is True
    assert rate_limit_proxy._is_trusted_proxy("::ffff:8.8.8.8") is False

    monkeypatch.setattr(
        rate_limit_proxy, "_effective_trusted_proxies", lambda: ["::ffff:10.0.0.0/104"]
    )
    assert rate_limit_proxy._is_trusted_proxy("10.1.2.3") is True
    assert rate_limit_proxy._is_trusted_proxy("::ffff:10.1.2.3") is True
    assert rate_limit_proxy._is_trusted_proxy("11.0.0.1") is False


@hyp_settings(**HYP)
@given(
    second=st.integers(min_value=0, max_value=255),
    third=st.integers(min_value=0, max_value=255),
    fourth=st.integers(min_value=0, max_value=255),
)
def test_trusted_proxy_ipv4_mapped_property(monkeypatch, second, third, fourth):
    monkeypatch.setattr(
        rate_limit_proxy, "_effective_trusted_proxies", lambda: ["10.0.0.0/8"]
    )
    plain = f"10.{second}.{third}.{fourth}"
    mapped = f"::ffff:{plain}"
    assert rate_limit_proxy._is_trusted_proxy(plain) is True
    assert rate_limit_proxy._is_trusted_proxy(mapped) is True
    def request_for(xff):
        return SimpleNamespace(
            client=SimpleNamespace(host="10.0.0.1"),
            headers={"X-Forwarded-For": xff},
        )

    assert rate_limit_proxy._client_ip(request_for(plain)) == \
        rate_limit_proxy._client_ip(request_for(mapped)) == plain


# ── Task list cursor + service boundary clamps ──────────────────────────


def _token(payload) -> str:
    return base64.urlsafe_b64encode(json.dumps(payload).encode()).decode()


_JSON_CONTAINER_OR_SCALAR = st.one_of(
    st.integers(),
    st.floats(allow_nan=False, allow_infinity=False),
    st.booleans(),
    st.lists(st.integers(), max_size=3),
    st.dictionaries(st.text(alphabet="ab", max_size=2), st.integers(), max_size=2),
)
_JSON_BAD_VALUE = st.one_of(_JSON_CONTAINER_OR_SCALAR, st.none())
_JSON_BAD_FILTER_VALUE = _JSON_CONTAINER_OR_SCALAR


@hyp_settings(**HYP)
@given(page=st.one_of(
    st.text(max_size=30),
    st.floats(allow_nan=False, allow_infinity=False),
    st.booleans(),
    st.none(),
    st.integers().filter(lambda value: value < 1 or value > 1_000_000),
))
def test_task_store_token_rejects_bad_page_shapes_property(page):
    assert _decode_page_token(_token({"page": page})) == (1, None, None)


@hyp_settings(**HYP)
@given(bad_filter=_JSON_BAD_FILTER_VALUE)
def test_task_store_token_rejects_bad_filter_shapes_property(bad_filter):
    payload = {"page": 2, "context_id": bad_filter, "status": "working"}
    assert _decode_page_token(_token(payload)) == (1, None, None)
    payload = {"page": 2, "context_id": "ctx", "status": bad_filter}
    assert _decode_page_token(_token(payload)) == (1, None, None)


@hyp_settings(**HYP)
@given(
    page=st.integers(min_value=1, max_value=1_000_000),
    context=st.one_of(st.none(), st.text(alphabet="abcXYZ_-", max_size=30)),
    status=st.one_of(st.none(), st.sampled_from(sorted(_VALID_TOKEN_STATUSES))),
)
def test_task_store_token_round_trip_property(page, context, status):
    payload = {"page": page, "context_id": context, "status": status}
    assert _decode_page_token(_token(payload)) == (page, context, status)


async def _seed_tasks(db, count=3, prefix="w146"):
    tasks = []
    for _ in range(count):
        task, _ = await TaskService.create_task(
            db, query=f"{prefix} query", context_id=f"ctx-{prefix}"
        )
        tasks.append(task)
    await db.commit()
    return tasks


@pytest.mark.asyncio
async def test_task_store_list_pagination_round_trip(db):
    from a2a.types.a2a_pb2 import ListTasksRequest

    await _seed_tasks(db, count=3)
    store = TaskServiceTaskStore()
    with _capture_sql() as statements:
        first = await store.list(ListTasksRequest(page_size=2))
    task_selects = [
        statement for statement in statements
        if statement.lstrip().upper().startswith("SELECT") and "A2A_TASKS" in statement.upper()
    ]
    assert len(task_selects) == 1
    assert len(first.tasks) == 2 and first.next_page_token
    second = await store.list(
        ListTasksRequest(page_size=2, page_token=first.next_page_token)
    )
    assert len(second.tasks) == 1 and not second.next_page_token
    assert len({t.id for t in first.tasks} | {t.id for t in second.tasks}) == 3
    assert not ({t.id for t in first.tasks} & {t.id for t in second.tasks})


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "forged",
    [
        {"page": "2"},
        {"page": 1.9},
        {"page": True},
        {"page": 10**30},
        {"page": 0},
        {"page": -3},
        {"page": 2, "context_id": 123},
        {"page": 2, "status": 12345},
        {"page": 2, "status": "bogus-status"},
        {"page": 2, "context_id": ["x"]},
        [1, 2],
        "nope",
    ],
)
async def test_task_store_list_forged_token_resets_to_first_page(db, forged):
    from a2a.types.a2a_pb2 import ListTasksRequest

    await _seed_tasks(db, count=3)
    store = TaskServiceTaskStore()
    first = await store.list(ListTasksRequest(page_size=2))
    forged_resp = await store.list(
        ListTasksRequest(page_size=2, page_token=_token(forged))
    )
    assert [t.id for t in forged_resp.tasks] == [t.id for t in first.tasks]


@pytest.mark.asyncio
async def test_task_service_list_clamps_bad_windows(db):
    await _seed_tasks(db, count=2)
    room_tasks = await TaskService.list_tasks(db, page=0, limit=-5)
    assert len(room_tasks) == 2
    room_tasks = await TaskService.list_tasks(db, page="x", limit="y")  # type: ignore[arg-type]
    assert len(room_tasks) == 2
    events = await TaskService.get_task_events(db, room_tasks[0].id, after_seq="x", limit="y")  # type: ignore[arg-type]
    assert events


@pytest.mark.asyncio
async def test_expire_stale_tasks_validates_timeout(db):
    with pytest.raises(ValueError):
        await TaskService.expire_stale_tasks(db, -1)
    with pytest.raises(ValueError):
        await TaskService.expire_stale_tasks(db, 1.5)  # type: ignore[arg-type]


@pytest.mark.asyncio
async def test_manager_expire_zero_timeout_expires(db):
    task, _ = await TaskService.create_task(db, query="stale soon")
    task_id = task.id
    # Backdate 120s: inside the 300s default, so only an honoured 0 expires it.
    old = await db.get(A2ATask, task_id)
    old.created_at = datetime.now(timezone.utc) - timedelta(seconds=120)
    await db.commit()
    result = await tm.expire_stale_tasks(timeout_seconds=0)
    assert task_id in result["task_ids"]


# ── Discovery ────────────────────────────────────────────────────────────


class _FakeCardResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code

    def json(self):
        return self._payload


@hyp_settings(**HYP)
@given(payload=st.one_of(
    st.lists(st.integers(), max_size=4),
    st.text(max_size=30),
    st.integers(),
    st.none(),
    st.booleans(),
))
def test_discovery_non_object_card_property(payload):
    assert _card_skills(payload) == []


@hyp_settings(**HYP)
@given(skills=st.one_of(
    st.lists(st.text(max_size=8), max_size=4),
    st.text(max_size=30),
    st.integers(),
    st.none(),
))
def test_discovery_card_skills_shape_property(skills):
    extracted = _card_skills({"skills": skills})
    if isinstance(skills, list):
        assert extracted == skills
    else:
        assert extracted == []


@pytest.mark.asyncio
@pytest.mark.parametrize("payload", [["not", "an", "object"], "scalar", 42, None])
async def test_register_tolerates_non_object_card_payload(db, monkeypatch, payload):
    async def fake_probe(validated, probe_path, timeout=5.0):
        return _FakeCardResponse(payload)

    monkeypatch.setattr(discovery_module, "safe_probe_agent_url", fake_probe)
    result = await AgentDiscovery.register(
        f"w146-{uuid.uuid4().hex[:8]}", "http://8.8.8.8/card"
    )
    assert result["status"] == "registered"
    record = await db.get(AgentCardRecord, result["id"])
    assert record.skills == []


@pytest.mark.asyncio
async def test_find_by_name_picks_latest_active(db):
    name = f"w146-{uuid.uuid4().hex[:8]}"
    now = datetime.now(timezone.utc)
    db.add_all([
        AgentCardRecord(agent_name=name, agent_card_url="http://8.8.8.8/old",
                        capabilities=["x"], is_active=True,
                        last_seen_at=now - timedelta(hours=2)),
        AgentCardRecord(agent_name=name, agent_card_url="http://8.8.8.8/new",
                        capabilities=["y"], is_active=True, last_seen_at=now),
        AgentCardRecord(agent_name=name, agent_card_url="http://8.8.8.8/gone",
                        capabilities=["z"], is_active=False,
                        last_seen_at=now + timedelta(hours=1)),
    ])
    await db.commit()
    found = await AgentDiscovery.find_by_name(name)
    assert found is not None and found["url"] == "http://8.8.8.8/new"
    assert await AgentDiscovery.find_by_name("w146-missing-name") is None




@pytest.mark.asyncio
async def test_submit_remote_uses_exact_agent_lookup(db, monkeypatch):
    name = f"w146-route-{uuid.uuid4().hex[:8]}"
    now = datetime.now(timezone.utc)
    db.add_all([
        AgentCardRecord(agent_name=name, agent_card_url="http://8.8.8.8/target",
                        capabilities=["x"], is_active=True, last_seen_at=now),
        AgentCardRecord(agent_name=f"other-{uuid.uuid4().hex[:8]}",
                        agent_card_url="http://8.8.8.9/other", capabilities=["x"],
                        is_active=True, last_seen_at=now),
    ])
    await db.commit()

    class FakeRemoteClient:
        async def send_task(self, query, task_id=None, *, return_immediately=True):
            return {"status": "completed", "artifacts": []}

    monkeypatch.setattr(
        tm.client_pool, "get", lambda agent_name, url: FakeRemoteClient()
    )
    with _capture_sql() as statements:
        submitted = await tm.submit_task("route this", target_agent=name, route_remote=True)
    agent_selects = [
        statement for statement in statements
        if statement.lstrip().upper().startswith("SELECT")
        and "AGENT_CARD_RECORDS" in statement.upper()
    ]
    assert submitted["status"] == "completed"
    assert len(agent_selects) == 1
    assert "agent_card_records.agent_name" in agent_selects[0]
    assert "LIMIT" in agent_selects[0].upper()


@pytest.mark.asyncio
async def test_dialogue_send_does_not_close_stateless_client(db, monkeypatch):
    name = f"w146-dialog-{uuid.uuid4().hex[:8]}"
    db.add(AgentCardRecord(
        agent_name=name, agent_card_url="http://8.8.8.8/dialog",
        capabilities=["x"], is_active=True, last_seen_at=datetime.now(timezone.utc),
    ))
    await db.commit()
    close_calls = 0

    async def fake_send_task(self, query, task_id=None, *, return_immediately=True):
        return {"status": "completed", "artifacts": [{"parts": [{"text": "dialog reply"}]}]}

    async def close_spy(self):
        nonlocal close_calls
        close_calls += 1

    monkeypatch.setattr(A2AClient, "send_task", fake_send_task)
    monkeypatch.setattr(A2AClient, "close", close_spy)
    reply = await dialogue_loop._send_to_agent(name, "hello")
    assert reply == "dialog reply"
    assert close_calls == 0


# ── Task read path: no redundant refetch when nothing expired ───────────


async def _seed_room_task(db, *, age_seconds=0):
    owner = User(id=str(uuid.uuid4()), username=f"w146-{uuid.uuid4().hex[:8]}",
                 display_name="W146", user_type="human")
    db.add(owner)
    await db.flush()
    room = Room(id=str(uuid.uuid4()), name="w146 room", created_by=owner.id,
                transport="hub", is_active=True, settings_json={}, settings_version=0)
    db.add(room)
    await db.flush()
    db.add(RoomPermission(room_id=room.id, user_id=owner.id, role="owner",
                          invited_by=owner.id))
    await db.flush()
    task, _ = await TaskService.create_task(db, query="q", room_id=room.id)
    task.created_at = datetime.now(timezone.utc) - timedelta(seconds=age_seconds)
    await db.commit()
    await db.refresh(owner)
    return owner, room, task.id


@pytest.mark.asyncio
async def test_accessible_task_reads_once_when_not_expired(db, monkeypatch):
    owner, room, task_id = await _seed_room_task(db)
    calls = {"n": 0}
    original_get = tm.get_task

    async def counting_get(task_id_arg, **kwargs):
        calls["n"] += 1
        return await original_get(task_id_arg, **kwargs)

    monkeypatch.setattr(tm, "get_task", counting_get)
    task, _room = await task_routes._get_accessible_task(task_id, db, owner)
    assert task["id"] == task_id
    assert calls["n"] == 1


@pytest.mark.asyncio
async def test_accessible_task_refetches_after_expiry(db, monkeypatch):
    owner, room, task_id = await _seed_room_task(db, age_seconds=7200)
    calls = {"n": 0}
    original_get = tm.get_task

    async def counting_get(task_id_arg, **kwargs):
        calls["n"] += 1
        return await original_get(task_id_arg, **kwargs)

    monkeypatch.setattr(tm, "get_task", counting_get)
    task, _room = await task_routes._get_accessible_task(task_id, db, owner)
    assert calls["n"] == 2
    assert task["status"] == "failed"
