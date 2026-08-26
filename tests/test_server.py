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
        command=sys.executable,
        args=["-m", "specmodule_mcp.server",
              "--base-dir", str(tmp_path / "runs"),
              "--modules-dir", str(LIB_MODULES)],
        env=env,
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            listed = await session.list_tools()
            names = {t.name for t in listed.tools}
            assert {"run", "status", "peek", "review", "list_modules"} <= names

            # 模块列表：查询展示（搜索链含 --modules-dir，与 run 解析一致）
            lm = await _call_text(session, "list_modules", {})
            assert any(m["name"] == "summarizer" and m["kind"] == "entry"
                       for m in lm["modules"])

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


@pytest.mark.asyncio
async def test_protocol_control_chain(tmp_path):
    """控制链协议冒烟：截断 run → checkpoints → checkpoint → snapshot → resume。"""
    env = dict(os.environ)
    env["SPECMODULE_PATH"] = str(LIB_MODULES)
    env["SPECMODULE_HOME"] = str(tmp_path / "home")
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "specmodule_mcp.server",
              "--base-dir", str(tmp_path / "runs"),
              "--modules-dir", str(LIB_MODULES)],
        env=env,
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            listed = await session.list_tools()
            names = {t.name for t in listed.tools}
            assert {"run", "status", "peek", "review", "list_modules",
                    "checkpoints", "checkpoint", "resume", "snapshot",
                    "cancel"} <= names

            # 截断运行（max_ticks=1）→ tick 1 快照落盘
            res = await _call_text(session, "run", {
                "module": "summarizer", "mock": True,
                "run_id": "ctl_proto", "max_ticks": 1,
            })
            assert res["accepted"] is True
            cps = {}
            for _ in range(100):
                cps = await _call_text(session, "checkpoints",
                                       {"run_id": "ctl_proto"})
                if cps.get("checkpoints"):
                    break
                await asyncio.sleep(0.05)
            else:
                raise AssertionError(f"tick 快照未落盘: {cps}")
            assert any(c["target"] == "1" for c in cps["checkpoints"])

            ck = await _call_text(session, "checkpoint", {
                "run_id": "ctl_proto", "label": "good",
            })
            assert ck["label"] == "manual:good"

            snap = await _call_text(session, "snapshot",
                                    {"run_id": "ctl_proto"})
            assert snap["tick"] == 1
            assert "A" in snap["fired"]

            # resume 小重试（最多 3 次，间隔 0.2s）：run 线程收尾竞态窗口
            # （phase 已 done 但线程未注销）下 submit_continue 视角仍
            # RUNNING → "already running"——真实 agent 契约允许的瞬态
            for _ in range(3):
                res = await _call_text(session, "resume", {
                    "run_id": "ctl_proto", "module": "summarizer", "mock": True,
                })
                if res.get("error") != "already running: ctl_proto":
                    break
                await asyncio.sleep(0.2)
            assert res.get("accepted") is True, res
            st = {}
            for _ in range(100):
                st = await _call_text(session, "status",
                                      {"run_id": "ctl_proto"})
                if st.get("phase") in ("done", "aborted"):
                    break
                await asyncio.sleep(0.05)
            assert st["phase"] == "done", st

            res = await _call_text(session, "cancel", {"run_id": "mod_nope"})
            assert "仅支持本服务器" in res["error"]


@pytest.mark.asyncio
async def test_entry_project_import(tmp_path):
    """entry 模块可 import 同项目包（服务器 cwd 在 sys.path 上）。

    回归：console script 的 sys.path 不含 cwd，缺失时 discover_modules
    加载入口文件会 ModuleNotFoundError 并跳过（表现为"入口解析失败"）。
    """
    proj = tmp_path / "proj"
    mods = proj / "mods"
    pkg = proj / "pkg"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "defs.py").write_text("VALUE = 42\n", encoding="utf-8")
    mods.mkdir()
    (mods / "pkgmod.py").write_text(
        "from pkg.defs import VALUE\n"
        "from module_harness import ModuleEntry\n"
        "entry = ModuleEntry(name='pkgmod', description='pkg import test',"
        " templates={})\n",
        encoding="utf-8",
    )
    env = dict(os.environ)
    env["SPECMODULE_PATH"] = str(mods)
    env["SPECMODULE_HOME"] = str(tmp_path / "home")
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "specmodule_mcp.server",
              "--base-dir", str(tmp_path / "runs"),
              "--modules-dir", str(mods)],
        env=env,
        cwd=str(proj),   # 项目根：pkg 包所在（模拟从项目根启动服务器）
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            # entry 成功加载（templates 为空 + 有 spec → 走到"缺少 template"
            # 校验）；spec 传原生 dict（FastMCP pre_parse_json 兼容路径）；
            # 若 cwd 未入 sys.path 则报"入口解析失败"
            res = await _call_text(session, "run", {
                "module": "pkgmod", "spec": {"x": 1}, "mock": True,
            })
            assert res["error"] == (
                "ValueError: 缺少 template 或 tasklist——请至少传一个"
            )
