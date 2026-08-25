# Task 5: 本仓库 — `runner.py` 后台任务注册表

> 来源：docs/superpowers/plans/2026-08-26-specmodule-mcp-mvp.md（Task 5）。
> 这是你的需求单——所有精确值（签名、测试用例、代码）以此为准，逐字使用。

**Files:**
- Create: `specmodule_mcp/runner.py`
- Create: `tests/test_runner.py`

**Interfaces:**
- Consumes: 无（纯 asyncio）
- Produces: `RunManager.submit(run_id: str, factory: Callable[[], Awaitable[None]]) -> dict`（`{"run_id", "accepted": True}` 或 `{"error": "already running: <id>"}`）；`RunManager.error(run_id) -> str | None`。task 内异常捕获 → 记入 error（CancelledError 重抛）。状态唯一来源是磁盘——task 不保存结果。

## Step 1: 写失败测试

创建 `tests/test_runner.py`：

```python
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
async def test_finished_allows_resubmit():
    m = RunManager()

    async def factory():
        pass

    m.submit("r1", factory)
    await asyncio.sleep(0.02)
    assert m.submit("r1", factory)["accepted"] is True
```

## Step 2: 运行测试确认失败

Run（本仓库根）：`python -m pytest tests/test_runner.py -q`
Expected: FAIL — ImportError（runner.py 不存在）。

## Step 3: 实现 runner.py

创建 `specmodule_mcp/runner.py`：

```python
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
        """提交后台运行。同 run_id 未完成 → {"error": "already running"}。"""
        task = self._tasks.get(run_id)
        if task is not None and not task.done():
            return {"error": f"already running: {run_id}"}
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
```

## Step 4: 运行测试确认通过

Run：`python -m pytest tests/test_runner.py -q`
Expected: PASS（4 passed）。

## Step 5: 提交

```bash
git add specmodule_mcp/runner.py tests/test_runner.py
git commit -m "feat: RunManager 后台任务注册表（单写者 + 异常捕获）"
```
