"""RunManager：后台线程生命周期、单写者、异常捕获。"""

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
    for _ in range(100):
        if called:
            break
        await asyncio.sleep(0.01)
    assert called == [1]
    for _ in range(100):
        if m._states.get("r1") == "done":
            break
        await asyncio.sleep(0.01)
    assert m._states["r1"] == "done"


@pytest.mark.asyncio
async def test_duplicate_running_rejected():
    m = RunManager()

    async def factory():
        await asyncio.sleep(5)

    assert m.submit("r1", factory)["accepted"] is True
    # 提交后状态同步置 running → 同 tick 二次提交被拒
    assert m.submit("r1", factory) == {"error": "already running: r1"}


@pytest.mark.asyncio
async def test_error_captured():
    m = RunManager()

    async def factory():
        raise ValueError("boom")

    m.submit("r1", factory)
    for _ in range(100):
        if m.error("r1"):
            break
        await asyncio.sleep(0.01)
    assert m.error("r1") == "ValueError: boom"


@pytest.mark.asyncio
async def test_finished_rejects_resubmit():
    m = RunManager()

    async def factory():
        pass

    m.submit("r1", factory)
    for _ in range(100):
        if m._states.get("r1") == "done":
            break
        await asyncio.sleep(0.01)
    assert m.submit("r1", factory) == {"error": "already completed: r1"}
