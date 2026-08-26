"""后台运行管理：run_id → 工作线程注册表（单写者，线程隔离执行）。"""

from __future__ import annotations

import asyncio
import logging
import threading
from typing import Any, Awaitable, Callable

log = logging.getLogger(__name__)

_RUNNING = "running"
_DONE = "done"


async def _registered_factory(
    run_id: str,
    factory: Callable[[], Awaitable[None]],
    manager: "RunManager",
) -> None:
    """登记本任务/事件循环到取消注册表（cancel 经 call_soon_threadsafe 派发）。"""
    manager._register_active(run_id, asyncio.current_task(),
                             asyncio.get_running_loop())
    try:
        await factory()
    finally:
        manager._unregister_active(run_id)


def _run_in_thread(
    run_id: str,
    factory: Callable[[], Awaitable[None]],
    errors: dict[str, str],
    states: dict[str, str],
    manager: "RunManager",
) -> None:
    """线程入口：独立事件循环执行运行（库 CLI 同款 asyncio.run 语义）。

    为什么必须线程隔离（Windows + mcp SDK 1.29 实测）：事件循环内同步
    subprocess（command 节点渲染等）会饿死 stdio writer，导致工具响应
    永久丢失；线程内子循环执行后，服务器循环永不被阻塞。daemon 线程：
    服务器进程退出即随进程终止（运行中断，status.json 停在 running，
    由 status.stale 兜底提示）。
    """
    try:
        asyncio.run(_registered_factory(run_id, factory, manager))
    except asyncio.CancelledError:
        pass
    except Exception as e:
        errors[run_id] = f"{type(e).__name__}: {e}"
        log.exception("run %s 失败", run_id)
    finally:
        states[run_id] = _DONE


class RunManager:
    """run/resume 工具的后台执行器。

    submit 同步校验后启动工作线程并立刻返回 run_id；线程内异常捕获进
    error 表。状态唯一来源是磁盘（run.sqlite + status.json）——线程不保存结果。
    run_id 一次性（submit）：服务器生命周期内同 run_id 不可重跑；resume 例外
    （submit_continue）：允许复用已完成的 run_id（同一 run.sqlite 续跑）。
    """

    def __init__(self) -> None:
        self._threads: dict[str, threading.Thread] = {}
        self._states: dict[str, str] = {}
        self._errors: dict[str, str] = {}
        self._active: dict[str, tuple[asyncio.Task, asyncio.AbstractEventLoop]] = {}

    def _launch(self, run_id: str,
                factory: Callable[[], Awaitable[None]]) -> dict[str, Any]:
        # 清旧 error：run_id 复用（submit_continue）不渗入前次失败/取消注记
        self._errors.pop(run_id, None)
        thread = threading.Thread(
            target=_run_in_thread,
            args=(run_id, factory, self._errors, self._states, self),
            name=f"specmodule-run-{run_id}",
            daemon=True,
        )
        self._threads[run_id] = thread
        self._states[run_id] = _RUNNING
        thread.start()
        return {"run_id": run_id, "accepted": True}

    def submit(
        self, run_id: str, factory: Callable[[], Awaitable[None]]
    ) -> dict[str, Any]:
        """提交后台运行（一次性 run_id）。运行中/已用过 → error。"""
        state = self._states.get(run_id)
        if state == _RUNNING:
            return {"error": f"already running: {run_id}"}
        if state == _DONE:
            return {"error": f"already completed: {run_id}"}
        return self._launch(run_id, factory)

    def submit_continue(
        self, run_id: str, factory: Callable[[], Awaitable[None]]
    ) -> dict[str, Any]:
        """续跑提交（resume 专用）：DONE/未知 run_id 可复用，RUNNING 拒绝。

        未知 = 服务器重启后磁盘上已有 run（前置存在性检查在 resume_tool）。
        """
        state = self._states.get(run_id)
        if state == _RUNNING:
            return {"error": f"already running: {run_id}"}
        return self._launch(run_id, factory)

    def cancel(self, run_id: str) -> dict[str, Any]:
        """任务级取消（Ctrl+C 同语义）：当前 await 点中断，phase → cancelled。

        error 注记让 status 立即可见——防早期阶段（translating 等）取消后
        phase 停中间态而 stale 只盯 running 的盲区。仅支持本服务器启动的运行。
        """
        active = self._active.get(run_id)
        if active is None:
            state = self._states.get(run_id)
            if state == _RUNNING:
                return {"error": f"运行刚提交尚未就绪，请稍后重试: {run_id}"}
            if state == _DONE:
                return {"error": f"not running: {run_id}（已结束）"}
            return {"error": f"cancel 仅支持本服务器启动的运行: {run_id}"}
        task, loop = active
        try:
            loop.call_soon_threadsafe(task.cancel)
        except RuntimeError:
            return {"error": f"not running: {run_id}（已结束）"}
        # 注记仅在派发成功后写入——派发失败（运行恰好完成、loop 已关）时
        # 不得给成功完成的 run 残留 cancelled（status 会合并 manager.error）。
        self._errors[run_id] = "cancelled（用户请求）"
        return {
            "run_id": run_id,
            "cancelling": True,
            "note": "当前 tick 的 await 点中断（LLM 调用最长 ~60s）；"
                    "status.phase 将转为 cancelled",
        }

    def error(self, run_id: str) -> str | None:
        """运行异常信息（线程内捕获后记录）。"""
        return self._errors.get(run_id)

    def _register_active(self, run_id: str, task: asyncio.Task,
                         loop: asyncio.AbstractEventLoop) -> None:
        self._active[run_id] = (task, loop)

    def _unregister_active(self, run_id: str) -> None:
        self._active.pop(run_id, None)
