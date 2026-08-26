"""后台运行管理：run_id → 工作线程注册表（单写者，线程隔离执行）。"""

from __future__ import annotations

import asyncio
import logging
import threading
from typing import Any, Awaitable, Callable

log = logging.getLogger(__name__)

_RUNNING = "running"
_DONE = "done"


def _run_in_thread(
    run_id: str,
    factory: Callable[[], Awaitable[None]],
    errors: dict[str, str],
    states: dict[str, str],
) -> None:
    """线程入口：独立事件循环执行运行（库 CLI 同款 asyncio.run 语义）。

    为什么必须线程隔离（Windows + mcp SDK 1.29 实测）：事件循环内同步
    subprocess（command 节点渲染等）会饿死 stdio writer，导致工具响应
    永久丢失；线程内子循环执行后，服务器循环永不被阻塞。daemon 线程：
    服务器进程退出即随进程终止（运行中断，status.json 停在 running，
    由 status.stale 兜底提示）。
    """
    try:
        asyncio.run(factory())
    except asyncio.CancelledError:
        pass
    except Exception as e:
        errors[run_id] = f"{type(e).__name__}: {e}"
        log.exception("run %s 失败", run_id)
    finally:
        states[run_id] = _DONE


class RunManager:
    """run 工具的后台执行器。

    submit 同步校验后启动工作线程并立刻返回 run_id；线程内异常捕获进
    error 表。状态唯一来源是磁盘（run.sqlite + status.json）——线程不保存结果。
    run_id 一次性：服务器生命周期内同 run_id 不可重跑（防止时间线混轮、
    stale 后台错误挂到成功运行上）。
    """

    def __init__(self) -> None:
        self._threads: dict[str, threading.Thread] = {}
        self._states: dict[str, str] = {}
        self._errors: dict[str, str] = {}

    def submit(
        self, run_id: str, factory: Callable[[], Awaitable[None]]
    ) -> dict[str, Any]:
        """提交后台运行。运行中 → already running；已用过 → already completed。"""
        state = self._states.get(run_id)
        if state == _RUNNING:
            return {"error": f"already running: {run_id}"}
        if state == _DONE:
            return {"error": f"already completed: {run_id}"}
        thread = threading.Thread(
            target=_run_in_thread,
            args=(run_id, factory, self._errors, self._states),
            name=f"specmodule-run-{run_id}",
            daemon=True,
        )
        self._threads[run_id] = thread
        self._states[run_id] = _RUNNING
        thread.start()
        return {"run_id": run_id, "accepted": True}

    def error(self, run_id: str) -> str | None:
        """运行异常信息（线程内捕获后记录）。"""
        return self._errors.get(run_id)
