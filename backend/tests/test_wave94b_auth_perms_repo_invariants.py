"""Wave 94B auth, permission, repository-git, and gateway invariants."""

from __future__ import annotations

import asyncio
import os
import subprocess
import time
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
from hypothesis import HealthCheck, given, settings as hypothesis_settings, strategies as st
from sqlalchemy import func, select, text

from conftest import engine as test_engine, test_session

from app.core.security import create_access_token
from app.models.room import Room
from app.models.room_permission import RoomPermission
from app.models.user import User
from app.repository.service import GitService


pytestmark = pytest.mark.skipif(test_engine.dialect.name != "postgresql", reason="Wave 94B requires real PostgreSQL")

PBT_SETTINGS = {
    "deadline": None,
    "derandomize": True,
    "suppress_health_check": [HealthCheck.function_scoped_fixture],
}


def _headers(user: User) -> dict[str, str]:
    return {"Authorization": "Bearer " + create_access_token(user.id, user.user_type)}


def _user(label: str) -> User:
    return User(
        id=str(uuid.uuid4()),
        username=f"w94{label}{uuid.uuid4().hex[:10]}",
        display_name=f"wave94 {label}",
        user_type="human",
    )


async def _seed_room(db) -> SimpleNamespace:
    owner = _user("owner")
    member = _user("member")
    db.add_all([owner, member])
    await db.flush()
    room = Room(
        id=str(uuid.uuid4()),
        name=f"w94-room-{uuid.uuid4().hex[:10]}",
        transport="xmtp",
        created_by=owner.id,
    )
    db.add(room)
    await db.flush()
    db.add_all([
        RoomPermission(room_id=room.id, user_id=owner.id, role="owner", invited_by=owner.id),
        RoomPermission(room_id=room.id, user_id=member.id, role="member", invited_by=owner.id),
    ])
    await db.commit()
    return SimpleNamespace(owner=owner, member=member, room=room)


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["git", "-C", str(repo), *args],
        check=True,
        capture_output=True,
    )


def _init_repo(repo: Path) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    _git(repo, "init", "-q", "-b", "fixture")
    _git(repo, "config", "user.name", "Fixture")
    _git(repo, "config", "user.email", "fixture@example.invalid")
    (repo / "README.md").write_text("baseline\n", encoding="utf-8")
    _git(repo, "add", "README.md")
    _git(repo, "commit", "-qm", "fixture baseline")

@pytest.mark.asyncio
async def test_wave94b_infrastructure_is_real_pg16plus_and_real_redis():
    assert test_engine.dialect.name == "postgresql"
    async with test_engine.connect() as conn:
        version_num = await conn.scalar(text("SHOW server_version_num"))
    # deploy.yml uses the production-like PostgreSQL 16 service while audit CI uses 17;
    # both satisfy this invariant's real-PostgreSQL floor.
    assert int(version_num) // 10000 >= 16

    import redis
    redis_url = os.environ.get("MAPR_TEST_REDIS_URL")
    assert redis_url, "MAPR_TEST_REDIS_URL must select the dedicated test Redis database"
    client = redis.Redis.from_url(redis_url, socket_timeout=1, socket_connect_timeout=1)
    try:
        assert client.ping() is True
        info = client.info("server")
        assert int(str(info["redis_version"]).split(".", 1)[0]) >= 7
    finally:
        client.close()


def test_git_read_only_commands_do_not_execute_repo_configured_hooks(tmp_path: Path):
    repo = tmp_path / "repo"
    _init_repo(repo)
    marker = tmp_path / "fsmonitor-executed"
    hook = repo / "hook.sh"
    hook.write_text(f"#!/bin/sh\ntouch {marker}\nprintf '{{}}'\n", encoding="utf-8")
    hook.chmod(0o755)
    _git(repo, "config", "core.fsmonitor", str(hook))

    status = GitService(repo).status()

    assert status["branch"] == "fixture"
    assert not marker.exists(), "read-only repository queries must not execute repo-controlled hooks"


def test_git_output_disables_repo_configured_terminal_control_sequences(tmp_path: Path):
    repo = tmp_path / "repo"
    _init_repo(repo)
    (repo / "README.md").write_text("changed\n", encoding="utf-8")
    _git(repo, "config", "color.ui", "always")

    service = GitService(repo)
    status = service.status()
    diff = service.diff()

    serialized = repr(status) + repr(diff)
    assert "\\x1b" not in serialized


def test_git_status_cannot_hide_untracked_files_through_repo_config(tmp_path: Path):
    repo = tmp_path / "repo"
    _init_repo(repo)
    (repo / "dropped-migration.py").write_text("untrusted\n", encoding="utf-8")
    _git(repo, "config", "status.showUntrackedFiles", "no")

    changes = GitService(repo).status()["changes"]

    assert any(change["path"] == "dropped-migration.py" for change in changes)


def test_git_log_preserves_unit_separator_in_author_without_column_corruption(tmp_path: Path):
    repo = tmp_path / "repo"
    _init_repo(repo)
    _git(repo, "config", "user.name", "Bad\x1fName")
    _git(repo, "commit", "--allow-empty", "-qm", "author control")

    commit = GitService(repo).log(limit=1)[0]

    assert commit["author"] == "Bad\x1fName"
    assert commit["email"] == "fixture@example.invalid"
    assert commit["message"] == "author control"
    assert commit["date"].startswith("20")


@given(
    prefix=st.text(alphabet="abcXYZ", min_size=1, max_size=18),
    control=st.sampled_from("\x01\x07\x1f\x7f"),
    suffix=st.text(alphabet="abcXYZ", min_size=1, max_size=18),
)
@hypothesis_settings(max_examples=6, **PBT_SETTINGS)
def test_hypothesis_git_log_controlled_author_never_corrupts_columns(tmp_path: Path, prefix, control, suffix):
    repo = tmp_path / "repo"
    if not repo.exists():
        _init_repo(repo)
    author = prefix + control + suffix
    _git(repo, "config", "user.name", author)
    _git(repo, "commit", "--allow-empty", "-qm", "controlled author")

    commit = GitService(repo).log(limit=1)[0]

    assert commit["author"] == author
    assert commit["email"] == "fixture@example.invalid"
    assert commit["message"] == "controlled author"


def test_git_log_subject_is_field_bounded_without_dropping_the_commit(tmp_path: Path):
    repo = tmp_path / "repo"
    _init_repo(repo)
    subject = "x" * 100_000
    _git(repo, "commit", "--allow-empty", "-qm", subject)

    commit = GitService(repo).log(limit=1)[0]

    assert len(commit["message"]) <= 512
    assert commit["email"] == "fixture@example.invalid"


def test_git_status_and_diff_outputs_are_bounded_and_report_truncation(tmp_path: Path):
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "fixture")
    _git(repo, "config", "user.name", "Fixture")
    _git(repo, "config", "user.email", "fixture@example.invalid")
    paths = [repo / (f"f{index:04d}-" + "x" * 50 + ".txt") for index in range(1500)]
    for path in paths:
        path.write_text("before\n", encoding="utf-8")
    _git(repo, "add", ".")
    _git(repo, "commit", "-qm", "many files")
    for path in paths:
        path.write_text("after\n", encoding="utf-8")

    service = GitService(repo)
    status = service.status()
    diff = service.diff()

    assert len(status["changes"]) <= 1000
    assert status["changes_truncated"] is True
    assert len(diff["files"]) <= 1000
    assert diff["files_truncated"] is True
    assert len(diff["patch"].encode("utf-8")) <= 64 * 1024
    assert diff["patch_truncated"] is True

def test_git_timeout_kills_spawned_process_group(tmp_path: Path, monkeypatch):
    fakebin = tmp_path / "bin"
    fakebin.mkdir()
    child_pid_file = tmp_path / "child.pid"
    fake_git = fakebin / "git"
    fake_git.write_text(
        "#!/bin/sh\n"
        "sleep 60 &\n"
        f"echo $! > {child_pid_file}\n"
        "wait\n",
        encoding="utf-8",
    )
    fake_git.chmod(0o755)
    monkeypatch.setenv("PATH", f"{fakebin}:{os.environ['PATH']}")
    monkeypatch.setattr("app.repository.service._GIT_TIMEOUT_SECONDS", 0.2)

    started = time.monotonic()
    with pytest.raises(RuntimeError, match="timed out"):
        GitService(tmp_path)._git_output("status")
    elapsed = time.monotonic() - started

    assert elapsed < 2.0
    child_pid = int(child_pid_file.read_text(encoding="ascii"))
    for _ in range(20):
        try:
            os.kill(child_pid, 0)
        except ProcessLookupError:
            break
        time.sleep(0.05)
    else:
        pytest.fail("timed-out Git left a spawned child process running")


@pytest.mark.asyncio
async def test_repository_symlinked_room_directory_and_gitdir_fail_closed(client, db, tmp_path, monkeypatch):
    fixture = await _seed_room(db)
    victim = tmp_path / "victim"
    _init_repo(victim)
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "repository_root", str(tmp_path))
    headers = _headers(fixture.owner)

    room_link = tmp_path / fixture.room.id
    os.symlink(victim, room_link, target_is_directory=True)
    response = await client.get(f"/api/v1/rooms/{fixture.room.id}/git/status", headers=headers)
    assert response.status_code == 404, response.text

    room_link.unlink()
    room_dir = tmp_path / fixture.room.id
    room_dir.mkdir()
    os.symlink(victim / ".git", room_dir / ".git", target_is_directory=True)
    response = await client.get(f"/api/v1/rooms/{fixture.room.id}/git/status", headers=headers)
    assert response.status_code == 404, response.text

@pytest.mark.asyncio
async def test_concurrent_last_owner_demote_and_close_never_create_closed_ownerless_room(client, db):
    fixture = await _seed_room(db)

    demote, close = await asyncio.gather(
        client.put(
            f"/api/v1/rooms/{fixture.room.id}/role",
            headers=_headers(fixture.owner),
            json={"user_id": fixture.owner.id, "role": "member"},
        ),
        client.delete(f"/api/v1/rooms/{fixture.room.id}", headers=_headers(fixture.owner)),
    )

    assert demote.status_code < 500, demote.text
    assert close.status_code < 500, close.text
    async with test_session() as check:
        room = await check.get(Room, fixture.room.id)
        owners = await check.scalar(
            select(func.count()).select_from(RoomPermission).where(
                RoomPermission.room_id == fixture.room.id,
                RoomPermission.role == "owner",
            )
        )
    assert room is not None
    assert room.is_active is False
    assert owners == 1

@pytest.mark.asyncio
async def test_concurrent_last_owner_remove_and_close_never_create_closed_ownerless_room(client, db):
    fixture = await _seed_room(db)

    remove, close = await asyncio.gather(
        client.delete(f"/api/v1/rooms/{fixture.room.id}/members/{fixture.owner.id}", headers=_headers(fixture.owner)),
        client.delete(f"/api/v1/rooms/{fixture.room.id}", headers=_headers(fixture.owner)),
    )

    assert remove.status_code < 500, remove.text
    assert close.status_code < 500, close.text
    async with test_session() as check:
        room = await check.get(Room, fixture.room.id)
        owners = await check.scalar(
            select(func.count()).select_from(RoomPermission).where(
                RoomPermission.room_id == fixture.room.id,
                RoomPermission.role == "owner",
            )
        )
    assert room is not None
    assert room.is_active is False
    assert owners == 1

@pytest.mark.asyncio
@given(
    control=st.sampled_from("\x00\x01\x07\x1f\x7f"),
    suffix_size=st.integers(min_value=0, max_value=80),
)
@hypothesis_settings(max_examples=10, **PBT_SETTINGS)
async def test_hypothesis_permission_control_and_length_inputs_are_clean_4xx(client, db, control, suffix_size):
    fixture = await _seed_room(db)
    bad_user_id = control + ("x" * suffix_size)
    responses = await asyncio.gather(
        client.put(
            f"/api/v1/rooms/{fixture.room.id}/role",
            headers=_headers(fixture.owner),
            json={"user_id": bad_user_id, "role": "member"},
        ),
        client.post(
            f"/api/v1/rooms/{fixture.room.id}/invite",
            headers=_headers(fixture.owner),
            json={"username": bad_user_id[:64] or "x", "role": "member"},
        ),
    )
    assert all(400 <= response.status_code < 500 for response in responses), [
        (response.status_code, response.text) for response in responses
    ]

@pytest.mark.asyncio
@given(
    username_tail=st.text(alphabet=st.sampled_from("a\x00\x01\x7f"), min_size=0, max_size=12),
    password_tail=st.text(alphabet=st.sampled_from("p\x00\x01"), min_size=0, max_size=8),
)
@hypothesis_settings(max_examples=8, **PBT_SETTINGS)
async def test_hypothesis_auth_control_inputs_never_produce_5xx(client, username_tail, password_tail):
    username = "w94control" + username_tail
    password = "password123" + password_tail
    responses = await asyncio.gather(
        client.post("/api/v1/auth/register", json={
            "username": username,
            "password": password[:128],
            "display_name": "Wave94",
        }),
        client.post("/api/v1/auth/login", json={
            "username": username,
            "password": password[:128],
        }),
    )
    assert all(response.status_code < 500 for response in responses), [
        (response.status_code, response.text) for response in responses
    ]

@pytest.mark.asyncio
async def test_gateway_health_details_strips_url_credentials_query_and_fragment(client, monkeypatch):
    from app.config import get_settings
    secret = "wave94b-url-secret"
    monkeypatch.setattr(
        get_settings(),
        "a2a_public_url",
        f"https://user:{secret}@gateway.example.test:8443/a2a?token={secret}#fragment",
    )

    response = await client.get("/health/details")

    assert response.status_code == 200, response.text
    assert secret not in response.text
    assert "fragment" not in response.text
    assert response.json()["a2a_public_url"] == "https://gateway.example.test:8443/a2a"


@pytest.mark.asyncio
async def test_gateway_health_payloads_do_not_expose_secret_or_diagnostic_details(client):
    from app.config import get_settings
    secret = get_settings().auth_secret_key
    for path in ("/health", "/ready", "/health/details"):
        response = await client.get(path)
        assert response.status_code in (200, 503), response.text
        assert secret not in response.text
        assert "diagnostic" not in response.text
        assert "Traceback" not in response.text
        assert "postgresql+asyncpg" not in response.text
