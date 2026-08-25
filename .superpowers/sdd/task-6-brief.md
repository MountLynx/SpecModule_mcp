# Task 6: 本仓库 — `tools.py`：run + status

> 来源：docs/superpowers/plans/2026-08-26-specmodule-mcp-mvp.md（Task 6）。
> 这是你的需求单——所有精确值（签名、测试用例、代码）以此为准，逐字使用。

**Files:**
- Create: `specmodule_mcp/tools.py`
- Create: `tests/conftest.py`（fixtures：cfg + 库路径）
- Create: `tests/test_tools_run_status.py`

**Interfaces:**
- Consumes: `RunManager`（Task 5，`submit(run_id, factory) -> dict` / `error(run_id) -> str | None`）、`ServerConfig`（Task 4，`base_dir`/`modules_dir`/`stale_after_seconds`/`apply_env`）、库 `store.resolve_module` / `discover_modules` / `Module` / `HarnessRegistry` / `TemplateLoader` / `EventBus` / `query_run_status`、`llm.mock.MockLLMClient`（Task 3）、`llm.config.LLMConfig` / `llm.client.create_llm_client`
- Produces:
  - `run_tool(manager, cfg, module, spec=None, template=None, tasklist=None, max_ticks=100, run_id=None, mock=False) -> dict`：同步校验失败 → `{"error": "..."}` 不建 task；成功 → `manager.submit` → `{"run_id", "accepted": True}`。packed 模块 → 明确错误。
  - `status_tool(manager, cfg, run_id) -> dict`：`query_run_status` 全字段 + `stale`；None → manager.error 优先，否则 `{"error": "run not found: <id>"}`；磁盘无 error 但 manager 有后台错误 → error 字段覆盖。

## Step 1: conftest + 写失败测试

创建 `tests/conftest.py`：

```python
"""共享 fixtures：cfg（tmp 运行根 + tutorial modules 搜索路径）。"""

from __future__ import annotations

from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
LIB_MODULES = (
    REPO_ROOT.parent / "SpecModule" / "examples" / "tutorial" / "modules"
)


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    from specmodule_mcp.config import ServerConfig

    monkeypatch.delenv("SPECMODULE_PATH", raising=False)
    monkeypatch.setenv("SPECMODULE_HOME", str(tmp_path / "home"))
    c = ServerConfig(base_dir=tmp_path, modules_dir=LIB_MODULES)
    c.apply_env()
    return c


@pytest.fixture
def modules_path():
    """tutorial summarizer 模块所在目录（真实库 fixture，只读）。"""
    assert LIB_MODULES.is_dir(), f"缺少 tutorial 模块: {LIB_MODULES}"
    return LIB_MODULES
```

创建 `tests/test_tools_run_status.py`：

```python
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
    # 同一事件循环 tick 内二次提交：首个 task 尚未执行完 → 拒绝
    res = tools.run_tool(m, cfg, module="summarizer", mock=True, run_id="dup_1")
    assert res == {"error": "already running: dup_1"}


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
```

## Step 2: 运行测试确认失败

Run（本仓库根）：`python -m pytest tests/test_tools_run_status.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'specmodule_mcp.tools'`。

## Step 3: 实现 tools.py（run + status）

创建 `specmodule_mcp/tools.py`：

```python
"""传输无关工具处理器：run / status / peek / review（薄封装，零业务逻辑）。

签名只用 JSON 可序列化参数、返回 JSON 可序列化 dict——不依赖 MCP SDK 类型。
"""

from __future__ import annotations

import json
import time
import uuid
from typing import Any

from llm.client import create_llm_client
from llm.config import LLMConfig
from llm.mock import MockLLMClient
from module_harness import HarnessRegistry, Module, discover_modules
from module_harness.events import EventBus
from module_harness.spec import Tasklist
from module_harness.status import query_run_status
from module_harness.store import resolve_module, store_home
from module_harness.translator import TemplateLoader

from .config import ServerConfig
from .runner import RunManager


def _build_llm_client(mock: bool) -> Any:
    """--mock 用假客户端；否则从环境加载（失败提示 --mock）。"""
    if mock:
        return MockLLMClient()
    try:
        config = LLMConfig.from_env(store_root=store_home())
    except ValueError as e:
        raise ValueError(f"LLM 环境配置失败: {e}\n提示：可加 mock=true 免 key 冒烟")
    if not config.is_configured:
        raise ValueError("LLM 未配置 API key——请配置 config.json + .env，或加 mock=true")
    return create_llm_client(config)


def _resolve_entry(module: str) -> Any:
    """按库搜索链解析 entry 模块；packed 形态 MVP 不支持。"""
    src = resolve_module(module)
    if src is None:
        raise ValueError(f"模块 '{module}' 未找到")
    if src.is_packed:
        raise ValueError(f"模块 '{module}' 为 packed 形态——MVP 仅支持 entry 模块")
    entries = discover_modules(src.path.parent)
    entry = entries.get(module)
    if entry is None:
        raise ValueError(f"模块 '{module}' 入口解析失败")
    return entry


def _parse_json_arg(raw: str | None, label: str) -> dict[str, Any] | None:
    if raw is None:
        return None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise ValueError(f"{label} 不是合法 JSON: {e}")
    if not isinstance(data, dict):
        raise ValueError(f"{label} 必须是 JSON 对象")
    return data


def run_tool(
    manager: RunManager,
    cfg: ServerConfig,
    module: str,
    spec: str | None = None,
    template: str | None = None,
    tasklist: str | None = None,
    max_ticks: int = 100,
    run_id: str | None = None,
    mock: bool = False,
) -> dict[str, Any]:
    """异步发起运行：同步校验通过 → 后台 task → 立刻返回 run_id。"""
    if template and tasklist:
        return {"error": "template 与 tasklist 互斥——只能二选一"}
    try:
        entry = _resolve_entry(module)
        spec_data = _parse_json_arg(spec, "spec")
        if spec_data is None:
            spec_data = entry.default_spec
        if spec_data is None:
            return {"error": "ValueError: 缺少 spec——请传 spec 或配置 default_spec"}
        template_name = template or entry.default_template
        if tasklist is None and template_name not in entry.templates:
            available = ", ".join(sorted(entry.templates))
            return {"error": f"ValueError: 模板 '{template_name}' 未注册——可用: {available}"}
        tasklist_obj = None
        if tasklist is not None:
            data = _parse_json_arg(tasklist, "tasklist")
            tasklist_obj = Tasklist.from_json(data)
        llm_client = _build_llm_client(mock)
    except ValueError as e:
        return {"error": f"ValueError: {e}"}
    rid = run_id or f"mod_{uuid.uuid4().hex[:8]}"
    return manager.submit(rid, lambda: _execute_run(
        cfg, entry, spec_data, template_name, tasklist_obj,
        max_ticks, llm_client, rid,
    ))


async def _execute_run(
    cfg: ServerConfig,
    entry: Any,
    spec_data: dict[str, Any],
    template_name: str | None,
    tasklist_obj: Tasklist | None,
    max_ticks: int,
    llm_client: Any,
    rid: str,
) -> None:
    """后台执行：接线与库 CLI _cmd_run 一致 + base_dir 落盘。"""
    loader = TemplateLoader()
    for name, data in entry.templates.items():
        loader.register(name, data)
    event_bus = EventBus()
    if entry.build_registry is not None:
        registry = entry.build_registry(llm_client, template_name, event_bus)
    else:
        registry = HarnessRegistry(llm_client=llm_client, event_bus=event_bus)
    # Module 二选一不变量：tasklist 覆盖时 template_name 置 None（同 CLI）
    mod = Module(
        spec=spec_data,
        template_name=None if tasklist_obj is not None else template_name,
        tasklist=tasklist_obj,
        llm_client=llm_client,
        event_bus=event_bus,
        template_loader=loader,
        module_id=rid,
        base_dir=cfg.base_dir,
        registry=registry,
        review_harness=entry.review_harness,
        modules=entry.submodules,
    )
    try:
        await mod.run(max_ticks=max_ticks)
    finally:
        mod.close()


def status_tool(manager: RunManager, cfg: ServerConfig, run_id: str) -> dict[str, Any]:
    """查询运行状态：query_run_status 全字段 + stale 提示。"""
    st = query_run_status(run_id, base_dir=cfg.base_dir)
    if st is None:
        err = manager.error(run_id)
        return {"error": err} if err else {"error": f"run not found: {run_id}"}
    out: dict[str, Any] = {
        "module_id": st.module_id,
        "phase": st.phase,
        "status": st.status,
        "tick": st.tick,
        "fireable": list(st.fireable),
        "fired": list(st.fired),
        "outputs": st.outputs,
        "node_states": st.node_states,
        "error": st.error,
        "updated_at": st.updated_at,
    }
    out["stale"] = (
        st.phase == "running"
        and (time.time() - st.updated_at) > cfg.stale_after_seconds
    )
    if st.error is None:
        bgerr = manager.error(run_id)
        if bgerr:
            out["error"] = bgerr
    return out
```

## Step 4: 运行测试确认通过

Run：`python -m pytest tests/test_tools_run_status.py -q`
Expected: PASS（10 passed）。

## Step 5: 提交

```bash
git add specmodule_mcp/tools.py tests/conftest.py tests/test_tools_run_status.py
git commit -m "feat: run/status 工具处理器（异步发起 + 状态查询 + stale）"
```
