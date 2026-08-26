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
    """构造 FastMCP 实例并注册十个工具（处理器与传输解耦）。"""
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

    @mcp.tool()
    def checkpoints(run_id: str) -> dict[str, Any]:
        """列出可用回退点（tick 快照 + manual 检查点）——resume 目标清单。"""
        return tools.checkpoints_tool(cfg, run_id)

    @mcp.tool()
    def checkpoint(run_id: str, label: str,
                   tick: int | None = None) -> dict[str, Any]:
        """给 tick 快照（缺省最新）起命名检查点（manual 永久保留）。"""
        return tools.checkpoint_tool(cfg, run_id, label, tick)

    @mcp.tool()
    def resume(
        run_id: str,
        module: str,
        target: str | int | None = None,
        max_ticks: int = 100,
        spec: dict[str, Any] | str | None = None,
        template: str | None = None,
        tasklist: dict[str, Any] | str | None = None,
        mock: bool = False,
    ) -> dict[str, Any]:
        """续跑/回退重跑：target 缺省续最新 tick；传 tick 或 manual:<label> 回退。

        spec/tasklist 全缺省时用上次运行存档（不重翻译）；显式传入则覆盖
        （重走翻译+兼容校验）。
        """
        return tools.resume_tool(manager, cfg, run_id, module, target,
                                 max_ticks, spec, template, tasklist, mock)

    @mcp.tool()
    def snapshot(run_id: str, tick: int | None = None,
                 max_chars: int = 20000) -> dict[str, Any]:
        """检视某 tick（缺省最新）的运行时快照摘要（fireable/fired/各节点最新输出）。"""
        return tools.snapshot_tool(cfg, run_id, tick, max_chars)

    @mcp.tool()
    def cancel(run_id: str) -> dict[str, Any]:
        """取消本服务器启动的运行中 run（当前 tick 的 await 点中断）。"""
        return tools.cancel_tool(manager, run_id)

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
