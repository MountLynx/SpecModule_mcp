"""run_tool / status_tool：提交、校验、状态查询、stale。"""

import asyncio
import json
import time

import pytest

from specmodule_mcp import tools
from specmodule_mcp.runner import RunManager


@pytest.mark.asyncio
async def test_run_accepts_then_status_done(cfg, modules_path):
    m = RunManager()
    res = tools.run_tool(m, cfg, module="summarizer", mock=True,
                         run_id="smoke_1")
    assert res == {"run_id": "smoke_1", "accepted": True}
    st = {}
    for _ in range(100):
        st = tools.status_tool(m, cfg, "smoke_1")
        if st.get("phase") in ("done", "aborted"):
            break
        await asyncio.sleep(0.05)
    assert st["phase"] == "done", st
    assert st["outputs"]["B"]["summary"] == "mock"


@pytest.mark.asyncio
async def test_run_custom_spec_and_template(cfg, modules_path):
    m = RunManager()
    res = tools.run_tool(m, cfg, module="summarizer", spec='{"text": "x", "max_words": 5}',
                         template="summarize", mock=True, run_id="smoke_2")
    assert res["accepted"] is True
    for _ in range(100):
        st = tools.status_tool(m, cfg, "smoke_2")
        if st.get("phase") in ("done", "aborted"):
            break
        await asyncio.sleep(0.05)
    assert st["phase"] == "done", st


def test_run_unknown_module_sync_error(cfg, modules_path):
    m = RunManager()
    res = tools.run_tool(m, cfg, module="nope", mock=True)
    assert res["error"].startswith("ValueError: 模块 'nope' 未找到")


def test_run_bad_spec_json_sync_error(cfg, modules_path):
    m = RunManager()
    res = tools.run_tool(m, cfg, module="summarizer", spec="{not json", mock=True)
    assert "不是合法 JSON" in res["error"]


def test_run_template_tasklist_mutex_sync_error(cfg, modules_path):
    m = RunManager()
    res = tools.run_tool(m, cfg, module="summarizer", template="summarize",
                         tasklist='{"Tasks": {}, "Flow": ""}', mock=True)
    assert "互斥" in res["error"]


def test_run_unknown_template_sync_error(cfg, modules_path):
    m = RunManager()
    res = tools.run_tool(m, cfg, module="summarizer", template="nope", mock=True)
    assert "未注册" in res["error"]


def test_run_bad_tasklist_json_sync_error(cfg, modules_path):
    m = RunManager()
    res = tools.run_tool(m, cfg, module="summarizer",
                         tasklist="{bad", mock=True)
    assert "不是合法 JSON" in res["error"]


@pytest.mark.asyncio
async def test_duplicate_submit_rejected(cfg, modules_path):
    m = RunManager()
    assert tools.run_tool(m, cfg, module="summarizer", mock=True,
                          run_id="dup_1")["accepted"] is True
    # 等首次运行完成后二次提交被拒（run_id 一次性语义，端到端）。
    # 运行中的拒绝由 test_runner 的 5s 工厂确定性覆盖（快跑会先完成）。
    for _ in range(100):
        st = tools.status_tool(m, cfg, "dup_1")
        if st.get("phase") in ("done", "aborted"):
            break
        await asyncio.sleep(0.05)
    res = tools.run_tool(m, cfg, module="summarizer", mock=True, run_id="dup_1")
    assert res == {"error": "already completed: dup_1"}


def test_status_not_found(cfg, modules_path):
    m = RunManager()
    assert tools.status_tool(m, cfg, "mod_nope") == {
        "error": "run not found: mod_nope"
    }


def test_status_stale_when_old_running(cfg, modules_path, tmp_path):
    m = RunManager()
    run_dir = tmp_path / ".specmodule" / "runs" / "old_run"
    run_dir.mkdir(parents=True)
    (run_dir / "status.json").write_text(json.dumps({
        "module_id": "old_run", "phase": "running", "error": None,
        "updated_at": time.time() - 3600,
    }), encoding="utf-8")
    st = tools.status_tool(m, cfg, "old_run")
    assert st["phase"] == "running"
    assert st["stale"] is True


def test_status_not_stale_when_fresh(cfg, modules_path, tmp_path):
    m = RunManager()
    run_dir = tmp_path / ".specmodule" / "runs" / "fresh_run"
    run_dir.mkdir(parents=True)
    (run_dir / "status.json").write_text(json.dumps({
        "module_id": "fresh_run", "phase": "running", "error": None,
        "updated_at": time.time(),
    }), encoding="utf-8")
    st = tools.status_tool(m, cfg, "fresh_run")
    assert st["stale"] is False
