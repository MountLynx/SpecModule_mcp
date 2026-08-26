"""控制面工具：checkpoints / checkpoint / resume / snapshot / cancel。"""

import asyncio

import pytest

from specmodule_mcp import tools
from specmodule_mcp.runner import RunManager


async def _run_truncated(m, cfg, run_id):
    """max_ticks=1 截断运行：A 已跑（tick 1 快照落盘），B 未跑。"""
    res = tools.run_tool(m, cfg, module="summarizer", mock=True, run_id=run_id,
                         max_ticks=1)
    assert res.get("accepted") is True, res
    for _ in range(200):
        if tools.checkpoints_tool(cfg, run_id).get("checkpoints"):
            return
        await asyncio.sleep(0.05)
    raise AssertionError("tick 1 快照未落盘")


async def _wait_phase(m, cfg, run_id, phases):
    st = {}
    for _ in range(200):
        st = tools.status_tool(m, cfg, run_id)
        if st.get("phase") in phases:
            return st
        await asyncio.sleep(0.05)
    return st


class TestCheckpoints:
    @pytest.mark.asyncio
    async def test_lists_targets(self, cfg, modules_path):
        m = RunManager()
        await _run_truncated(m, cfg, "ctl_1")
        res = tools.checkpoints_tool(cfg, "ctl_1")
        assert res["module_id"] == "ctl_1"
        assert [c["target"] for c in res["checkpoints"]] == ["1"]
        assert res["checkpoints"][0]["kind"] == "tick"

    def test_run_not_found(self, cfg, modules_path):
        assert tools.checkpoints_tool(cfg, "mod_nope") == {
            "error": "no checkpoints: mod_nope（运行未落盘——先 run）"}


class TestCheckpoint:
    @pytest.mark.asyncio
    async def test_names_and_overwrites(self, cfg, modules_path):
        m = RunManager()
        await _run_truncated(m, cfg, "ctl_2")
        res = tools.checkpoint_tool(cfg, "ctl_2", "good", tick=1)
        assert res["run_id"] == "ctl_2"
        assert res["label"] == "manual:good"
        assert res["tick"] == 1
        assert res["overwritten"] is False
        assert "resume" in res["hint"]
        res2 = tools.checkpoint_tool(cfg, "ctl_2", "manual:good", tick=1)
        assert res2["overwritten"] is True

    @pytest.mark.asyncio
    async def test_missing_tick_error(self, cfg, modules_path):
        m = RunManager()
        await _run_truncated(m, cfg, "ctl_3")
        res = tools.checkpoint_tool(cfg, "ctl_3", "x", tick=9)
        assert res["error"].startswith("KeyError: 快照 tick 9 不存在")

    def test_missing_run_error(self, cfg, modules_path):
        assert tools.checkpoint_tool(cfg, "nope", "x")["error"].startswith(
            "KeyError: 无运行记录")
