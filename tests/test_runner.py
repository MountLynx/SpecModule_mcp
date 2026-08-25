"""RunManager：后台任务生命周期、单写者、异常捕获。"""

import asyncio

import pytest

from specmodule_mcp.runner import RunManager


@pytest.mark.asyncio
async def test_submit_returns_run_id_and_executes():
    m = RunManager()
    called = []

    async def factory():
        called.append(1)

    res = m.submit("r1", factory)
    assert res == {"run_id": "r1", "accepted": True}
    await asyncio.sleep(0.02)
    assert called == [1]


@pytest.mark.asyncio
async def test_duplicate_running_rejected():
    m = RunManager()
    started = asyncio.Event()

    async def factory():
        started.set()
        await asyncio.Event().wait()   # 挂住直到被取消

    m.submit("r1", factory)
    await started.wait()
    assert m.submit("r1", factory) == {"error": "already running: r1"}
    for t in m._tasks.values():
        t.cancel()


@pytest.mark.asyncio
async def test_error_captured():
    m = RunManager()

    async def factory():
        raise ValueError("boom")

    m.submit("r1", factory)
    await asyncio.sleep(0.02)
    assert m.error("r1") == "ValueError: boom"


@pytest.mark.asyncio
async def test_finished_rejects_resubmit():
    m = RunManager()

    async def factory():
        pass

    m.submit("r1", factory)
    await asyncio.sleep(0.02)
    assert m.submit("r1", factory) == {"error": "already completed: r1"}
