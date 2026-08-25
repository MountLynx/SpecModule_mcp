# SpecModule MCP MVP 实现计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 交付 specmodule-mcp MCP 服务器 MVP：run（异步发起）/ status / peek / review 四个工具，agent 通过 MCP 发起并监控 specmodule 运行。

**Architecture:** 两个仓库协作。库仓库 `../SpecModule`（相对本仓库根）先完成 3 个 API 增补（`query_value`、`Module(base_dir)`、`llm/mock.py`）；本仓库 `specmodule_mcp/` 包实现传输无关纯函数处理器（tools.py）+ 后台任务注册表（runner.py）+ FastMCP stdio 入口（server.py）。处理器不依赖 MCP SDK 类型，HTTP 传输将来只需在 server.py 加分支。

**Tech Stack:** Python ≥3.10（开发 3.13）、官方 `mcp` SDK（FastMCP）、`specmodule` 库（editable 安装）、pytest + pytest-asyncio + unittest.mock。

## Global Constraints

- 库仓库路径：`../SpecModule`（相对本仓库根 `C:/Users/xingy/Desktop/开发/SpecModule_mcp`），改库遵循其 `AGENTS.md`：`from __future__ import annotations` 首行、中文 docstring、类型化签名、层顺序 `tickflow → llm → module_harness` 无环。
- 库测试 baseline 必须保持全绿：从库根运行 `python -m pytest module_harness/tests/ llm/tests/ -q -m "not smoke"`。
- 本仓库测试：`python -m pytest tests/ -q`，需先 `pip install -e .[dev]`（dev extra 含 pytest-asyncio）。
- 测试绝不触碰真实 `~/.specmodule`：`SPECMODULE_HOME` / `SPECMODULE_PATH` 一律 monkeypatch / 子进程 env 隔离。
- 无 lint/format 工具，不引入。
- 每个任务独立可测、独立 commit；库改动在库仓库 commit，本仓库改动在本仓库 commit。

---

### Task 1: 库 — `query_value` 细粒度查询（query.py + 导出）

**Files:**
- Create: `../SpecModule/module_harness/tests/test_query_value.py`
- Modify: `../SpecModule/module_harness/query.py`（文件末尾追加）
- Modify: `../SpecModule/module_harness/__init__.py`（`from .query import (...)` 与 `__all__` 追加 `QueryValueResult, query_value`）

**Interfaces:**
- Consumes: `query_run_status`（status.py，已有）、`tickflow.persistence.SqliteBackend`、`tickflow.state.NodeState`（测试用）
- Produces: `QueryValueResult(tick, value, found=True, available=None)` 数据类；`query_value(module_id: str, path: str, *, base_dir: Path | None = None) -> QueryValueResult | None`。寻址：顶层标量 `phase/status/tick/fireable/fired/error/updated_at`、`outputs.<node>.<key...>`、`state.<node>.<key...>`；整数段 = list 下标；未命中 → `found=False` + `available`（失败前缀的键/下标列表）；run 不存在 → None；空 path → `ValueError`。

- [ ] **Step 1: 写失败测试**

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

- [ ] **Step 2: 运行测试确认失败**

Run（从 `../SpecModule` 根）：`python -m pytest module_harness/tests/test_query_value.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'module_harness.query'` 中无 `query_value`（ImportError）。

- [ ] **Step 3: 实现 query_value**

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

在 `module_harness/__init__.py`：`from .query import (...)` 括号内追加 `QueryValueResult, query_value`，`__all__` 同步追加（保持两个列表一致）。

- [ ] **Step 4: 运行测试确认通过**

Run：`python -m pytest module_harness/tests/test_query_value.py -q`
Expected: PASS（7 passed）。

- [ ] **Step 5: 跑库 baseline + 提交**

Run（库根）：`python -m pytest module_harness/tests/ llm/tests/ -q -m "not smoke"`
Expected: 全绿（既有 209 左右用例 + 新增 7 个，无失败）。

```bash
cd ../SpecModule
git add module_harness/tests/test_query_value.py module_harness/query.py module_harness/__init__.py
git commit -m "feat: query_value 细粒度查询（MCP peek 库侧实现）"
```

---

### Task 2: 库 — `Module(base_dir=...)` 落盘位置可控

**Files:**
- Create: `../SpecModule/module_harness/tests/test_base_dir.py`
- Modify: `../SpecModule/module_harness/module.py`（`_persist_dir`、`_status_path`、`__init__`、`_write_phase`、`_build_runner_async`）

**Interfaces:**
- Consumes: `Module` 现有构造参数（spec / template_name XOR tasklist / llm_client / registry / review_harness / module_id / persist / status_file / hooks）
- Produces: `Module.__init__(..., base_dir: Path | None = None)` — 新关键字参数；None（默认）→ 行为不变（cwd 落盘）；给定 → `_persist_dir(module_id, base_dir)` / `_status_path(module_id, base_dir)` 指向 `<base_dir>/.specmodule/runs/<run_id>/`。

- [ ] **Step 1: 写失败测试**

创建 `../SpecModule/module_harness/tests/test_base_dir.py`：

```python
"""Module(base_dir=...)：持久化落盘位置可控（MCP 服务器 --base-dir 依赖）。"""

import json
from unittest.mock import AsyncMock, MagicMock

import pytest

from llm.client import LLMResponse
from module_harness.config import HarnessConfig
from module_harness.graph_builder import TasklistTranslator
from module_harness.module import Module
from module_harness.registry import HarnessRegistry
from module_harness.spec import Spec, TaskDefinition, Tasklist


def _make_module(monkeypatch, work_dir, **kw):
    """任务书直通 + 零 LLM：mock client + review_harness=None。"""
    mock_llm = MagicMock()
    mock_llm.complete = AsyncMock(return_value=LLMResponse(content='{"ok": true}'))
    reg = HarnessRegistry(llm_client=mock_llm)
    reg.harness("probe", HarnessConfig(prompt_core="x={spec}"))
    tl = Tasklist(
        tasks={"A": TaskDefinition(type="harness", harness="probe",
                                   inputs={"spec": "{spec}"})},
        flow="[A]",
    )
    return Module(
        spec={"a": 1}, tasklist=tl, llm_client=mock_llm, registry=reg,
        module_id="mod_base", review_harness=None, **kw,
    )


@pytest.mark.asyncio
async def test_base_dir_persists_under_base(tmp_path, monkeypatch):
    work = tmp_path / "work"
    work.mkdir()
    (tmp_path / "elsewhere").mkdir()
    monkeypatch.chdir(tmp_path / "elsewhere")   # cwd 故意指向别处
    mod = _make_module(monkeypatch, work, base_dir=work)
    await mod.run(max_ticks=5)
    run_dir = work / ".specmodule" / "runs" / "mod_base"
    assert (run_dir / "run.sqlite").exists()
    status = json.loads((run_dir / "status.json").read_text(encoding="utf-8"))
    assert status["phase"] == "done"
    assert not (tmp_path / "elsewhere" / ".specmodule").exists()


@pytest.mark.asyncio
async def test_default_stays_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    mod = _make_module(monkeypatch, tmp_path)
    await mod.run(max_ticks=5)
    assert (tmp_path / ".specmodule" / "runs" / "mod_base" / "status.json").exists()
```

- [ ] **Step 2: 运行测试确认失败**

Run：`python -m pytest module_harness/tests/test_base_dir.py -q`
Expected: FAIL — `TypeError: Module.__init__() got an unexpected keyword argument 'base_dir'`。

- [ ] **Step 3: 实现 base_dir**

修改 `../SpecModule/module_harness/module.py`：

```python
def _persist_dir(module_id: str, base_dir: Path | None = None) -> Path:
    """``<base_dir>/.specmodule/runs/<run_id>/run.sqlite``（D9）。

    run_id = module_id：一个任务一次运行一个子目录、一个独立 SQLite 数据库。
    base_dir 缺省 = 当前工作目录。
    """
    return (base_dir or Path.cwd()) / ".specmodule" / "runs" / module_id / "run.sqlite"


def _status_path(module_id: str, base_dir: Path | None = None) -> Path:
    """``<base_dir>/.specmodule/runs/<module_id>/status.json``（roadmap #7）。

    阶段级运行状态文件：与 run.sqlite 同目录，跨进程查询的轻量通道。
    """
    return (base_dir or Path.cwd()) / ".specmodule" / "runs" / module_id / "status.json"
```

`__init__` 签名新增（放在 `module_id` 参数之后）：

```python
        module_id: str | None = None,
        base_dir: Path | None = None,
        registry: HarnessRegistry | None = None,
```

构造函数体内（`self.module_id = ...` 之后）追加：

```python
        self._base_dir = base_dir or Path.cwd()
```

`_write_phase` 内 `path = _status_path(self.module_id)` 改为：

```python
        path = _status_path(self.module_id, self._base_dir)
```

`_build_runner_async` 内 `SqliteBackend(_persist_dir(self.module_id))` 改为：

```python
        backend = (
            SqliteBackend(_persist_dir(self.module_id, self._base_dir))
            if self.persist
            else NullBackend()
        )
```

- [ ] **Step 4: 运行测试确认通过**

Run：`python -m pytest module_harness/tests/test_base_dir.py -q`
Expected: PASS（2 passed）。

- [ ] **Step 5: 跑库 baseline + 提交**

Run：`python -m pytest module_harness/tests/ llm/tests/ -q -m "not smoke"`
Expected: 全绿。

```bash
cd ../SpecModule
git add module_harness/tests/test_base_dir.py module_harness/module.py
git commit -m "feat: Module(base_dir=...) 落盘位置可控（MCP --base-dir 依赖）"
```

---

### Task 3: 库 — `MockLLMClient` 移至 `llm/mock.py`

**Files:**
- Create: `../SpecModule/llm/mock.py`
- Modify: `../SpecModule/module_harness/cli.py`（删除类定义，改 import）
- Modify: `../SpecModule/llm/__init__.py`（导出 `MockLLMClient`）

**Interfaces:**
- Consumes: 现有 `MockLLMClient`（cli.py 内 10 行类，`async def complete(**kwargs) -> LLMResponse`）
- Produces: `llm.mock.MockLLMClient`（同名同行为）；`module_harness.cli.MockLLMClient` 仍可导入（re-import 兼容）；`llm.MockLLMClient` 新导出。MCP 服务器从 `llm.mock` 导入。

- [ ] **Step 1: 创建 llm/mock.py 并改 cli.py**

创建 `../SpecModule/llm/mock.py`：

```python
"""Mock LLM 客户端：--mock / 测试用假客户端（免 key 免网络）。"""

from __future__ import annotations

import json
from typing import Any

from .client import LLMResponse


class MockLLMClient:
    """通用假客户端：output_format=json_object 时返回宽松合法 JSON。

    翻译通道（script 翻译器）不经 LLM，天然可用；json_object 输出可通过
    OutputValidator；text 输出为占位文本。
    """

    async def complete(self, **kwargs: Any) -> LLMResponse:
        fmt = kwargs.get("output_format") or {}
        if fmt.get("type") == "json_object":
            content = json.dumps(
                {"result": "mock output", "summary": "mock", "issues": []}
            )
        else:
            content = "mock output"
        return LLMResponse(content=content)
```

`../SpecModule/module_harness/cli.py`：删除 `class MockLLMClient:` 整段（原 ~62-78 行，含 docstring 与 `complete`），在文件顶部 import 区追加：

```python
from llm.mock import MockLLMClient
```

`../SpecModule/llm/__init__.py`：`from .client import (...)` 之后追加 `from .mock import MockLLMClient`，`__all__` 追加 `"MockLLMClient"`。

- [ ] **Step 2: 验证 CLI --mock 路径不回归**

Run（库根）：`python -m pytest module_harness/tests/test_store_run.py example/test_ppt_cli.py -q`
Expected: PASS（这两个文件覆盖 CLI `--mock` 运行路径）。

- [ ] **Step 3: 跑库 baseline + 提交**

Run：`python -m pytest module_harness/tests/ llm/tests/ -q -m "not smoke"`
Expected: 全绿。

```bash
cd ../SpecModule
git add llm/mock.py llm/__init__.py module_harness/cli.py
git commit -m "refactor: MockLLMClient 移至 llm/mock.py（第二个消费者：MCP 服务器）"
```

---

### Task 4: 本仓库 — 脚手架 + `config.py`

**Files:**
- Create: `pyproject.toml`
- Create: `specmodule_mcp/__init__.py`
- Create: `specmodule_mcp/config.py`
- Create: `tests/conftest.py`
- Create: `tests/test_config.py`

**Interfaces:**
- Consumes: 库安装包 `specmodule`（editable：`pip install -e ../SpecModule`）
- Produces: `ServerConfig(base_dir: Path, modules_dir: Path | None, stale_after_seconds: float)` + `ServerConfig.from_args(argv=None)`（解析 `--base-dir` / `--modules-dir` / `--stale-after-seconds`，base_dir 兜底 `$SPECMODULE_BASE_DIR` 或 cwd）+ `apply_env()`（modules_dir 注入 `SPECMODULE_PATH` 头部）。后续任务统一消费。

- [ ] **Step 1: 创建项目文件 + 安装依赖**

创建 `pyproject.toml`：

```toml
[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[project]
name = "specmodule-mcp"
version = "0.1.0"
description = "SpecModule MCP 服务器（agent 消费通道，薄层零逻辑）"
requires-python = ">=3.10"
dependencies = ["mcp>=1.0", "specmodule>=0.1.1"]

[project.optional-dependencies]
dev = ["pytest", "pytest-asyncio"]

[project.scripts]
specmodule-mcp = "specmodule_mcp.server:main"

[tool.setuptools.packages.find]
include = ["specmodule_mcp*"]
```

创建 `specmodule_mcp/__init__.py`：

```python
"""SpecModule MCP 服务器——agent 消费通道（薄层零逻辑）。"""

__version__ = "0.1.0"
```

创建 `tests/test_config.py`：

```python
"""ServerConfig：CLI args + 环境变量解析。"""

import os

from specmodule_mcp.config import ServerConfig


def test_defaults_to_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("SPECMODULE_BASE_DIR", raising=False)
    cfg = ServerConfig.from_args([])
    assert cfg.base_dir == tmp_path
    assert cfg.stale_after_seconds == 600.0
    assert cfg.modules_dir is None


def test_base_dir_env_fallback(tmp_path, monkeypatch):
    monkeypatch.setenv("SPECMODULE_BASE_DIR", str(tmp_path))
    cfg = ServerConfig.from_args([])
    assert cfg.base_dir == tmp_path


def test_base_dir_arg_beats_env(tmp_path, monkeypatch):
    monkeypatch.setenv("SPECMODULE_BASE_DIR", str(tmp_path / "env"))
    cfg = ServerConfig.from_args(["--base-dir", str(tmp_path / "arg")])
    assert cfg.base_dir == tmp_path / "arg"


def test_modules_dir_injects_specmodule_path(tmp_path, monkeypatch):
    monkeypatch.delenv("SPECMODULE_PATH", raising=False)
    mods = tmp_path / "mods"
    cfg = ServerConfig.from_args(["--modules-dir", str(mods)])
    assert cfg.modules_dir == mods
    assert os.environ["SPECMODULE_PATH"] == str(mods)


def test_modules_dir_prepends_existing(tmp_path, monkeypatch):
    monkeypatch.setenv("SPECMODULE_PATH", "/existing")
    mods = tmp_path / "mods"
    ServerConfig.from_args(["--modules-dir", str(mods)])
    parts = os.environ["SPECMODULE_PATH"].split(os.pathsep)
    assert parts[0] == str(mods) and parts[1] == "/existing"


def test_stale_after_seconds_arg():
    cfg = ServerConfig.from_args(["--stale-after-seconds", "30"])
    assert cfg.stale_after_seconds == 30.0
```

- [ ] **Step 1b: 安装依赖**

```bash
pip install -e ../SpecModule
pip install -e .[dev]
```

Expected: 两个 editable 安装成功（`specmodule-mcp` console script 注册）。

- [ ] **Step 2: 运行测试确认失败**

Run：`python -m pytest tests/test_config.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'specmodule_mcp'`（config.py 不存在）。

- [ ] **Step 3: 实现 config.py**

创建 `specmodule_mcp/config.py`：

```python
"""服务器配置：CLI args + 环境变量 → ServerConfig（无配置文件）。"""

from __future__ import annotations

import argparse
import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class ServerConfig:
    base_dir: Path = field(default_factory=Path.cwd)      # 运行根目录
    modules_dir: Path | None = None                        # module 搜索目录
    stale_after_seconds: float = 600.0                     # status.stale 阈值

    def apply_env(self) -> None:
        """modules_dir 注入 SPECMODULE_PATH 头部（库 store 搜索链）。"""
        if self.modules_dir is None:
            return
        existing = os.environ.get("SPECMODULE_PATH", "")
        os.environ["SPECMODULE_PATH"] = (
            str(self.modules_dir) + (os.pathsep + existing if existing else "")
        )

    @classmethod
    def from_args(cls, argv: list[str] | None = None) -> "ServerConfig":
        parser = argparse.ArgumentParser(prog="specmodule-mcp")
        parser.add_argument("--base-dir", default=None,
                            help="运行根目录（默认 $SPECMODULE_BASE_DIR 或 cwd）")
        parser.add_argument("--modules-dir", default=None,
                            help="module 搜索目录（追加到库搜索链头部）")
        parser.add_argument("--stale-after-seconds", type=float, default=600.0,
                            help="status.stale 判定阈值（秒，默认 600）")
        args = parser.parse_args(argv)
        base_dir = Path(
            args.base_dir
            or os.environ.get("SPECMODULE_BASE_DIR")
            or Path.cwd()
        )
        cfg = cls(
            base_dir=base_dir,
            modules_dir=Path(args.modules_dir) if args.modules_dir else None,
            stale_after_seconds=args.stale_after_seconds,
        )
        cfg.apply_env()
        return cfg
```

- [ ] **Step 4: 运行测试确认通过**

Run：`python -m pytest tests/test_config.py -q`
Expected: PASS（6 passed）。

- [ ] **Step 5: 提交**

```bash
git add pyproject.toml specmodule_mcp/__init__.py specmodule_mcp/config.py tests/test_config.py
git commit -m "feat: 脚手架 + ServerConfig（--base-dir/--modules-dir/--stale-after-seconds）"
```

---

### Task 5: 本仓库 — `runner.py` 后台任务注册表

**Files:**
- Create: `specmodule_mcp/runner.py`
- Create: `tests/test_runner.py`

**Interfaces:**
- Consumes: 无（纯 asyncio）
- Produces: `RunManager.submit(run_id: str, factory: Callable[[], Awaitable[None]]) -> dict`（`{"run_id", "accepted": True}` 或 `{"error": "already running: <id>"}`）；`RunManager.error(run_id) -> str | None`。task 内异常捕获 → 记入 error（CancelledError 重抛）。状态唯一来源是磁盘——task 不保存结果。

- [ ] **Step 1: 写失败测试**

创建 `tests/test_runner.py`：

```python
"""RunManager：后台任务生命周期、单写者、异常捕获。"""

import asyncio

import pytest

from specmodule_mcp.runner import RunManager


@pytest.mark.asyncio
async def test_submit_returns_run_id_and_executes():
    m = RunManager()
    called = []

    async def factory():
        called.append(1)

    res = m.submit("r1", factory)
    assert res == {"run_id": "r1", "accepted": True}
    await asyncio.sleep(0.02)
    assert called == [1]


@pytest.mark.asyncio
async def test_duplicate_running_rejected():
    m = RunManager()
    started = asyncio.Event()

    async def factory():
        started.set()
        await asyncio.Event().wait()   # 挂住直到被取消

    m.submit("r1", factory)
    await started.wait()
    assert m.submit("r1", factory) == {"error": "already running: r1"}
    for t in m._tasks.values():
        t.cancel()


@pytest.mark.asyncio
async def test_error_captured():
    m = RunManager()

    async def factory():
        raise ValueError("boom")

    m.submit("r1", factory)
    await asyncio.sleep(0.02)
    assert m.error("r1") == "ValueError: boom"


@pytest.mark.asyncio
async def test_finished_allows_resubmit():
    m = RunManager()

    async def factory():
        pass

    m.submit("r1", factory)
    await asyncio.sleep(0.02)
    assert m.submit("r1", factory)["accepted"] is True
```

- [ ] **Step 2: 运行测试确认失败**

Run：`python -m pytest tests/test_runner.py -q`
Expected: FAIL — ImportError（runner.py 不存在）。

- [ ] **Step 3: 实现 runner.py**

创建 `specmodule_mcp/runner.py`：

```python
"""后台运行管理：run_id → asyncio.Task 注册表（单写者）。"""

from __future__ import annotations

import asyncio
import logging
from typing import Any, Awaitable, Callable

log = logging.getLogger(__name__)


class RunManager:
    """run 工具的后台执行器。

    submit 同步校验后建 task 立刻返回 run_id；task 内异常捕获进 error 表。
    状态唯一来源是磁盘（run.sqlite + status.json）——task 不保存结果。
    """

    def __init__(self) -> None:
        self._tasks: dict[str, asyncio.Task] = {}
        self._errors: dict[str, str] = {}

    def submit(
        self, run_id: str, factory: Callable[[], Awaitable[None]]
    ) -> dict[str, Any]:
        """提交后台运行。同 run_id 未完成 → {"error": "already running"}。"""
        task = self._tasks.get(run_id)
        if task is not None and not task.done():
            return {"error": f"already running: {run_id}"}
        new_task = asyncio.create_task(self._execute(run_id, factory))
        self._tasks[run_id] = new_task
        return {"run_id": run_id, "accepted": True}

    def error(self, run_id: str) -> str | None:
        """运行异常信息（task 内部捕获后记录）。"""
        return self._errors.get(run_id)

    async def _execute(
        self, run_id: str, factory: Callable[[], Awaitable[None]]
    ) -> None:
        try:
            await factory()
        except asyncio.CancelledError:
            raise
        except Exception as e:
            self._errors[run_id] = f"{type(e).__name__}: {e}"
            log.exception("run %s 失败", run_id)
```

- [ ] **Step 4: 运行测试确认通过**

Run：`python -m pytest tests/test_runner.py -q`
Expected: PASS（4 passed）。

- [ ] **Step 5: 提交**

```bash
git add specmodule_mcp/runner.py tests/test_runner.py
git commit -m "feat: RunManager 后台任务注册表（单写者 + 异常捕获）"
```

---

### Task 6: 本仓库 — `tools.py`：run + status

**Files:**
- Create: `specmodule_mcp/tools.py`
- Create: `tests/conftest.py`（fixtures：cfg + 库路径）
- Create: `tests/test_tools_run_status.py`

**Interfaces:**
- Consumes: `RunManager`（Task 5）、`ServerConfig`（Task 4）、库 `store.resolve_module` / `discover_modules` / `Module` / `HarnessRegistry` / `TemplateLoader` / `EventBus` / `query_run_status`、`llm.mock.MockLLMClient`（Task 3）、`llm.config.LLMConfig` / `llm.client.create_llm_client`
- Produces:
  - `run_tool(manager, cfg, module, spec=None, template=None, tasklist=None, max_ticks=100, run_id=None, mock=False) -> dict`：同步校验（module 解析、spec JSON、template 存在性、tasklist JSON）失败 → `{"error": "..."}` 不建 task；成功 → `manager.submit` → `{"run_id", "accepted": True}`。packed 模块 → 明确错误。执行接线与 CLI `_cmd_run` 一致：entry.build_registry（或空 registry）→ `Module(..., base_dir=cfg.base_dir)` → `await run(max_ticks)` → `close()`。tasklist 语义校验失败（harness 未注册等）异步暴露。
  - `status_tool(manager, cfg, run_id) -> dict`：`query_run_status` 全字段 + `stale`（phase=="running" 且 age > stale_after_seconds）；None → manager.error 优先，否则 `{"error": "run not found: <id>"}`；磁盘无 error 但 manager 有后台错误 → error 字段覆盖。

- [ ] **Step 1: conftest + 写失败测试**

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

注意：`test_run_accepts_then_status_done` 依赖 Task 1-3 的库改动（mock client 位置、base_dir、query 层）。若库任务未完成，先完成 Task 1-3。

- [ ] **Step 2: 运行测试确认失败**

Run：`python -m pytest tests/test_tools_run_status.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'specmodule_mcp.tools'`。

- [ ] **Step 3: 实现 tools.py（run + status）**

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

- [ ] **Step 4: 运行测试确认通过**

Run：`python -m pytest tests/test_tools_run_status.py -q`
Expected: PASS（10 passed）。

- [ ] **Step 5: 提交**

```bash
git add specmodule_mcp/tools.py tests/conftest.py tests/test_tools_run_status.py
git commit -m "feat: run/status 工具处理器（异步发起 + 状态查询 + stale）"
```

---

### Task 7: 本仓库 — `tools.py`：peek + review

**Files:**
- Modify: `specmodule_mcp/tools.py`（追加两个函数 + import）
- Create: `tests/test_tools_peek_review.py`

**Interfaces:**
- Consumes: 库 `query_value` / `QueryValueResult`（Task 1）、`build_timeline` / `filter_tick` / `filter_node` / `filter_failed` / `timeline_to_dict`（query.py，已有）
- Produces: `peek_tool(cfg, run_id, path, max_chars=20000) -> dict`（`{run_id, tick, path, value[, truncated]}`；未命中 → `{"error", "available"}`）；`review_tool(cfg, run_id, tick=None, node=None, failed_only=False) -> dict`（`timeline_to_dict` 形状 + 过滤）

- [ ] **Step 1: 写失败测试**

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

- [ ] **Step 2: 运行测试确认失败**

Run：`python -m pytest tests/test_tools_peek_review.py -q`
Expected: FAIL — `AttributeError: module 'specmodule_mcp.tools' has no attribute 'peek_tool'`。

- [ ] **Step 3: 实现 peek_tool / review_tool**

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

- [ ] **Step 4: 运行测试确认通过**

Run：`python -m pytest tests/test_tools_peek_review.py -q`
Expected: PASS（7 passed）。

- [ ] **Step 5: 全量回归 + 提交**

Run：`python -m pytest tests/ -q`
Expected: PASS（17 passed）。

```bash
git add specmodule_mcp/tools.py tests/test_tools_peek_review.py
git commit -m "feat: peek/review 工具处理器（细粒度查询 + 时间线审阅）"
```

---

### Task 8: 本仓库 — `server.py` FastMCP 入口 + 协议冒烟

**Files:**
- Create: `specmodule_mcp/server.py`
- Create: `tests/test_server.py`

**Interfaces:**
- Consumes: `tools` 四函数（Task 6/7）、`RunManager`、`ServerConfig`、FastMCP（`mcp` 包）
- Produces: `build_server(cfg) -> FastMCP`（注册 run/status/peek/review 四个工具）；`main(argv=None) -> int`（`ServerConfig.from_args` → `build_server` → `mcp.run(transport="stdio")`）；console script `specmodule-mcp`。

- [ ] **Step 1: 写失败测试**

创建 `tests/test_server.py`：

```python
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
        command=[sys.executable, "-m", "specmodule_mcp.server"],
        args=["--base-dir", str(tmp_path / "runs"), "--modules-dir", str(LIB_MODULES)],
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
```

注意：`_call_text` 是 async 函数但定义里用了 `await` 而函数体第一行是 `result = await ...`——**必须声明 `async def _call_text`**。上面的定义漏了 `async` 关键字，实现时以 `async def _call_text(session, name, args):` 为准。

- [ ] **Step 2: 运行测试确认失败**

Run：`python -m pytest tests/test_server.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'specmodule_mcp.server'`。

- [ ] **Step 3: 实现 server.py**

创建 `specmodule_mcp/server.py`：

```python
"""MCP 服务器入口：FastMCP 工具注册（stdio；HTTP 传输预留）。"""

from __future__ import annotations

import sys
from typing import Any

from mcp.server.fastmcp import FastMCP

from . import tools
from .config import ServerConfig
from .runner import RunManager


def build_server(cfg: ServerConfig) -> FastMCP:
    """构造 FastMCP 实例并注册四个工具（处理器与传输解耦）。"""
    manager = RunManager()
    mcp = FastMCP("specmodule")

    @mcp.tool()
    def run(
        module: str,
        spec: str | None = None,
        template: str | None = None,
        tasklist: str | None = None,
        max_ticks: int = 100,
        run_id: str | None = None,
        mock: bool = False,
    ) -> dict[str, Any]:
        """按 module + spec 发起运行（异步：立刻返回 run_id，后台执行）。"""
        return tools.run_tool(manager, cfg, module, spec, template, tasklist,
                              max_ticks, run_id, mock)

    @mcp.tool()
    def status(run_id: str) -> dict[str, Any]:
        """查询运行状态（phase/tick/outputs/stale）。"""
        return tools.status_tool(manager, cfg, run_id)

    @mcp.tool()
    def peek(run_id: str, path: str, max_chars: int = 20000) -> dict[str, Any]:
        """查询运行中 dict 特定键的当前值（dot-path：outputs.<node>.<key> 等）。"""
        return tools.peek_tool(cfg, run_id, path, max_chars)

    @mcp.tool()
    def review(
        run_id: str,
        tick: int | None = None,
        node: str | None = None,
        failed_only: bool = False,
    ) -> dict[str, Any]:
        """历史时间线（可选 tick/node/failed_only 过滤）。"""
        return tools.review_tool(cfg, run_id, tick, node, failed_only)

    return mcp


def main(argv: list[str] | None = None) -> int:
    cfg = ServerConfig.from_args(argv)
    mcp = build_server(cfg)
    mcp.run(transport="stdio")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 4: 运行测试确认通过**

Run：`python -m pytest tests/test_server.py -q`
Expected: PASS（1 passed，含完整协议 roundtrip）。

- [ ] **Step 5: 全量回归 + 提交**

Run：`python -m pytest tests/ -q`
Expected: PASS（18 passed）。

```bash
git add specmodule_mcp/server.py tests/test_server.py
git commit -m "feat: FastMCP stdio 入口 + 协议层冒烟（4 工具注册）"
```

---

### Task 9: 验收与收尾

**Files:**
- Modify: `roadmap.md`（勾选 run/status/review，标注 peek 为新增监控工具）
- Modify: `docs/superpowers/specs/2026-08-26-specmodule-mcp-mvp-design.md`（变更日志补实现状态）

**Interfaces:**
- Consumes: 全部前序任务产物

- [ ] **Step 1: 本仓库全量测试**

Run：`python -m pytest tests/ -q`
Expected: PASS（18 passed）。

- [ ] **Step 2: 库 baseline**

Run（库根）：`python -m pytest module_harness/tests/ llm/tests/ -q -m "not smoke"`
Expected: 全绿。

- [ ] **Step 3: 更新 roadmap.md**

`roadmap.md` 工具集路线图改为：

```markdown
## 工具集路线图

- [x] **run** — 按 module + spec 发起运行（异步发起 + 后台执行）
- [x] **status** — 查询运行状态（含 stale 提示）
- [x] **review** — 历史时间线 + 过滤（复用 `build_timeline`）
- [x] **peek** — 细粒度查询运行中 dict 特定键当前值（新增，见设计文档）
- [ ] **snapshot / resume / rollback** — 快照/回退/续跑
- [ ] **module list** — 列出可用 module 供 agent 选择
```

- [ ] **Step 4: 更新设计文档变更日志状态 + 提交**

`2026-08-26-specmodule-mcp-mvp-design.md` 变更日志表追加一列/一行备注「已实现」到 #1/#2/#3（每行尾追加 `（已实现）`），提交：

```bash
git add roadmap.md docs/superpowers/specs/2026-08-26-specmodule-mcp-mvp-design.md
git commit -m "docs: MVP 验收——roadmap 勾选 + 变更日志标记已实现"
```

- [ ] **Step 5: 手工端到端验收（用户侧）**

```bash
# 服务器（stdio）：
specmodule-mcp --base-dir C:/Users/xingy/Desktop/开发/SpecModule_mcp/.specmodule \
  --modules-dir C:/Users/xingy/Desktop/开发/SpecModule/examples/tutorial/modules

# 或 MCP inspector 图形验证：
npx @modelcontextprotocol/inspector -- specmodule-mcp --base-dir <runs根> --modules-dir <tutorial modules>
```

Claude Desktop 接入配置（`claude_desktop_config.json`）：

```json
{
  "mcpServers": {
    "specmodule": {
      "command": "specmodule-mcp",
      "args": ["--base-dir", "C:/Users/xingy/Desktop/开发/SpecModule_mcp/.specmodule",
               "--modules-dir", "C:/Users/xingy/Desktop/开发/SpecModule/examples/tutorial/modules"]
    }
  }
}
```

预期行为：agent 调 `run(module="ppt_writer", mock=true)` 秒回 run_id → `status`/`peek` 轮询 → `review` 看到完整时间线（M2 PPT 验收路径，`ppt_writer` 模块需先把 `SPECMODULE_PATH` 指向 `example/modules` 或安装到 store）。
