# Task 8: 本仓库 — `server.py` FastMCP 入口 + 协议冒烟

> 来源：docs/superpowers/plans/2026-08-26-specmodule-mcp-mvp.md（Task 8）。
> 这是你的需求单——所有精确值（签名、测试用例、代码）以此为准，逐字使用。
> 注：Step 5 全量回归预期为 **29 passed**（既有 28 + 本任务 1），计划文档写的 18 是计数笔误。

**Files:**
- Create: `specmodule_mcp/server.py`
- Create: `tests/test_server.py`

**Interfaces:**
- Consumes: `tools` 四函数（Task 6/7：`run_tool(manager, cfg, module, spec, template, tasklist, max_ticks, run_id, mock)` / `status_tool(manager, cfg, run_id)` / `peek_tool(cfg, run_id, path, max_chars)` / `review_tool(cfg, run_id, tick, node, failed_only)`）、`RunManager`、`ServerConfig`、FastMCP（mcp 包 1.x，已钉 <2）
- Produces: `build_server(cfg) -> FastMCP`（注册 run/status/peek/review 四个工具）；`main(argv=None) -> int`（`ServerConfig.from_args` → `build_server` → `mcp.run(transport="stdio")`）；console script `specmodule-mcp`（pyproject 已注册）。

## Step 1: 写失败测试

创建 `tests/test_server.py`：

```python
"""协议层冒烟：子进程 stdio MCP 会话 → 工具注册 + 调用。"""

import asyncio
import json
import os
import sys
from pathlib import Path

import pytest

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

REPO_ROOT = Path(__file__).resolve().parents[1]
LIB_MODULES = (
    REPO_ROOT.parent / "SpecModule" / "examples" / "tutorial" / "modules"
)


async def _call_text(session, name, args):
    """调用工具并解析返回的 JSON 文本（错误以 dict error 键呈现）。"""
    result = await session.call_tool(name, args)
    assert result.isError is False
    return json.loads(result.content[0].text)


@pytest.mark.asyncio
async def test_protocol_smoke(tmp_path):
    env = dict(os.environ)
    env["SPECMODULE_PATH"] = str(LIB_MODULES)
    env["SPECMODULE_HOME"] = str(tmp_path / "home")
    params = StdioServerParameters(
        command=[sys.executable, "-m", "specmodule_mcp.server"],
        args=["--base-dir", str(tmp_path / "runs"), "--modules-dir", str(LIB_MODULES)],
        env=env,
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            listed = await session.list_tools()
            names = {t.name for t in listed.tools}
            assert {"run", "status", "peek", "review"} <= names

            # 不存在的 run → 结构化 error（协议级 isError=False，业务 error 在 dict）
            res = await _call_text(session, "status", {"run_id": "mod_nope"})
            assert res["error"] == "run not found: mod_nope"

            # 端到端：发起 → 轮询 → 审阅
            res = await _call_text(session, "run", {
                "module": "summarizer", "mock": True, "run_id": "proto_1",
            })
            assert res["accepted"] is True
            for _ in range(100):
                st = await _call_text(session, "status", {"run_id": "proto_1"})
                if st.get("phase") in ("done", "aborted"):
                    break
                await asyncio.sleep(0.05)
            assert st["phase"] == "done", st
            pk = await _call_text(session, "peek", {
                "run_id": "proto_1", "path": "outputs.B.summary",
            })
            assert pk["value"] == "mock"
            rv = await _call_text(session, "review", {"run_id": "proto_1"})
            assert {e["node"] for e in rv["entries"]} == {"A", "B"}
```

注意：`_call_text` 必须为 `async def`（上面已写对）。

## Step 2: 运行测试确认失败

Run（本仓库根）：`python -m pytest tests/test_server.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'specmodule_mcp.server'`。

## Step 3: 实现 server.py

创建 `specmodule_mcp/server.py`：

```python
"""MCP 服务器入口：FastMCP 工具注册（stdio；HTTP 传输预留）。"""

from __future__ import annotations

import sys
from typing import Any

from mcp.server.fastmcp import FastMCP

from . import tools
from .config import ServerConfig
from .runner import RunManager


def build_server(cfg: ServerConfig) -> FastMCP:
    """构造 FastMCP 实例并注册四个工具（处理器与传输解耦）。"""
    manager = RunManager()
    mcp = FastMCP("specmodule")

    @mcp.tool()
    def run(
        module: str,
        spec: str | None = None,
        template: str | None = None,
        tasklist: str | None = None,
        max_ticks: int = 100,
        run_id: str | None = None,
        mock: bool = False,
    ) -> dict[str, Any]:
        """按 module + spec 发起运行（异步：立刻返回 run_id，后台执行）。"""
        return tools.run_tool(manager, cfg, module, spec, template, tasklist,
                              max_ticks, run_id, mock)

    @mcp.tool()
    def status(run_id: str) -> dict[str, Any]:
        """查询运行状态（phase/tick/outputs/stale）。"""
        return tools.status_tool(manager, cfg, run_id)

    @mcp.tool()
    def peek(run_id: str, path: str, max_chars: int = 20000) -> dict[str, Any]:
        """查询运行中 dict 特定键的当前值（dot-path：outputs.<node>.<key> 等）。"""
        return tools.peek_tool(cfg, run_id, path, max_chars)

    @mcp.tool()
    def review(
        run_id: str,
        tick: int | None = None,
        node: str | None = None,
        failed_only: bool = False,
    ) -> dict[str, Any]:
        """历史时间线（可选 tick/node/failed_only 过滤）。"""
        return tools.review_tool(cfg, run_id, tick, node, failed_only)

    return mcp


def main(argv: list[str] | None = None) -> int:
    cfg = ServerConfig.from_args(argv)
    mcp = build_server(cfg)
    mcp.run(transport="stdio")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

## Step 4: 运行测试确认通过

Run：`python -m pytest tests/test_server.py -q`
Expected: PASS（1 passed，含完整协议 roundtrip：子进程启动 → initialize → 4 工具 → run → status 轮询 → peek → review）。

## Step 5: 全量回归 + 提交

Run：`python -m pytest tests/ -q`
Expected: PASS（29 passed）。

```bash
git add specmodule_mcp/server.py tests/test_server.py
git commit -m "feat: FastMCP stdio 入口 + 协议层冒烟（4 工具注册）"
```
