"""控制面工具：checkpoints / checkpoint / resume / snapshot / cancel。"""

import asyncio

import pytest

from specmodule_mcp import tools
from specmodule_mcp.runner import RunManager


async def _run_truncated(m, cfg, run_id):
    """max_ticks=1 截断运行：A 已跑（tick 1 快照落盘），B 未跑。

    快照可见后还需等工作线程收尾——submit_continue 对 RUNNING 拒绝，
    不等会有续跑提交竞态。
    """
    res = tools.run_tool(m, cfg, module="summarizer", mock=True, run_id=run_id,
                         max_ticks=1)
    assert res.get("accepted") is True, res
    for _ in range(200):
        if (tools.checkpoints_tool(cfg, run_id).get("checkpoints")
                and m._states.get(run_id) != "running"):
            return
        await asyncio.sleep(0.05)
    raise AssertionError(f"tick 1 快照未落盘: {tools.status_tool(m, cfg, run_id)}")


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


class TestResume:
    @pytest.mark.asyncio
    async def test_archived_default_continues(self, cfg, modules_path):
        """存档缺省续跑：不传 spec，用 module_inputs 存档，B 在续跑中 fired。"""
        m = RunManager()
        await _run_truncated(m, cfg, "ctl_r1")
        res = tools.resume_tool(m, cfg, run_id="ctl_r1", module="summarizer",
                                mock=True)
        assert res == {"run_id": "ctl_r1", "accepted": True}
        st = await _wait_phase(m, cfg, "ctl_r1", ("done", "aborted"))
        assert st["phase"] == "done", st
        rv = tools.review_tool(cfg, "ctl_r1")
        assert "B" in {e["node"] for e in rv["entries"]}

    @pytest.mark.asyncio
    async def test_manual_target_rolls_back_and_reruns(self, cfg, modules_path):
        m = RunManager()
        await _run_truncated(m, cfg, "ctl_r2")
        # 截断后 phase 停在 running——先存档续跑跑完，才有 done 基线可回退
        first = tools.resume_tool(m, cfg, run_id="ctl_r2", module="summarizer",
                                  mock=True)
        assert first["accepted"] is True
        st = await _wait_phase(m, cfg, "ctl_r2", ("done", "aborted"))
        assert st["phase"] == "done", st        # 先跑完（A@1, B@2）
        tools.checkpoint_tool(cfg, "ctl_r2", "back1", tick=1)
        res = tools.resume_tool(m, cfg, run_id="ctl_r2", module="summarizer",
                                target="manual:back1", mock=True)
        assert res["accepted"] is True
        # 短歇避开前次 done 的陈旧读——resume 线程先写 idle 再走后续 phase
        await asyncio.sleep(0.1)
        st = await _wait_phase(m, cfg, "ctl_r2", ("done", "aborted"))
        assert st["phase"] == "done", st

    @pytest.mark.asyncio
    async def test_explicit_spec_template_override(self, cfg, modules_path):
        m = RunManager()
        await _run_truncated(m, cfg, "ctl_r3")
        res = tools.resume_tool(m, cfg, run_id="ctl_r3", module="summarizer",
                                spec='{"text": "xy", "max_words": 5}',
                                template="summarize", mock=True)
        assert res["accepted"] is True
        st = await _wait_phase(m, cfg, "ctl_r3", ("done", "aborted"))
        assert st["phase"] == "done", st

    @pytest.mark.asyncio
    async def test_unknown_target_sync_error(self, cfg, modules_path):
        m = RunManager()
        await _run_truncated(m, cfg, "ctl_r4")
        res = tools.resume_tool(m, cfg, run_id="ctl_r4", module="summarizer",
                                target="99", mock=True)
        assert res["error"].startswith("KeyError: 回退目标 '99' 不存在")
        assert "1" in res["available"]

    def test_run_not_found(self, cfg, modules_path):
        m = RunManager()
        assert tools.resume_tool(m, cfg, run_id="nope", module="summarizer",
                                 mock=True) == {
            "error": "run not found: nope（先 run）"}

    def test_no_snapshots_sync_error(self, cfg, modules_path):
        from tickflow.persistence import SqliteBackend
        run_dir = cfg.base_dir / ".specmodule" / "runs" / "empty_run"
        run_dir.mkdir(parents=True)
        SqliteBackend(run_dir / "run.sqlite").close()
        m = RunManager()
        res = tools.resume_tool(m, cfg, run_id="empty_run",
                                module="summarizer", mock=True)
        assert res["error"].startswith("无可恢复快照")
