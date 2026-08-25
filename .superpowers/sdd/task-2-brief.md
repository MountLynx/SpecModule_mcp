# Task 2: 库 — `Module(base_dir=...)` 落盘位置可控

> 来源：docs/superpowers/plans/2026-08-26-specmodule-mcp-mvp.md（Task 2）。
> 这是你的需求单——所有精确值（签名、测试用例、代码）以此为准，逐字使用。

**Files:**
- Create: `../SpecModule/module_harness/tests/test_base_dir.py`
- Modify: `../SpecModule/module_harness/module.py`（`_persist_dir`、`_status_path`、`__init__`、`_write_phase`、`_build_runner_async`）

**Interfaces:**
- Consumes: `Module` 现有构造参数（spec / template_name XOR tasklist / llm_client / registry / review_harness / module_id / persist / status_file / hooks）
- Produces: `Module.__init__(..., base_dir: Path | None = None)` — 新关键字参数；None（默认）→ 行为不变（cwd 落盘）；给定 → `_persist_dir(module_id, base_dir)` / `_status_path(module_id, base_dir)` 指向 `<base_dir>/.specmodule/runs/<run_id>/`。

## Step 1: 写失败测试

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

## Step 2: 运行测试确认失败

Run（从库根 `C:/Users/xingy/Desktop/开发/SpecModule`）：`python -m pytest module_harness/tests/test_base_dir.py -q`
Expected: FAIL — `TypeError: Module.__init__() got an unexpected keyword argument 'base_dir'`。

## Step 3: 实现 base_dir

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

注意：module.py 中 `_persist_dir`/`_status_path` 只有这两处调用点（`_write_phase` 与 `_build_runner_async`），改完确认无遗漏。

## Step 4: 运行测试确认通过

Run：`python -m pytest module_harness/tests/test_base_dir.py -q`
Expected: PASS（2 passed）。

## Step 5: 跑库 baseline + 提交

Run：`python -m pytest module_harness/tests/ llm/tests/ -q -m "not smoke"`
Expected: 全绿。

```bash
cd ../SpecModule
git add module_harness/tests/test_base_dir.py module_harness/module.py
git commit -m "feat: Module(base_dir=...) 落盘位置可控（MCP --base-dir 依赖）"
```
