"""peek_tool / review_tool：细粒度查询与时间线审阅。"""

import asyncio
import json

import pytest

from specmodule_mcp import tools
from specmodule_mcp.runner import RunManager


async def _completed_run(cfg, run_id="smoke_peek"):
    m = RunManager()
    assert tools.run_tool(m, cfg, module="summarizer", mock=True,
                          run_id=run_id)["accepted"] is True
    for _ in range(100):
        st = tools.status_tool(m, cfg, run_id)
        if st.get("phase") in ("done", "aborted"):
            break
        await asyncio.sleep(0.05)
    assert st["phase"] == "done", st
    return m, run_id


@pytest.mark.asyncio
async def test_peek_output_key(cfg, modules_path):
    _, rid = await _completed_run(cfg)
    res = tools.peek_tool(cfg, rid, "outputs.B.summary")
    assert res["value"] == "mock"
    assert res["tick"] is not None
    assert res["path"] == "outputs.B.summary"


@pytest.mark.asyncio
async def test_peek_state_llm_raw(cfg, modules_path):
    _, rid = await _completed_run(cfg)
    res = tools.peek_tool(cfg, rid, "state.A._llm_raw")
    raw = json.loads(res["value"])
    assert raw["summary"] == "mock"


@pytest.mark.asyncio
async def test_peek_missing_path_available(cfg, modules_path):
    _, rid = await _completed_run(cfg)
    res = tools.peek_tool(cfg, rid, "outputs.B.nope")
    assert res["error"].startswith("path not found")
    assert "summary" in res["available"]


@pytest.mark.asyncio
async def test_peek_unknown_run(cfg, modules_path):
    res = tools.peek_tool(cfg, "mod_nope", "phase")
    assert res == {"error": "run not found: mod_nope"}


@pytest.mark.asyncio
async def test_peek_truncation(cfg, modules_path):
    _, rid = await _completed_run(cfg)
    res = tools.peek_tool(cfg, rid, "outputs.B", max_chars=10)
    assert res["truncated"] is True
    assert len(res["value"]) == 10


@pytest.mark.asyncio
async def test_review_shape_and_filters(cfg, modules_path):
    _, rid = await _completed_run(cfg)
    tl = tools.review_tool(cfg, rid)
    assert set(tl) == {"module_id", "latest_tick", "entries"}
    assert {e["node"] for e in tl["entries"]} == {"A", "B"}
    assert all(e["status"] == "ok" for e in tl["entries"])
    only_b = tools.review_tool(cfg, rid, node="B")
    assert [e["node"] for e in only_b["entries"]] == ["B"]
    failed = tools.review_tool(cfg, rid, failed_only=True)
    assert failed["entries"] == []
    # tick 过滤分支（公开参数）：过滤后全部为该 tick，latest_tick 重算
    ticks = {e["tick"] for e in tl["entries"]}
    one_tick = next(iter(ticks))
    t = tools.review_tool(cfg, rid, tick=one_tick)
    assert t["entries"] and all(e["tick"] == one_tick for e in t["entries"])
    assert t["latest_tick"] == one_tick
    # 组合过滤（tick+node+failed_only）为交集语义：B 恒 ok → 空
    combined = tools.review_tool(cfg, rid, tick=one_tick, node="B", failed_only=True)
    assert combined["entries"] == []


@pytest.mark.asyncio
async def test_review_unknown_run(cfg, modules_path):
    res = tools.review_tool(cfg, "mod_nope")
    assert res == {"error": "no timeline: mod_nope"}
