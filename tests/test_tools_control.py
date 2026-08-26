"""控制面工具：checkpoints / checkpoint / resume / snapshot / cancel。"""

import asyncio
import sqlite3

import pytest
from tickflow.persistence import SqliteBackend

from specmodule_mcp import tools
from specmodule_mcp.runner import RunManager

# B 引用不存在节点 GHOST——触发 resume 兼容性硬错误 1（详见
# module_harness/checkpoint.py check_resume_compat docstring）
GHOST_TASKLIST = {
    "Tasks": {
        "A": {
            "type": "harness",
            "harness": "summarize",
            "inputs": {"text": "{spec.text}", "max_words": "{spec.max_words}"},
            "outputformat": {"type": "json_object"},
        },
        "B": {"type": "script", "script": "format_summary",
              "inputs": {"data": "GHOST"}},
    },
    "Flow": "[A] --> B",
}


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


async def _wait_thread_done(m, run_id):
    """等工作线程收尾（m._states 离开 running）——线程退出即 status 定格。"""
    for _ in range(200):
        if m._states.get(run_id) != "running":
            return
        await asyncio.sleep(0.05)
    raise AssertionError(f"工作线程未收尾: {run_id}")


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
            "error": "no checkpoints: mod_nope（运行未落盘或 DB 不可读——先 run）"}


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
        await _wait_thread_done(m, "ctl_r2")   # 线程收尾后再读终态（免陈旧读）
        st = tools.status_tool(m, cfg, "ctl_r2")
        assert st["phase"] == "done", st        # 先跑完（A@0, B@1）
        tools.checkpoint_tool(cfg, "ctl_r2", "back1", tick=1)
        res = tools.resume_tool(m, cfg, run_id="ctl_r2", module="summarizer",
                                target="manual:back1", mock=True)
        assert res["accepted"] is True
        await _wait_thread_done(m, "ctl_r2")
        st = tools.status_tool(m, cfg, "ctl_r2")
        assert st["phase"] == "done", st
        # 原始 firings 硬断言回退语义：B 回退前 1 次 + 重跑 1 次。timeline
        # 按 (tick,node) 去重，B 的重跑在 review_tool 里不可见——必须开库数行
        backend = SqliteBackend(
            cfg.base_dir / ".specmodule" / "runs" / "ctl_r2" / "run.sqlite")
        try:
            firings = backend.list_firings("ctl_r2")
        finally:
            backend.close()
        assert len([f for f in firings if f.get("node") == "B"]) == 2, firings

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
        run_dir = cfg.base_dir / ".specmodule" / "runs" / "empty_run"
        run_dir.mkdir(parents=True)
        SqliteBackend(run_dir / "run.sqlite").close()
        m = RunManager()
        res = tools.resume_tool(m, cfg, run_id="empty_run",
                                module="summarizer", mock=True)
        assert res["error"].startswith("无可恢复快照")

    @pytest.mark.asyncio
    async def test_resume_compat_error_detail(self, cfg, modules_path):
        """ResumeError 细节经 error_detail 到达 agent（status.json 只存简略版）。"""
        m = RunManager()
        await _run_truncated(m, cfg, "ctl_e1")
        res = tools.resume_tool(m, cfg, run_id="ctl_e1", module="summarizer",
                                tasklist=GHOST_TASKLIST, mock=True)
        assert res["accepted"] is True
        await _wait_thread_done(m, "ctl_e1")
        st = tools.status_tool(m, cfg, "ctl_e1")
        assert st["phase"] == "aborted", st
        assert st["error"] == "resume 兼容性校验失败"
        assert "ResumeError" in st["error_detail"], st
        assert "GHOST" in st["error_detail"], st

    @pytest.mark.asyncio
    async def test_no_inputs_archive_sync_error(self, cfg, modules_path):
        """存档被清且未显式传参 → 同步报错要求显式 spec。"""
        m = RunManager()
        await _run_truncated(m, cfg, "ctl_r5")
        db = cfg.base_dir / ".specmodule" / "runs" / "ctl_r5" / "run.sqlite"
        conn = sqlite3.connect(db)
        try:
            conn.execute("DELETE FROM module_inputs")
            conn.commit()
        finally:
            conn.close()
        assert tools.resume_tool(m, cfg, run_id="ctl_r5", module="summarizer",
                                 mock=True) == {
            "error": "无输入存档——请显式传 spec（可选 template/tasklist）"}


class TestSnapshot:
    @pytest.mark.asyncio
    async def test_summary_latest(self, cfg, modules_path):
        m = RunManager()
        await _run_truncated(m, cfg, "ctl_s1")
        res = tools.snapshot_tool(cfg, "ctl_s1")
        assert res["run_id"] == "ctl_s1"
        assert res["tick"] == 1
        assert "A" in res["fired"]
        assert res["outputs"]["A"]["summary"] == "mock"

    @pytest.mark.asyncio
    async def test_truncation_marks_outputs(self, cfg, modules_path):
        m = RunManager()
        await _run_truncated(m, cfg, "ctl_s2")
        res = tools.snapshot_tool(cfg, "ctl_s2", max_chars=5)
        assert res["truncated"] is True
        # 截断语义锁定：超限值替换为截断 JSON 文本（字符串），非 dict
        assert isinstance(res["outputs"]["A"], str)
        assert len(res["outputs"]["A"]) <= 5

    @pytest.mark.asyncio
    async def test_missing_tick_error(self, cfg, modules_path):
        m = RunManager()
        await _run_truncated(m, cfg, "ctl_s3")
        assert tools.snapshot_tool(cfg, "ctl_s3", tick=9)["error"].startswith(
            "KeyError: 快照 tick 9 不存在")

    def test_run_not_found(self, cfg, modules_path):
        assert tools.snapshot_tool(cfg, "nope") == {
            "error": "run not found: nope"}


class TestCancel:
    @pytest.mark.asyncio
    async def test_cancel_running_phase_cancelled(self, cfg, modules_path,
                                                  monkeypatch):
        class SlowClient:
            async def complete(self, **kw):
                await asyncio.sleep(30)
                raise RuntimeError("unreachable")

        monkeypatch.setattr(tools, "_build_llm_client", lambda mock: SlowClient())
        m = RunManager()
        assert tools.run_tool(m, cfg, module="summarizer", mock=True,
                              run_id="ctl_c1")["accepted"] is True
        for _ in range(200):
            if tools.status_tool(m, cfg, "ctl_c1").get("phase") == "running":
                break
            await asyncio.sleep(0.05)
        else:
            raise AssertionError(
                f"phase 未达 running: {tools.status_tool(m, cfg, 'ctl_c1')}")
        res = tools.cancel_tool(m, "ctl_c1")
        assert res["cancelling"] is True
        st = await _wait_phase(m, cfg, "ctl_c1",
                               ("cancelled", "done", "aborted"))
        assert st["phase"] == "cancelled", st
        m._threads["ctl_c1"].join(timeout=10)

    def test_unknown_run(self, cfg, modules_path):
        assert "仅支持本服务器" in tools.cancel_tool(RunManager(), "nope")["error"]
