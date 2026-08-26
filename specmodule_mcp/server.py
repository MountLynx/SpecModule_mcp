"""MCP 服务器入口：FastMCP 工具注册（stdio；HTTP 传输预留）。"""

from __future__ import annotations

import os
import sys
from typing import Any

from mcp.server.fastmcp import FastMCP

from . import tools
from .config import ServerConfig
from .runner import RunManager


def build_server(cfg: ServerConfig) -> FastMCP:
    """构造 FastMCP 实例并注册五个工具（处理器与传输解耦）。"""
    manager = RunManager()
    mcp = FastMCP("specmodule")

    @mcp.tool()
    def run(
        module: str,
        spec: dict[str, Any] | str | None = None,
        template: str | None = None,
        tasklist: dict[str, Any] | str | None = None,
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

    @mcp.tool()
    def list_modules() -> dict[str, Any]:
        """列出全部可用模块（查询展示；kind 标记 entry/packed/pip）。"""
        return tools.list_modules_tool()

    return mcp


def main(argv: list[str] | None = None) -> int:
    # 与库 CLI 开发形态（python -m ...）对齐：cwd 入 sys.path，
    # 使 entry 模块可 import 同项目包（如 example/modules 下的入口）。
    # console script 的 sys.path 不含 cwd，缺失时 entry 加载会 ModuleNotFoundError。
    sys.path.insert(0, os.getcwd())
    cfg = ServerConfig.from_args(argv)
    mcp = build_server(cfg)
    mcp.run(transport="stdio")
    return 0


if __name__ == "__main__":
    sys.exit(main())
