"""Unit and async lifecycle tests for VET timezone utilities and Render self-ping keep-alive."""

from __future__ import annotations

import asyncio
import logging
import sys
from collections.abc import Coroutine
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, TypeVar

import httpx
import pytest

BACK_DIR = Path(__file__).resolve().parents[1]
if str(BACK_DIR) not in sys.path:
    sys.path.insert(0, str(BACK_DIR))

T = TypeVar("T")


class _NoopWakeupSocket:
    """Stub socket returning -1 so signal.set_wakeup_fd does not require a loopback socketpair."""

    def fileno(self) -> int:
        return -1


if sys.platform == "win32":

    class _SandboxSafeProactorLoop(asyncio.ProactorEventLoop):
        """ProactorEventLoop without a loopback self-pipe for restricted Windows sandboxes."""

        def _make_self_pipe(self) -> None:
            self._ssock = None
            self._csock = _NoopWakeupSocket()
            self._internal_fds = 0

        def _close_self_pipe(self) -> None:
            self._csock = None

        def _write_to_self(self) -> None:
            pass

        def _loop_self_reading(self, f: Any = None) -> None:
            pass


def _run_async(coro: Coroutine[Any, Any, T]) -> T:
    """Run an async coroutine without spawning a loopback socketpair on Windows."""
    if sys.platform == "win32":
        with asyncio.Runner(loop_factory=_SandboxSafeProactorLoop) as runner:
            return runner.run(coro)
    return asyncio.run(coro)


def test_time_utils_constants_and_vet_conversion() -> None:
    from app.core.time_utils import (
        ACTIVE_END_HOUR,
        ACTIVE_START_HOUR,
        VET_TZ,
        format_vet_iso,
        now_vet,
        to_vet,
    )

    assert ACTIVE_START_HOUR == 7
    assert ACTIVE_END_HOUR == 20
    assert VET_TZ.utcoffset(None) == timedelta(hours=-4)
    assert VET_TZ.tzname(None) == "VET"

    current = now_vet()
    assert current.tzinfo == VET_TZ

    naive = datetime(2026, 12, 7, 10, 30, 15)
    converted_naive = to_vet(naive)
    assert converted_naive.tzinfo == VET_TZ
    assert converted_naive.hour == 10
    assert converted_naive.minute == 30

    utc_dt = datetime(2026, 12, 7, 15, 0, 5, 987654, tzinfo=timezone.utc)
    converted_utc = to_vet(utc_dt)
    assert converted_utc.tzinfo == VET_TZ
    assert (converted_utc.hour, converted_utc.minute, converted_utc.second) == (11, 0, 5)

    formatted = format_vet_iso(utc_dt)
    assert formatted == "2026-12-07T11:00:05-04:00"


@pytest.mark.parametrize(
    ("dt", "expected"),
    [
        (datetime(2026, 12, 7, 6, 59, 59, tzinfo=timezone(timedelta(hours=-4))), False),
        (datetime(2026, 12, 7, 7, 0, 0, tzinfo=timezone(timedelta(hours=-4))), True),
        (datetime(2026, 12, 7, 11, 0, 0, tzinfo=timezone.utc), True),
        (datetime(2026, 12, 7, 19, 59, 59, tzinfo=timezone(timedelta(hours=-4))), True),
        (datetime(2026, 12, 7, 20, 0, 0, tzinfo=timezone(timedelta(hours=-4))), False),
        (datetime(2026, 12, 8, 0, 0, 0, tzinfo=timezone.utc), False),
        (datetime(2026, 12, 7, 12, 0, 0), True),
        (datetime(2026, 12, 7, 6, 59, 59), False),
        (datetime(2026, 12, 7, 20, 0, 0), False),
    ],
)
def test_is_self_ping_allowed_boundaries(dt: datetime, expected: bool) -> None:
    from app.core.time_utils import is_self_ping_allowed

    assert is_self_ping_allowed(dt) is expected


def test_health_check_preserves_keys_and_emits_vet_timestamp() -> None:
    from app.main import health_check

    payload = health_check()
    assert payload["status"] == "ok"
    assert payload["service"] == "cierre-contable-api"
    assert payload["fastapi_available"] in {"true", "false"}

    timestamp = payload["timestamp_vet"]
    assert timestamp.endswith("-04:00")
    parsed = datetime.fromisoformat(timestamp)
    assert parsed.utcoffset() == timedelta(hours=-4)
    assert parsed.microsecond == 0


def test_resolve_self_ping_url_variants(monkeypatch: pytest.MonkeyPatch) -> None:
    from app.main import _resolve_self_ping_url

    monkeypatch.setenv("RENDER_EXTERNAL_URL", "  https://cierre-api.onrender.com/  ")
    monkeypatch.setenv("PORT", "9000")
    assert _resolve_self_ping_url() == "https://cierre-api.onrender.com/api/health"

    monkeypatch.delenv("RENDER_EXTERNAL_URL", raising=False)
    monkeypatch.setenv("PORT", "10000")
    assert _resolve_self_ping_url() == "http://localhost:10000/api/health"

    monkeypatch.delenv("PORT", raising=False)
    assert _resolve_self_ping_url() == "http://localhost:8000/api/health"

    monkeypatch.setenv("PORT", "")
    assert _resolve_self_ping_url() == "http://localhost:8000/api/health"

    monkeypatch.setenv("PORT", "   ")
    assert _resolve_self_ping_url() == "http://localhost:8000/api/health"

    monkeypatch.setenv("RENDER_EXTERNAL_URL", "   ")
    monkeypatch.setenv("PORT", " 8080 ")
    assert _resolve_self_ping_url() == "http://localhost:8080/api/health"


def test_should_enable_self_ping_env_and_pytest_gating(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from app.main import _should_enable_self_ping

    monkeypatch.delenv("SELF_PING_ENABLED", raising=False)
    monkeypatch.setenv("PYTEST_CURRENT_TEST", "test_keepalive.py::test_example")
    assert _should_enable_self_ping() is False

    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    assert _should_enable_self_ping() is True

    monkeypatch.setenv("PYTEST_CURRENT_TEST", "test_keepalive.py::test_example")
    for truthy in ("1", "true", "TRUE", "yes", "on"):
        monkeypatch.setenv("SELF_PING_ENABLED", truthy)
        assert _should_enable_self_ping() is True

    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    for falsy in ("0", "false", "FALSE", "no", "off"):
        monkeypatch.setenv("SELF_PING_ENABLED", falsy)
        assert _should_enable_self_ping() is False


def test_self_ping_loop_executes_get_during_active_window(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    import app.main as main_module

    monkeypatch.setattr(main_module, "is_self_ping_allowed", lambda: True)
    seen_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        return httpx.Response(200, json={"status": "ok"})

    async def scenario() -> None:
        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as client:
            await main_module._self_ping_loop(
                "http://localhost:8000/api/health",
                initial_delay=0,
                interval=0,
                client=client,
                max_iterations=2,
            )

    with caplog.at_level(logging.INFO, logger=main_module.__name__):
        _run_async(scenario())

    assert seen_urls == [
        "http://localhost:8000/api/health",
        "http://localhost:8000/api/health",
    ]
    assert any("[INFO]" in rec.message and "200" in rec.message for rec in caplog.records)


def test_self_ping_loop_skips_outside_active_window(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    import app.main as main_module

    monkeypatch.setattr(main_module, "is_self_ping_allowed", lambda: False)
    seen_urls: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_urls.append(str(request.url))
        return httpx.Response(200)

    async def scenario() -> None:
        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as client:
            await main_module._self_ping_loop(
                "http://localhost:8000/api/health",
                initial_delay=0,
                interval=0,
                client=client,
                max_iterations=1,
            )

    with caplog.at_level(logging.INFO, logger=main_module.__name__):
        _run_async(scenario())

    assert seen_urls == []
    assert any("[INFO]" in rec.message for rec in caplog.records)


def test_self_ping_loop_survives_request_error(
    monkeypatch: pytest.MonkeyPatch,
    caplog: pytest.LogCaptureFixture,
) -> None:
    import app.main as main_module

    monkeypatch.setattr(main_module, "is_self_ping_allowed", lambda: True)
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise httpx.ConnectError("connection reset", request=request)
        return httpx.Response(200, json={"status": "ok"})

    async def scenario() -> None:
        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as client:
            await main_module._self_ping_loop(
                "http://localhost:8000/api/health",
                initial_delay=0,
                interval=0,
                client=client,
                max_iterations=2,
            )

    with caplog.at_level(logging.INFO, logger=main_module.__name__):
        _run_async(scenario())

    assert attempts == 2
    assert any("[WARN]" in rec.message for rec in caplog.records)


def test_self_ping_loop_opens_fresh_client_per_ping(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.main as main_module

    monkeypatch.setattr(main_module, "is_self_ping_allowed", lambda: True)
    created_clients = 0

    class _FakeAsyncClient:
        def __init__(self, *, timeout: float) -> None:
            nonlocal created_clients
            created_clients += 1
            self.timeout = timeout

        async def __aenter__(self) -> _FakeAsyncClient:
            return self

        async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
            return None

        async def get(self, url: str) -> httpx.Response:
            return httpx.Response(200, request=httpx.Request("GET", url))

    monkeypatch.setattr(main_module.httpx, "AsyncClient", _FakeAsyncClient)

    _run_async(
        main_module._self_ping_loop(
            "http://localhost:8000/api/health",
            initial_delay=0,
            interval=0,
            timeout=15.0,
            max_iterations=2,
        )
    )

    assert created_clients == 2


def test_self_ping_loop_exits_cleanly_on_cancellation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.main as main_module

    monkeypatch.setattr(main_module, "is_self_ping_allowed", lambda: True)

    async def scenario() -> None:
        task = asyncio.create_task(
            main_module._self_ping_loop(
                "http://localhost:8000/api/health",
                initial_delay=60,
                interval=60,
            )
        )
        await asyncio.sleep(0)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        assert task.cancelled()

    _run_async(scenario())


def test_lifespan_spawns_and_cancels_task_when_enabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.main as main_module

    monkeypatch.setenv("SELF_PING_ENABLED", "true")
    monkeypatch.setenv("RENDER_EXTERNAL_URL", "https://cierre-api.onrender.com/")
    started_urls: list[str] = []
    cancelled_flag = False

    async def fake_loop(url: str, **_: Any) -> None:
        nonlocal cancelled_flag
        started_urls.append(url)
        try:
            await asyncio.sleep(60)
        except asyncio.CancelledError:
            cancelled_flag = True
            raise

    monkeypatch.setattr(main_module, "_self_ping_loop", fake_loop)
    application = main_module.create_app()
    assert application is not None

    async def scenario() -> None:
        async with main_module.lifespan(application):
            task = application.state.self_ping_task
            assert isinstance(task, asyncio.Task)
            await asyncio.sleep(0)
            assert not task.done()
            assert started_urls == ["https://cierre-api.onrender.com/api/health"]

        assert application.state.self_ping_task.done()
        assert cancelled_flag is True

    _run_async(scenario())


def test_lifespan_skips_task_when_disabled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import app.main as main_module

    monkeypatch.setenv("SELF_PING_ENABLED", "false")
    application = main_module.create_app()
    assert application is not None

    async def scenario() -> None:
        async with main_module.lifespan(application):
            assert application.state.self_ping_task is None

    _run_async(scenario())
