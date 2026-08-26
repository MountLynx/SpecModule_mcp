"""RunManager：后台线程生命周期、单写者、异常捕获。"""

import asyncio
import time

import pytest

from specmodule_mcp.runner import _RUNNING, RunManager


async def _fast_factory():
    await asyncio.sleep(0)


async def _slow_factory():
    await asyncio.sleep(30)


class _DeadTask:
    """占位任务：loop 已关时 call_soon_threadsafe 先抛 RuntimeError，回调不会执行。"""

    def cancel(self):
        pass


def _wait_registered(m, run_id, timeout=2.0):
    """等工作线程把任务登记进取消注册表。

    真实场景 accepted→cancel 至少隔一次 MCP 往返（>>注册窗口）；测试里
    submit 后立刻 cancel 会与 _register_active 竞态，先等注册完成。
    """
    for _ in range(int(timeout / 0.01)):
        if run_id in m._active:
            return
        time.sleep(0.01)
    assert run_id in m._active, "注册超时"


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


class TestSubmitContinue:
    def test_unknown_id_accepted(self):
        m = RunManager()
        res = m.submit_continue("rc_1", _fast_factory)
        assert res == {"run_id": "rc_1", "accepted": True}
        m._threads["rc_1"].join(timeout=5)
        assert not m._threads["rc_1"].is_alive()

    def test_running_rejected(self):
        m = RunManager()
        m.submit("rc_2", _slow_factory)
        assert m.submit_continue("rc_2", _slow_factory) == {
            "error": "already running: rc_2"}
        _wait_registered(m, "rc_2")
        m.cancel("rc_2")
        m._threads["rc_2"].join(timeout=10)
        assert not m._threads["rc_2"].is_alive()

    def test_done_can_continue(self):
        m = RunManager()
        m.submit("rc_3", _fast_factory)
        m._threads["rc_3"].join(timeout=5)
        assert not m._threads["rc_3"].is_alive()
        res = m.submit_continue("rc_3", _fast_factory)
        assert res["accepted"] is True
        m._threads["rc_3"].join(timeout=5)
        assert not m._threads["rc_3"].is_alive()
        assert m._states["rc_3"] == "done"

    def test_continue_clears_stale_error(self):
        m = RunManager()

        async def boom():
            raise ValueError("boom")

        m.submit("rc_6", boom)
        m._threads["rc_6"].join(timeout=5)
        assert not m._threads["rc_6"].is_alive()
        assert m.error("rc_6") == "ValueError: boom"
        res = m.submit_continue("rc_6", _fast_factory)
        assert res["accepted"] is True
        m._threads["rc_6"].join(timeout=5)
        assert not m._threads["rc_6"].is_alive()
        assert m._states["rc_6"] == "done"
        assert m.error("rc_6") is None


class TestCancel:
    def test_cancel_running_task(self):
        m = RunManager()
        m.submit("rc_4", _slow_factory)
        _wait_registered(m, "rc_4")
        res = m.cancel("rc_4")
        assert res["cancelling"] is True
        assert res["note"]
        m._threads["rc_4"].join(timeout=10)
        assert not m._threads["rc_4"].is_alive()
        assert m.error("rc_4") == "cancelled（用户请求）"

    def test_cancel_unknown(self):
        m = RunManager()
        assert m.cancel("nope") == {"error": "cancel 仅支持本服务器启动的运行: nope"}

    def test_cancel_after_done(self):
        m = RunManager()
        m.submit("rc_5", _fast_factory)
        m._threads["rc_5"].join(timeout=5)
        assert not m._threads["rc_5"].is_alive()
        assert m.cancel("rc_5") == {"error": "not running: rc_5（已结束）"}

    def test_cancel_after_done_leaves_error_clean(self):
        m = RunManager()
        m.submit("rc_7", _fast_factory)
        m._threads["rc_7"].join(timeout=5)
        assert not m._threads["rc_7"].is_alive()
        assert m.cancel("rc_7") == {"error": "not running: rc_7（已结束）"}
        assert m.error("rc_7") is None
        # 竞态窗口模拟：cancel 已取到 _active 条目、运行恰好完成（loop 已关）
        # → call_soon_threadsafe 抛 RuntimeError（回调不执行），派发失败
        # 不得给成功完成的 run 残留 cancelled 注记（status 会合并 manager.error）
        closed = asyncio.new_event_loop()
        closed.close()
        m._active["rc_7"] = (_DeadTask(), closed)
        assert m.cancel("rc_7") == {"error": "not running: rc_7（已结束）"}
        assert m.error("rc_7") is None

    def test_cancel_during_registration_window(self):
        """注册窗口：submit 后毫秒内 cancel——_states 已 RUNNING、_active 未注册。

        直接预置 _states（不 submit）免竞态：真实运行但注册未完成，
        须提示稍后重试，与"非本服务器启动"区分。
        """
        m = RunManager()
        m._states["rc_8b"] = _RUNNING
        assert m.cancel("rc_8b") == {
            "error": "运行刚提交尚未就绪，请稍后重试: rc_8b"}
