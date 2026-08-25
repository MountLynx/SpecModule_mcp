# Task 7: 本仓库 — `tools.py`：peek + review

> 来源：docs/superpowers/plans/2026-08-26-specmodule-mcp-mvp.md（Task 7）。
> 这是你的需求单——所有精确值（签名、测试用例、代码）以此为准，逐字使用。
> 注：Step 5 全量回归预期为 **18 passed**（Task 6 的 11 + 本任务 7），计划文档写的 17 是计数笔误。

**Files:**
- Modify: `specmodule_mcp/tools.py`（追加两个函数 + import）
- Create: `tests/test_tools_peek_review.py`

**Interfaces:**
- Consumes: 库 `query_value` / `QueryValueResult`（Task 1，已实现）、`build_timeline` / `filter_tick` / `filter_node` / `filter_failed` / `timeline_to_dict`（query.py，已有）、Task 6 的 `tools.run_tool`/`status_tool`、conftest 的 `cfg`/`modules_path` fixtures
- Produces: `peek_tool(cfg, run_id, path, max_chars=20000) -> dict`（`{run_id, tick, path, value[, truncated]}`；未命中 → `{"error", "available"}`）；`review_tool(cfg, run_id, tick=None, node=None, failed_only=False) -> dict`（`timeline_to_dict` 形状 + 过滤）

## Step 1: 写失败测试

创建 `tests/test_tools_peek_review.py`：

```python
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


@pytest.mark.asyncio
async def test_review_unknown_run(cfg, modules_path):
    res = tools.review_tool(cfg, "mod_nope")
    assert res == {"error": "no timeline: mod_nope"}
```

## Step 2: 运行测试确认失败

Run（本仓库根）：`python -m pytest tests/test_tools_peek_review.py -q`
Expected: FAIL — `AttributeError: module 'specmodule_mcp.tools' has no attribute 'peek_tool'`。

## Step 3: 实现 peek_tool / review_tool

`specmodule_mcp/tools.py` import 区追加：

```python
from module_harness.query import (
    build_timeline,
    filter_failed,
    filter_node,
    filter_tick,
    query_value,
    timeline_to_dict,
)
```

文件末尾追加：

```python
def peek_tool(
    cfg: ServerConfig,
    run_id: str,
    path: str,
    max_chars: int = 20000,
) -> dict[str, Any]:
    """细粒度查询：运行中 dict 特定键的当前值（dot-path 寻址）。"""
    res = query_value(run_id, path, base_dir=cfg.base_dir)
    if res is None:
        return {"error": f"run not found: {run_id}"}
    if not res.found:
        return {"error": f"path not found: {path}", "available": res.available}
    value = res.value
    truncated = False
    if max_chars is not None and value is not None:
        text = json.dumps(value, ensure_ascii=False, default=str)
        if len(text) > max_chars:
            value = text[:max_chars]
            truncated = True
    out: dict[str, Any] = {
        "run_id": run_id, "tick": res.tick, "path": path, "value": value,
    }
    if truncated:
        out["truncated"] = True
    return out


def review_tool(
    cfg: ServerConfig,
    run_id: str,
    tick: int | None = None,
    node: str | None = None,
    failed_only: bool = False,
) -> dict[str, Any]:
    """历史时间线（可选 tick/node/failed 过滤）。"""
    tl = build_timeline(run_id, base_dir=cfg.base_dir)
    if tl is None:
        return {"error": f"no timeline: {run_id}"}
    if tick is not None:
        tl = filter_tick(tl, tick)
    if node is not None:
        tl = filter_node(tl, node)
    if failed_only:
        tl = filter_failed(tl)
    return timeline_to_dict(tl)
```

## Step 4: 运行测试确认通过

Run：`python -m pytest tests/test_tools_peek_review.py -q`
Expected: PASS（7 passed）。

## Step 5: 全量回归 + 提交

Run：`python -m pytest tests/ -q`
Expected: PASS（18 passed）。

```bash
git add specmodule_mcp/tools.py tests/test_tools_peek_review.py
git commit -m "feat: peek/review 工具处理器（细粒度查询 + 时间线审阅）"
```
