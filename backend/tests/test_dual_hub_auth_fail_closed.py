"""Two real production-mode Hub processes share Redis and fail closed on outage."""
from __future__ import annotations

import asyncio
import os
import uuid
from urllib.parse import urlsplit

import httpx
import pytest
import redis

from conftest import engine as isolated_engine
from pg_harness import dual_hub_processes
from test_migration_after_upgrade_linux import (
    _alembic_upgrade,
    _base_database_name,
    _fresh_database_url,
    _pg_connect_admin,
    _quote_ident,
)

pytestmark = [
    pytest.mark.asyncio,
    pytest.mark.skipif(isolated_engine.dialect.name != "postgresql", reason="requires real PostgreSQL"),
]


class RedisTcpProxy:
    """Small loopback TCP proxy whose close also resets in-flight client connections."""

    def __init__(self, upstream_host: str, upstream_port: int):
        self.upstream_host = upstream_host
        self.upstream_port = upstream_port
        self.server: asyncio.base_events.Server | None = None
        self.connections: set[tuple[asyncio.StreamWriter, asyncio.StreamWriter]] = set()
        self.port = 0

    async def start(self) -> None:
        self.server = await asyncio.start_server(self._handle, "127.0.0.1", 0)
        self.port = self.server.sockets[0].getsockname()[1]

    async def _close_writer(self, writer: asyncio.StreamWriter) -> None:
        if writer.is_closing():
            return
        writer.close()
        try:
            await writer.wait_closed()
        except (ConnectionError, BrokenPipeError):
            pass

    async def _pipe(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        try:
            while data := await reader.read(65536):
                writer.write(data)
                await writer.drain()
        except (ConnectionError, asyncio.IncompleteReadError, BrokenPipeError):
            pass

    async def _handle(self, client_reader: asyncio.StreamReader, client_writer: asyncio.StreamWriter) -> None:
        try:
            upstream_reader, upstream_writer = await asyncio.open_connection(
                self.upstream_host, self.upstream_port,
            )
        except OSError:
            await self._close_writer(client_writer)
            return
        pair = (client_writer, upstream_writer)
        self.connections.add(pair)
        tasks = [
            asyncio.create_task(self._pipe(client_reader, upstream_writer)),
            asyncio.create_task(self._pipe(upstream_reader, client_writer)),
        ]
        try:
            _, pending = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in pending:
                task.cancel()
        finally:
            self.connections.discard(pair)
            await self._close_writer(client_writer)
            await self._close_writer(upstream_writer)

    async def close(self) -> None:
        if self.server is not None:
            self.server.close()
        writers = [writer for pair in self.connections for writer in pair]
        for writer in writers:
            # close() can wait for stream teardown while the peer keeps its side
            # open.  abort() is deliberate here: the test is simulating a network
            # partition and every pooled Redis connection must fail immediately.
            writer.transport.abort()
        if self.server is not None:
            await self.server.wait_closed()
        # Let each proxy task observe the reset and remove its pair.
        for _ in range(20):
            if not self.connections:
                break
            await asyncio.sleep(0.01)


def _clear_rate_limit_keys(redis_url: str) -> None:
    with redis.Redis.from_url(redis_url, decode_responses=True) as client:
        keys = list(client.scan_iter("mapr:ratelimit:*"))
        if keys:
            client.delete(*keys)


async def _wrong_login(client: httpx.AsyncClient, hub_url: str, username: str) -> httpx.Response:
    return await client.post(
        hub_url + "/api/v1/auth/login",
        json={"username": username, "password": "definitely-wrong-password"},
    )


async def test_two_production_hubs_share_global_limit_then_fail_closed_on_redis_outage(tmp_path):
    base = _base_database_name()
    admin = await _pg_connect_admin()
    created = None
    upstream = urlsplit(os.environ.get("MAPR_TEST_REDIS_URL") or "redis://127.0.0.1:6379")
    proxy = RedisTcpProxy(upstream.hostname or "127.0.0.1", upstream.port or 6379)
    # Use a separate database so clearing rate-limit keys cannot affect fixture clients.
    upstream = upstream._replace(path="/15", query="", fragment="")
    try:
        created, database_url = _fresh_database_url(base)
        ident = await _quote_ident(admin, created)
        await admin.execute(f"CREATE DATABASE {ident} TEMPLATE template0")
        _alembic_upgrade(database_url)

        await proxy.start()
        _, separator, _ = upstream.netloc.rpartition("@")
        credentials = upstream.netloc.rsplit("@", 1)[0] + separator if separator else ""
        proxy_url = upstream._replace(netloc=f"{credentials}127.0.0.1:{proxy.port}").geturl()
        username = f"prod-limit-{uuid.uuid4().hex[:10]}"
        secret = "a1b2c3d4e5f6g7h8i9j0k1l2m3n4o5p6"
        extra_env = {
            "MAPR_ENVIRONMENT": "production",
            "ENVIRONMENT": "production",
            "MAPR_AUTH_SECRET_KEY": secret,
            "MAPR_DATABASE_URL": database_url,
            "MAPR_REDIS_URL": proxy_url,
            "MAPR_TEST_REDIS_URL": "",
            "MAPR_TEST_DATABASE_URL": "",
            "MAPR_TESTING": "",
        }
        async with dual_hub_processes(
            tmp_path, None, crash_type="none", extra_env=extra_env,
        ) as hubs:
            async with httpx.AsyncClient(trust_env=False, timeout=8) as client:
                _clear_rate_limit_keys(upstream.geturl())
                registered = await client.post(
                    hubs.a.url + "/api/v1/auth/register",
                    json={"username": username, "password": "correct-horse-123", "display_name": username},
                )
                assert registered.status_code == 200, registered.text
                _clear_rate_limit_keys(upstream.geturl())

                responses = await asyncio.gather(*(
                    [_wrong_login(client, hubs.a.url, username) for _ in range(3)]
                    + [_wrong_login(client, hubs.b.url, username) for _ in range(3)]
                ))
                codes = [response.status_code for response in responses]
                assert codes.count(401) == 5, codes
                assert codes.count(429) == 1, codes

                # Restart the global window, then make the shared reservation
                # store unreachable without restarting either application.
                _clear_rate_limit_keys(upstream.geturl())
                await proxy.close()
                outage = await asyncio.gather(
                    _wrong_login(client, hubs.a.url, username),
                    _wrong_login(client, hubs.b.url, username),
                )
                assert [response.status_code for response in outage] == [503, 503], [
                    (response.status_code, response.text) for response in outage
                ]
                assert all(response.headers.get("retry-after") == "5" for response in outage)
    finally:
        await proxy.close()
        if created is not None:
            ident = await _quote_ident(admin, created)
            await admin.execute(
                "SELECT pg_terminate_backend(pid) FROM pg_stat_activity "
                "WHERE datname = $1 AND pid <> pg_backend_pid()",
                created,
            )
            await admin.execute(f"DROP DATABASE IF EXISTS {ident}")
        await admin.close()
