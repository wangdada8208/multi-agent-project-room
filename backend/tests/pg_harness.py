"""Shared launch/cleanup harness for real-PostgreSQL loopback hub tests."""
import asyncio
import json
import os
import signal
import socket
import subprocess
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace

import httpx

ROOT = Path(__file__).resolve().parents[2]


def create_test_hub_app():
    """Build one loopback hub app with test-only controls selected by env."""
    from app.main import app
    from app.ws.connection_manager import connection_manager
    from app.a2a.http_protocol import _streams
    from app.a2a import http_protocol
    from app.a2a.sse_global_quota import SSEGlobalQuota
    from app.core.database import engine

    if os.environ.get('TEST_SSE_FAST_POLICY'):
        http_protocol.quota_policy = SSEGlobalQuota(lease_seconds=2, renew_seconds=.3)
    if os.environ.get('TEST_SSE_FAST_POLICY') or os.environ.get('TEST_ROOM_FAST_TTL'):
        original_lifespan = app.router.lifespan_context
        @asynccontextmanager
        async def test_lifespan(app):
            async with original_lifespan(app):
                if os.environ.get('TEST_SSE_FAST_POLICY'):
                    app.state.sse_quota_sweeper.interval = .1
                if os.environ.get('TEST_ROOM_FAST_TTL'):
                    app.state.room_synchronizer.ttl = 3
                yield
        app.router.lifespan_context = test_lifespan

    if os.environ.get('TEST_LISTENER_RESTART'):
        @app.post('/_test/listener/restart')
        async def restart():
            r = app.state.task_reconciler
            await r.wakeup.start(r._on_hint, r._on_reconcile)
            return {'started': True}

    @app.get('/_test/listener')
    async def state():
        r = app.state.task_reconciler
        return {'ready': r.listener_ready, 'pid': r.wakeup._connection.get_server_pid() if r.wakeup._connection else None, 'streams': sum(_streams.values()), 'pool': engine.pool.checkedout()}

    @app.post('/_test/listener/off')
    async def offline():
        await app.state.task_reconciler.wakeup.stop()
        return {'stopped': True}

    if os.environ.get('TEST_CRASH_AFTER_COMMIT'):
        original = connection_manager.broadcast
        crash_type = os.environ.get('TEST_CRASH_TYPE')
        async def broadcast(channel, payload):
            if payload.get('type') == crash_type:
                os._exit(91)
            await original(channel, payload)
        connection_manager.broadcast = broadcast
    return app


@asynccontextmanager
async def dual_hub_processes(tmp_path, actors, *, crash_type, extra_env=None):
    processes = []

    async def start(crash=False):
        from conftest import engine as isolated_engine

        sock = socket.socket()
        sock.bind(('127.0.0.1', 0))
        port = sock.getsockname()[1]
        env = os.environ.copy()
        env.update(MAPR_DATABASE_URL=isolated_engine.url.render_as_string(hide_password=False),
                   PYTHONPATH=str(tmp_path)+':'+str(ROOT / 'backend/tests')+':'+str(ROOT / 'backend')+':'+str(ROOT), PYTHONDONTWRITEBYTECODE='1')
        env.update(extra_env or {})
        if crash:
            env['TEST_CRASH_AFTER_COMMIT'] = '1'
            env['TEST_CRASH_TYPE'] = crash_type
        log = open(tmp_path / f'hub-{len(processes)}.log', 'wb')
        proc = subprocess.Popen([sys.executable, '-m', 'uvicorn', 'pg_harness:create_test_hub_app', '--factory', '--fd', str(sock.fileno()),
            '--no-access-log', '--log-level', 'warning', '--ws', 'websockets-sansio'], env=env, cwd=tmp_path,
            pass_fds=(sock.fileno(),), stdout=log, stderr=log, start_new_session=True)
        sock.close()
        processes.append((proc, log))
        url = f'http://127.0.0.1:{port}'
        async with httpx.AsyncClient(trust_env=False) as client:
            async with asyncio.timeout(10):
                while True:
                    assert proc.poll() is None, (tmp_path / f'hub-{len(processes)-1}.log').read_text()
                    try:
                        if (await client.get(url + '/health')).status_code == 200:
                            break
                    except httpx.TransportError:
                        pass
                    await asyncio.sleep(.05)
        return SimpleNamespace(url=url, ws=f'ws://127.0.0.1:{port}', proc=proc)

    try:
        yield SimpleNamespace(a=await start(), b=await start(), start=start, actors=actors)
    finally:
        # Only PIDs/groups started by this fixture; never search/kill other services.
        errors = []
        for proc, log in processes:
            if proc.poll() is None:
                os.killpg(proc.pid, signal.SIGTERM)
                try:
                    await asyncio.to_thread(proc.wait, 6)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    await asyncio.to_thread(proc.wait, 3)
                    errors.append(proc.pid)
            log.close()
        (tmp_path / 'cleanup.json').write_text(json.dumps({'pids': [p.pid for p, _ in processes],
            'exit_codes': [p.returncode for p, _ in processes], 'forced': errors}))
        assert not errors, f'Hub shutdown stalled: {errors}'
