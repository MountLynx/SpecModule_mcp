"""后台运行管理：run_id → asyncio.Task 注册表（单写者）。"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Awaitable, Callable

log = logging.getLogger(__name__)


class RunManager:
    """run 工具的后台执行器。

    submit 同步校验后建 task 立刻返回 run_id；task 内异常捕获进 error 表。
    状态唯一来源是磁盘（run.sqlite + status.json）——task 不保存结果。
    """

    def __init__(self) -> None:
        self._tasks: dict[str, asyncio.Task] = {}
        self._errors: dict[str, str] = {}

    def submit(
        self, run_id: str, factory: Callable[[], Awaitable[None]]
    ) -> dict[str, Any]:
        """提交后台运行。同 run_id：未完成 → {"error": "already running"}；已完成 → {"error": "already completed"}。"""
        task = self._tasks.get(run_id)
        if task is not None and not task.done():
            return {"error": f"already running: {run_id}"}
        if task is not None:
            return {"error": f"already completed: {run_id}"}
        new_task = asyncio.create_task(self._execute(run_id, factory))
        self._tasks[run_id] = new_task
        return {"run_id": run_id, "accepted": True}

    def error(self, run_id: str) -> str | None:
        """运行异常信息（task 内部捕获后记录）。"""
        return self._errors.get(run_id)

    async def _execute(
        self, run_id: str, factory: Callable[[], Awaitable[None]]
    ) -> None:
        try:
            await factory()
        except asyncio.CancelledError:
            raise
        except Exception as e:
            self._errors[run_id] = f"{type(e).__name__}: {e}"
            log.exception("run %s 失败", run_id)
