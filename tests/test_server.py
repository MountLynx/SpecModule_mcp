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
