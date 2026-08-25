# Task 1: 库 — `query_value` 细粒度查询（query.py + 导出）

> 来源：docs/superpowers/plans/2026-08-26-specmodule-mcp-mvp.md（Task 1，第 22-211 行）。
> 这是你的需求单——所有精确值（签名、测试用例、代码）以此为准，逐字使用。

**Files:**
- Create: `../SpecModule/module_harness/tests/test_query_value.py`
- Modify: `../SpecModule/module_harness/query.py`（文件末尾追加）
- Modify: `../SpecModule/module_harness/__init__.py`（`from .query import (...)` 与 `__all__` 追加 `QueryValueResult, query_value`）

**Interfaces:**
- Consumes: `query_run_status`（status.py，已有）、`tickflow.persistence.SqliteBackend`、`tickflow.state.NodeState`（测试用）
- Produces: `QueryValueResult(tick, value, found=True, available=None)` 数据类；`query_value(module_id: str, path: str, *, base_dir: Path | None = None) -> QueryValueResult | None`。寻址：顶层标量 `phase/status/tick/fireable/fired/error/updated_at`、`outputs.<node>.<key...>`、`state.<node>.<key...>`；整数段 = list 下标；未命中 → `found=False` + `available`（失败前缀的键/下标列表）；run 不存在 → None；空 path → `ValueError`。

## Step 1: 写失败测试

创建 `../SpecModule/module_harness/tests/test_query_value.py`：

```python
"""query_value：运行中 dict 细粒度查询（MCP peek 工具库侧实现）。"""

import json

import pytest

from module_harness.query import QueryValueResult, query_value
from tickflow.persistence import SqliteBackend
from tickflow.state import NodeState


def _seed_run(tmp_path, module_id="mod_x"):
    """构造真实可查的运行库：status.json + 快照 + firings（同 test_run_status 模式）。"""
    run_dir = tmp_path / ".specmodule" / "runs" / module_id
    run_dir.mkdir(parents=True, exist_ok=True)
    (run_dir / "status.json").write_text(json.dumps({
        "module_id": module_id, "phase": "running", "error": None,
        "updated_at": 100.0,
    }, ensure_ascii=False), encoding="utf-8")
    backend = SqliteBackend(run_dir / "run.sqlite")
    backend.save_snapshot(module_id, 3, {
        "tick": 3, "marking": {}, "run_state": {},
        "status": "running", "fireable": [], "fired": ["A"],
    })
    backend.save_firing(module_id, NodeState(
        tick=3, node="A",
        output={"summary": "hello", "sections": [{"t": 1}, {"t": 2}]},
        mutable_state={"_llm_raw": '{"summary": "hello"}'},
    ))
    backend.close()
    return run_dir


class TestQueryValue:
    def test_missing_run_returns_none(self, tmp_path):
        assert query_value("mod_nope", "phase", base_dir=tmp_path) is None

    def test_top_level_fields(self, tmp_path):
        _seed_run(tmp_path)
        res = query_value("mod_x", "phase", base_dir=tmp_path)
        assert res == QueryValueResult(tick=3, value="running")
        assert query_value("mod_x", "tick", base_dir=tmp_path).value == 3
        assert query_value("mod_x", "fireable", base_dir=tmp_path).value == []

    def test_outputs_nested_and_list_index(self, tmp_path):
        _seed_run(tmp_path)
        res = query_value("mod_x", "outputs.A.summary", base_dir=tmp_path)
        assert res.found and res.value == "hello"
        res = query_value("mod_x", "outputs.A.sections.1.t", base_dir=tmp_path)
        assert res.found and res.value == 2

    def test_state_path_includes_llm_raw(self, tmp_path):
        _seed_run(tmp_path)
        res = query_value("mod_x", "state.A._llm_raw", base_dir=tmp_path)
        assert res.found and res.value == '{"summary": "hello"}'

    def test_missing_path_reports_available(self, tmp_path):
        _seed_run(tmp_path)
        res = query_value("mod_x", "outputs.A.nope", base_dir=tmp_path)
        assert not res.found and res.available == ["sections", "summary"]
        res = query_value("mod_x", "bogus.x", base_dir=tmp_path)
        assert not res.found
        assert sorted(res.available) == [
            "error", "fired", "fireable", "outputs", "phase",
            "state", "status", "tick", "updated_at",
        ]

    def test_list_index_out_of_range(self, tmp_path):
        _seed_run(tmp_path)
        res = query_value("mod_x", "outputs.A.sections.9", base_dir=tmp_path)
        assert not res.found and res.available == ["0", "1"]

    def test_empty_path_raises_value_error(self, tmp_path):
        _seed_run(tmp_path)
        with pytest.raises(ValueError):
            query_value("mod_x", "", base_dir=tmp_path)
```

## Step 2: 运行测试确认失败

Run（从 `../SpecModule` 根，即 `C:/Users/xingy/Desktop/开发/SpecModule`）：`python -m pytest module_harness/tests/test_query_value.py -q`
Expected: FAIL — `ImportError: cannot import name 'query_value' from 'module_harness.query'`。

## Step 3: 实现 query_value

在 `../SpecModule/module_harness/query.py` 末尾（`timeline_to_dict` 之后）追加：

```python
@dataclass
class QueryValueResult:
    """细粒度查询结果：tick + 命中值 / 未命中时的可用键（MCP peek 用）。"""

    tick: int | None
    value: Any = None
    found: bool = True
    available: list[str] | None = None


_ROOT_FIELDS = ("phase", "status", "tick", "fireable", "fired", "error", "updated_at")


def _resolve_path(root: Any, segments: list[str]) -> tuple[bool, Any, list[str] | None]:
    """按段导航 dict/list；未命中返回 (False, None, 失败处可用键/下标)。"""
    cur = root
    for seg in segments:
        if isinstance(cur, dict):
            if seg in cur:
                cur = cur[seg]
                continue
            return False, None, sorted(str(k) for k in cur)
        if isinstance(cur, list):
            if seg.isdigit() and int(seg) < len(cur):
                cur = cur[int(seg)]
                continue
            return False, None, [str(i) for i in range(len(cur))]
        return False, None, []
    return True, cur, None


def query_value(
    module_id: str, path: str, *, base_dir: Path | None = None
) -> QueryValueResult | None:
    """查询运行中 dict 的特定键当前值（MCP peek 工具库侧实现）。

    寻址语法：dot-path，整数段 = list 下标。
    - 顶层标量：phase / status / tick / fireable / fired / error / updated_at
    - 输出：``outputs.<node>.<key...>``（节点最新输出内部键）
    - 可变状态：``state.<node>.<key...>``（含 _llm_raw 等调试字段）
    未开始/无数据 → None（容错哲学同 query_run_status）；空 path → ValueError。
    """
    if not path:
        raise ValueError("path 不能为空")
    from .status import query_run_status

    st = query_run_status(module_id, base_dir)
    if st is None:
        return None
    segments = path.split(".")
    root = segments[0]
    if root in ("outputs", "state"):
        base = st.outputs if root == "outputs" else st.node_states
        found, value, available = _resolve_path(base, segments[1:])
        return QueryValueResult(
            tick=st.tick, value=value, found=found, available=available
        )
    if root in _ROOT_FIELDS:
        if len(segments) > 1:
            return QueryValueResult(tick=st.tick, found=False, available=[])
        return QueryValueResult(tick=st.tick, value=getattr(st, root))
    return QueryValueResult(
        tick=st.tick, found=False,
        available=["outputs", "state", *_ROOT_FIELDS],
    )
```

在 `../SpecModule/module_harness/__init__.py`：`from .query import (...)` 括号内追加 `QueryValueResult, query_value`，`__all__` 同步追加（保持两个列表一致）。

## Step 4: 运行测试确认通过

Run：`python -m pytest module_harness/tests/test_query_value.py -q`
Expected: PASS（7 passed）。

## Step 5: 跑库 baseline + 提交

Run（库根）：`python -m pytest module_harness/tests/ llm/tests/ -q -m "not smoke"`
Expected: 全绿（既有用例 + 新增 7 个，无失败）。

```bash
cd ../SpecModule
git add module_harness/tests/test_query_value.py module_harness/query.py module_harness/__init__.py
git commit -m "feat: query_value 细粒度查询（MCP peek 库侧实现）"
```
