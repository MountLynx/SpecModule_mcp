# 控制面五工具 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 为 SpecModule MCP 服务器补全控制面：`checkpoints`/`checkpoint`/`resume`/`snapshot`/`cancel` 五工具（5→10），同步在上游库收编五项共享逻辑（U1–U5），消除 MCP 与 CLI 的接线重复。

**Architecture:** 全部控制走跨进程语义（操作 run.sqlite 落盘数据 + 新建 `Module` 实例，不碰运行中对象）；resume 沿用 RunManager 线程隔离后台执行；cancel 用任务级取消（`loop.call_soon_threadsafe(task.cancel)`，Ctrl+C 同语义）。上游 `../SpecModule`（只读约束解除：遵守其 AGENTS.md，独立提交）新增 `ModuleEntry.build_module`/`create_checkpoint`/`load_snapshot_summary`/`run_db_path`/`Module.resume(rollback_to=None)`，CLI run/resume/checkpoint/snapshot 的 entry 路径同步迁移消费。

**Tech Stack:** Python ≥3.10，`specmodule`（sibling editable）+ `tickflow`（pip）+ FastMCP 1.x；pytest + pytest-asyncio + unittest.mock；无 lint/format 工具（勿引入）。

**规格:** `docs/superpowers/specs/2026-08-26-control-tools-design.md`（决策记录、U1–U5 明细、工具契约、非目标）。

**双仓路径:**
- MCP 仓库（本仓库）: `C:/Users/xingy/Desktop/开发/SpecModule_mcp/`
- 库仓库（上游）: `C:/Users/xingy/Desktop/开发/SpecModule/`

**测试命令:**
- MCP 仓库: `python -m pytest tests/ -q`（在 MCP 仓库根执行）
- 库仓库: `python -m pytest module_harness/tests/ -q -m "not smoke"`（在库仓库根执行）

---

### Task 0: 环境预检

**Files:** 无改动。

- [ ] **Step 1: 验证库是 editable 安装（上游改动对本仓库即时生效）**

Run（任意 cwd）:
```bash
python -c "import module_harness; print(module_harness.__file__)"
```
Expected: 路径指向 `C:/Users/xingy/Desktop/开发/SpecModule/module_harness/__init__.py`。若指向 site-packages，先执行 `pip install -e "C:/Users/xingy/Desktop/开发/SpecModule"`。

- [ ] **Step 2: 验证 pytest-asyncio 可用**

Run:
```bash
python -m pytest tests/test_runner.py -q --collect-only
```
Expected: 正常收集（无 pytest-asyncio 缺失报错）。

- [ ] **Step 3: 双仓基线绿**

Run:
```bash
cd "C:/Users/xingy/Desktop/开发/SpecModule_mcp" && python -m pytest tests/ -q
cd "C:/Users/xingy/Desktop/开发/SpecModule" && python -m pytest module_harness/tests/ -q -m "not smoke"
```
Expected: MCP 33 passed；库仓库全绿（记下精确数字，Task 14 更新 AGENTS.md 用）。

---

## 上游部分（库仓库 `../SpecModule`，独立提交）

### Task 1: U5 — `query.run_db_path` 公开

**Files:**
- Modify: `C:/Users/xingy/Desktop/开发/SpecModule/module_harness/query.py`（`_run_db_path` 更名公开，39-42 行附近）
- Modify: `C:/Users/xingy/Desktop/开发/SpecModule/module_harness/__init__.py`（query 导入 + `__all__`）
- Test: `C:/Users/xingy/Desktop/开发/SpecModule/module_harness/tests/test_query.py`

- [ ] **Step 1: 写失败测试**

在 `test_query.py` 末尾追加（文件已 import `SqliteBackend`；追加 `run_db_path` 到顶部 `from module_harness.query import (...)` 列表）：

```python
class TestRunDbPath:
    def test_path_rule(self, tmp_path):
        p = run_db_path("mod_x", base_dir=tmp_path)
        assert p == tmp_path / ".specmodule" / "runs" / "mod_x" / "run.sqlite"

    def test_default_base_is_cwd(self, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        assert run_db_path("mod_x") == tmp_path / ".specmodule" / "runs" / "mod_x" / "run.sqlite"
```

- [ ] **Step 2: 跑测试确认失败**

Run: `cd "C:/Users/xingy/Desktop/开发/SpecModule" && python -m pytest module_harness/tests/test_query.py::TestRunDbPath -q`
Expected: FAIL（ImportError: `run_db_path` 不存在）。

- [ ] **Step 3: 最小实现**

`query.py` 中把 `_run_db_path` 整体改名为 `run_db_path`（docstring 补一句"公开 API：CLI/MCP/Web 消费"），并替换文件内全部调用点（`build_timeline`/`build_checkpoints`/`query_value` 内的 `_run_db_path(` → `run_db_path(`；函数签名增加 `base_dir: Path | None = None` 默认值，调用点改为关键字传参）：

```python
def run_db_path(module_id: str, base_dir: Path | None = None) -> Path:
    """``<base>/.specmodule/runs/<module_id>/run.sqlite``（与 Module 对齐）。

    公开 API：CLI/MCP/Web 消费（路径规则单一来源）。
    """
    base = base_dir if base_dir is not None else Path.cwd()
    return base / ".specmodule" / "runs" / module_id / "run.sqlite"
```

`__init__.py` 的 `from .query import (...)` 列表加 `run_db_path`，`__all__` 的"共享查询层"注释块加 `"run_db_path",`。

- [ ] **Step 4: 跑测试确认通过 + 全量回归**

Run: `python -m pytest module_harness/tests/test_query.py -q` 然后 `python -m pytest module_harness/tests/ -q -m "not smoke"`
Expected: 全部 PASS。

- [ ] **Step 5: 提交（库仓库）**

```bash
cd "C:/Users/xingy/Desktop/开发/SpecModule" && git add module_harness/query.py module_harness/__init__.py module_harness/tests/test_query.py && git commit -m "feat: query.run_db_path 公开——run sqlite 路径规则单一来源（U5）"
```

---

### Task 2: U2 — `query.create_checkpoint` + CLI checkpoint 迁移

**Files:**
- Modify: `C:/Users/xingy/Desktop/开发/SpecModule/module_harness/query.py`（新增函数；`run_db_path` docstring 补 base_dir 缺省语义一行）
- Modify: `C:/Users/xingy/Desktop/开发/SpecModule/module_harness/__init__.py`（导出）
- Modify: `C:/Users/xingy/Desktop/开发/SpecModule/module_harness/cli.py`（`_cmd_checkpoint`，718-763 行附近）
- Modify: `C:/Users/xingy/Desktop/开发/SpecModule/module_harness/checkpoint.py`（本地私有 `_run_db_path` 委托公开 API——Task 1 审查建议，统一 API 原则）
- Test: `C:/Users/xingy/Desktop/开发/SpecModule/module_harness/tests/test_query.py`

**附带小项（Task 1 审查折入）：**
1. `query.py` 的 `run_db_path` docstring 追加一行：`base_dir 缺省 = Path.cwd()（服务器进程 cwd ≠ agent cwd，消费方宜显式传）。`
2. `checkpoint.py` 的本地 `_run_db_path` 改为委托：`from .query import run_db_path as _run_db_path`（或删除本地定义并在调用处直接用 `run_db_path`——取 diff 最小形态；无循环导入：query.py 不 import checkpoint）。该文件随之进入本任务提交。

- [ ] **Step 1: 写失败测试**

`test_query.py` 顶部 import 增加 `create_checkpoint`，文件末尾追加（`NodeState` 已 import）：

```python
def _seed_snapshots(tmp_path, module_id="mod_c", ticks=(1, 2)):
    """写 N 个 tick 快照（含 fired 字段，供 checkpoint/summary 消费）。"""
    run_dir = tmp_path / ".specmodule" / "runs" / module_id
    run_dir.mkdir(parents=True, exist_ok=True)
    backend = SqliteBackend(run_dir / "run.sqlite")
    for t in ticks:
        backend.save_snapshot(module_id, t, {"tick": t, "status": "running",
                                             "fired": [f"n{t}"], "fireable": []})
    backend.close()


class TestCreateCheckpoint:
    def test_names_latest_by_default(self, tmp_path):
        _seed_snapshots(tmp_path)
        out = create_checkpoint("mod_c", "good", base_dir=tmp_path)
        assert out == {"label": "manual:good", "tick": 2, "overwritten": False}
        backend = SqliteBackend(run_db_path("mod_c", base_dir=tmp_path))
        try:
            assert backend.list_checkpoints("mod_c") == [("manual:good", 2)]
        finally:
            backend.close()

    def test_explicit_tick_and_prefix_passthrough(self, tmp_path):
        _seed_snapshots(tmp_path)
        out = create_checkpoint("mod_c", "manual:early", tick=1, base_dir=tmp_path)
        assert out == {"label": "manual:early", "tick": 1, "overwritten": False}

    def test_overwrite_same_label(self, tmp_path):
        _seed_snapshots(tmp_path)
        create_checkpoint("mod_c", "good", base_dir=tmp_path)
        out = create_checkpoint("mod_c", "good", tick=1, base_dir=tmp_path)
        assert out["overwritten"] is True

    def test_missing_run_raises(self, tmp_path):
        with pytest.raises(KeyError, match="无运行记录"):
            create_checkpoint("mod_c", "x", base_dir=tmp_path)

    def test_no_snapshots_raises(self, tmp_path):
        run_dir = tmp_path / ".specmodule" / "runs" / "mod_c"
        run_dir.mkdir(parents=True)
        SqliteBackend(run_dir / "run.sqlite").close()
        with pytest.raises(KeyError, match="无可恢复快照"):
            create_checkpoint("mod_c", "x", base_dir=tmp_path)

    def test_missing_tick_raises_with_available(self, tmp_path):
        _seed_snapshots(tmp_path)
        with pytest.raises(KeyError, match=r"可用: \[1, 2\]"):
            create_checkpoint("mod_c", "x", tick=5, base_dir=tmp_path)
```

（文件需 `import pytest`——检查顶部是否已有，没有则补。）

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest module_harness/tests/test_query.py::TestCreateCheckpoint -q`
Expected: FAIL（ImportError）。

- [ ] **Step 3: 实现 `create_checkpoint`**

`query.py` 的 `build_checkpoints` 之后新增：

```python
def create_checkpoint(
    module_id: str,
    label: str,
    *,
    tick: int | None = None,
    base_dir: Path | None = None,
) -> dict[str, Any]:
    """给 tick 快照起命名检查点（复制到 checkpoints 表，manual 永久保留）。

    纯数据操作、跨进程：不依赖运行中的 runner——快照已每 tick 落盘，命名 =
    给已有快照加人类标签，之后 ``resume/rollback manual:<label>`` 按名回退。
    label 自动补 ``manual:`` 前缀（目标解析要求）；tick 缺省 = 最新。

    Raises:
        KeyError: 无运行记录 / 无 tick 快照 / tick 不存在（消息携带可用清单）。
    """
    db_path = run_db_path(module_id, base_dir)
    if not db_path.exists():
        raise KeyError(f"无运行记录: {module_id}（先执行 run）")
    from tickflow.persistence import SqliteBackend

    backend = SqliteBackend(db_path)
    try:
        ticks = backend.list_snapshots(module_id)
        if not ticks:
            raise KeyError(f"无可恢复快照: {module_id}（运行未产生任何 tick 快照）")
        target = max(ticks) if tick is None else tick
        if target not in ticks:
            raise KeyError(f"快照 tick {target} 不存在（可用: {sorted(ticks)}）")
        snap = backend.load_snapshot(module_id, target)
        if snap is None:
            raise KeyError(f"快照 tick {target} 读取失败（数据损坏？）")
        old_labels = [lbl for lbl, _ in backend.list_checkpoints(module_id)]
        label = label if label.startswith("manual:") else "manual:" + label
        backend.save_checkpoint(module_id, label, snap)
    finally:
        backend.close()
    return {"label": label, "tick": target, "overwritten": label in old_labels}
```

`__init__.py` 导入列表与 `__all__` 增加 `create_checkpoint`。

- [ ] **Step 4: CLI `_cmd_checkpoint` 迁移消费**

`cli.py` 顶部 `from .query import (...)`（46 行附近的 import 块）加 `create_checkpoint`。`_cmd_checkpoint` 整体替换为：

```python
def _cmd_checkpoint(args: argparse.Namespace) -> int:
    """给指定 tick 快照起命名检查点（数据走共享层 create_checkpoint）。"""
    run_id = args.run_id or _latest_run_id()
    if run_id is None:
        print("无运行记录（先执行 specmodule run）", file=sys.stderr)
        return 1
    try:
        out = create_checkpoint(run_id, args.label, tick=args.tick)
    except KeyError as e:
        print(f"错误: {e}", file=sys.stderr)
        return 1
    msg = f"已创建检查点 {out['label']}（tick {out['tick']}）"
    if out["overwritten"]:
        msg += "（覆盖同名）"
    print(msg)
    print(f"回退: specmodule rollback {out['label']} --module <名>（或 resume {out['label']}）")
    return 0
```

- [ ] **Step 5: 跑测试 + CLI 回归**

Run: `python -m pytest module_harness/tests/test_query.py module_harness/tests/test_cli.py -q`
Expected: 全 PASS（既有 CLI checkpoint 用例不回归；如有断言旧文案差异，以新输出修正测试不属于本任务——先确认失败原因再决定）。

- [ ] **Step 6: 提交（库仓库）**

```bash
git add module_harness/query.py module_harness/__init__.py module_harness/cli.py module_harness/checkpoint.py module_harness/tests/test_query.py && git commit -m "feat: query.create_checkpoint 跨进程命名检查点——CLI checkpoint 迁移消费（U2）"
```

---

### Task 3: U3 — `query.load_snapshot_summary` + CLI snapshot 文本模式迁移

**Files:**
- Modify: `C:/Users/xingy/Desktop/开发/SpecModule/module_harness/query.py`
- Modify: `C:/Users/xingy/Desktop/开发/SpecModule/module_harness/__init__.py`
- Modify: `C:/Users/xingy/Desktop/开发/SpecModule/module_harness/cli.py`（`_cmd_snapshot`，652-715 行附近）
- Test: `C:/Users/xingy/Desktop/开发/SpecModule/module_harness/tests/test_query.py`

- [ ] **Step 1: 写失败测试**

`test_query.py` 顶部 import 增加 `load_snapshot_summary`，末尾追加：

```python
class TestLoadSnapshotSummary:
    def test_no_db_returns_none(self, tmp_path):
        assert load_snapshot_summary("mod_c", base_dir=tmp_path) is None

    def test_latest_summary(self, tmp_path):
        _seed_snapshots(tmp_path)
        _seed(tmp_path, module_id="mod_c")   # firings：A@1 ok、B@1 failed、A@2 ok
        out = load_snapshot_summary("mod_c", base_dir=tmp_path)
        assert out["tick"] == 2
        assert out["status"] == "running"
        assert out["fired"] == ["n2"]
        assert out["outputs"] == {"A": "a2", "B": "b1"}
        assert "cancel_reason" not in out

    def test_explicit_tick(self, tmp_path):
        _seed_snapshots(tmp_path)
        out = load_snapshot_summary("mod_c", tick=1, base_dir=tmp_path)
        assert out["tick"] == 1
        assert out["fired"] == ["n1"]

    def test_missing_tick_raises_with_available(self, tmp_path):
        _seed_snapshots(tmp_path)
        with pytest.raises(KeyError, match="不存在"):
            load_snapshot_summary("mod_c", tick=9, base_dir=tmp_path)

    def test_no_snapshots_raises(self, tmp_path):
        run_dir = tmp_path / ".specmodule" / "runs" / "mod_c"
        run_dir.mkdir(parents=True)
        SqliteBackend(run_dir / "run.sqlite").close()
        with pytest.raises(KeyError, match="无可恢复快照"):
            load_snapshot_summary("mod_c", base_dir=tmp_path)
```

注：`_seed` 是文件内既有 fixture（写 firings），确认其 `module_id` 参数形态一致后复用；若签名不同（如固定 mod_x），复制一份 `_seed_firings(tmp_path, module_id="mod_c")`。

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest module_harness/tests/test_query.py::TestLoadSnapshotSummary -q`
Expected: FAIL（ImportError）。

- [ ] **Step 3: 实现 `load_snapshot_summary`**

`query.py` 的 `create_checkpoint` 之后新增：

```python
def load_snapshot_summary(
    module_id: str,
    *,
    tick: int | None = None,
    base_dir: Path | None = None,
) -> dict[str, Any] | None:
    """检视某 tick 的运行时快照摘要（status/fireable/fired/各节点最新输出）。

    outputs 取 firings 表各节点最新值（非该 tick 时点值——与 CLI snapshot
    文本模式一致；时点输出用 review(tick=N) 查）。db 缺失 → None（查询容错，
    同 build_timeline）；无快照/tick 不存在 → KeyError（消息携带可用清单）。
    """
    db_path = run_db_path(module_id, base_dir)
    if not db_path.exists():
        return None
    from tickflow.persistence import SqliteBackend

    backend = SqliteBackend(db_path)
    try:
        ticks = backend.list_snapshots(module_id)
        if not ticks:
            raise KeyError(f"无可恢复快照: {module_id}（运行未产生任何 tick 快照）")
        target = max(ticks) if tick is None else tick
        if target not in ticks:
            raise KeyError(f"快照 tick {target} 不存在（可用: {sorted(ticks)}）")
        snap = backend.load_snapshot(module_id, target)
        if snap is None:
            raise KeyError(f"快照 tick {target} 读取失败（数据损坏？）")
        latest = backend.latest_firings(module_id)
        outputs = {d["node"]: d.get("output") for d in latest if d.get("node")}
    finally:
        backend.close()
    out: dict[str, Any] = {
        "tick": snap.get("tick", target),
        "status": snap.get("status", "?"),
        "fireable": list(snap.get("fireable") or []),
        "fired": list(snap.get("fired") or []),
        "outputs": outputs,
    }
    if snap.get("cancel_reason"):
        out["cancel_reason"] = snap["cancel_reason"]
    return out
```

`__init__.py` 导入列表与 `__all__` 增加 `load_snapshot_summary`。

- [ ] **Step 4: CLI `_cmd_snapshot` 文本模式迁移**

`_cmd_snapshot` 中"文本摘要"分支（`--json`/`--out` 全量导出分支保留直读 backend——那是 restore 素材不是摘要）改为：

```python
def _cmd_snapshot(args: argparse.Namespace) -> int:
    """检视/导出指定 tick 的运行时快照（摘要走共享层 load_snapshot_summary）。"""
    run_id = args.run_id or _latest_run_id()
    if run_id is None:
        print("无运行记录（先执行 specmodule run）", file=sys.stderr)
        return 1
    if args.json or args.out:
        # 完整快照 JSON（runner.restore() 输入）：直读 backend
        db_path = _persist_dir(run_id)
        if not db_path.exists():
            print(f"无运行记录: {run_id}（先执行 specmodule run）", file=sys.stderr)
            return 1
        backend = SqliteBackend(db_path)
        try:
            ticks = backend.list_snapshots(run_id)
            if not ticks:
                print(f"无可恢复快照: {run_id}（运行未产生任何 tick 快照）",
                      file=sys.stderr)
                return 1
            tick = args.tick if args.tick is not None else max(ticks)
            if tick not in ticks:
                print(f"快照 tick {tick} 不存在（可用: {ticks or '无'}）",
                      file=sys.stderr)
                return 1
            snap = backend.load_snapshot(run_id, tick)
            if snap is None:
                print(f"快照 tick {tick} 读取失败（数据损坏？）", file=sys.stderr)
                return 1
            text = json.dumps(snap, ensure_ascii=False, indent=2)
            if args.json:
                print(text)
            if args.out:
                Path(args.out).write_text(text, encoding="utf-8")
                print(f"快照已导出: {args.out}（{len(text)} 字节）")
            return 0
    # 文本摘要：共享层数据 + 本命令渲染
    try:
        s = load_snapshot_summary(run_id, tick=args.tick)
    except KeyError as e:
        print(f"错误: {e}", file=sys.stderr)
        return 1
    if s is None:
        print(f"无运行记录: {run_id}（先执行 specmodule run）", file=sys.stderr)
        return 1
    print(f"快照 (run_id={run_id}):")
    print(f"  tick: {s['tick']}")
    print(f"  status: {s['status']}")
    if s.get("cancel_reason"):
        print(f"  cancel_reason: {s['cancel_reason']}")
    if s.get("fireable"):
        print(f"  fireable: {', '.join(s['fireable'])}")
    if s["fired"]:
        print(f"  fired: {', '.join(s['fired'])}")
    if s["outputs"]:
        print("  各节点最新输出:")
        for node, out in s["outputs"].items():
            print(f"    {node}: {_preview(out)}")
    return 0
```

`cli.py` 的 query import 块补 `load_snapshot_summary`。

- [ ] **Step 5: 跑测试 + 回归**

Run: `python -m pytest module_harness/tests/test_query.py module_harness/tests/test_cli.py -q`
Expected: 全 PASS。

- [ ] **Step 6: 提交（库仓库）**

```bash
git add module_harness/query.py module_harness/__init__.py module_harness/cli.py module_harness/tests/test_query.py && git commit -m "feat: query.load_snapshot_summary 快照摘要——CLI snapshot 文本模式迁移消费（U3）"
```

---

### Task 4: U4 — `Module.resume(rollback_to=None)` + CLI resume 缺省收编

**Files:**
- Modify: `C:/Users/xingy/Desktop/开发/SpecModule/module_harness/module.py`（`resume`，383 行附近）
- Modify: `C:/Users/xingy/Desktop/开发/SpecModule/module_harness/cli.py`（`_run_resume_cmd`，475-496 行附近）
- Test: `C:/Users/xingy/Desktop/开发/SpecModule/module_harness/tests/test_checkpoint.py`

- [ ] **Step 1: 写失败测试**

`test_checkpoint.py` **文件末尾**追加独立测试类（`_chain_tasklist`/`_script_reg` 为模块级 helper，新类可直接用；顶部确认 `import asyncio` 已有）：

```python
class TestResumeDefaultTarget:
    @pytest.mark.asyncio
    async def test_resume_default_target_is_latest(self, mock_llm, tmp_path, monkeypatch):
        """rollback_to 缺省 = 最新 tick 快照（截断续跑语义）。"""
        monkeypatch.chdir(tmp_path)
        mod = Module(spec={"x": 1}, tasklist=_chain_tasklist(), llm_client=mock_llm,
                     review_harness=None, module_id="mod_latest",
                     registry=_script_reg(mock_llm))
        await mod.run(max_ticks=1)          # 截断：A 已跑（tick 1 快照），B/C 未跑
        mod.close()
        mod2 = Module(spec={"x": 1}, tasklist=_chain_tasklist(), llm_client=mock_llm,
                      review_harness=None, module_id="mod_latest",
                      registry=_script_reg(mock_llm))
        try:
            await mod2.resume(max_ticks=10)  # rollback_to 缺省 → tick 1
        finally:
            mod2.close()
        from tickflow.persistence import SqliteBackend
        backend = SqliteBackend(tmp_path / ".specmodule" / "runs" / "mod_latest" / "run.sqlite")
        try:
            ticks = backend.list_snapshots("mod_latest")
        finally:
            backend.close()
        assert max(ticks) >= 3              # A→B→C 全部跑完

    def test_resume_none_without_snapshots_raises(self, mock_llm, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        run_dir = tmp_path / ".specmodule" / "runs" / "mod_empty"
        run_dir.mkdir(parents=True)
        from tickflow.persistence import SqliteBackend
        SqliteBackend(run_dir / "run.sqlite").close()   # 空库（无快照）
        mod = Module(spec={"x": 1}, tasklist=_chain_tasklist(), llm_client=mock_llm,
                     review_harness=None, module_id="mod_empty",
                     registry=_script_reg(mock_llm))
        try:
            with pytest.raises(KeyError, match="无可恢复快照"):
                asyncio.run(mod.resume())
        finally:
            mod.close()
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest module_harness/tests/test_checkpoint.py -k resume_default -q` 与 `-k resume_none_without`
Expected: FAIL（`resume() missing 1 required positional argument: 'rollback_to'`）。

- [ ] **Step 3: 实现**

`module.py` 的 `resume` 签名与解析段改为：

```python
    async def resume(self, rollback_to: int | str | None = None, max_ticks: int = 100):
        """跨进程续跑：从 tick 号/手动检查点恢复 + 用当前 spec/tasklist 重建未执行部分。

        rollback_to=None → 最新 tick 快照（"从中断处续跑"缺省）。流程：回退目标
        解析（tick 号 → snapshots 表；manual:xxx → checkpoints 表；None →
        max(ticks)）→ 新图全量重建 → 兼容性校验（硬错误拒绝）→ restore →
        归档新输入 → 续跑。要求 persist=True；max_ticks 是绝对 tick 上限。
        """
        if not self.persist:
            raise RuntimeError(
                "resume 需要 persist=True（快照依赖 SQLite backend）"
            )

        # 1. 回退目标解析 + 已执行节点（同一连接，避免多次打开 run.sqlite）
        backend = SqliteBackend(_persist_dir(self.module_id, self._base_dir))
        try:
            if rollback_to is None:
                ticks = backend.list_snapshots(self.module_id)
                if not ticks:
                    raise KeyError(
                        f"无可恢复快照: {self.module_id}（运行未产生任何 tick 快照）"
                    )
                rollback_to = max(ticks)
            snap = self._resolve_target(backend, self.module_id, rollback_to)
```

（其后原有代码不动：KeyError 可用清单分支保留——显式目标不存在时仍生效。）

- [ ] **Step 4: CLI 缺省路径收编**

`_run_resume_cmd` 中"回退目标：显式直传；缺省 = 最新 tick 快照"块（476-496 行）替换为：

```python
        # 回退目标：显式直传；resume 缺省（None）由库解析为最新 tick 快照
        rollback_to = args.rollback
        if rollback_to is None and require_target:
            print(
                "rollback 需要显式回退目标——可用: specmodule checkpoints --run-id "
                f"{module_id} 查看全部回退点（resume <目标> 亦可，缺省续最新）",
                file=sys.stderr,
            )
            return 1
```

（`asyncio.run(mod.resume(rollback_to=rollback_to, ...))` 调用行不变。）

- [ ] **Step 5: 跑测试 + 回归**

Run: `python -m pytest module_harness/tests/test_checkpoint.py module_harness/tests/test_cli.py -q`
Expected: 全 PASS（CLI resume 缺省行为不变）。

- [ ] **Step 6: 提交（库仓库）**

```bash
git add module_harness/module.py module_harness/cli.py module_harness/tests/test_checkpoint.py && git commit -m "feat: Module.resume 缺省回退目标=最新 tick 快照——CLI resume 缺省路径收编（U4）"
```

---

### Task 5: U1 — `ModuleEntry.build_module` 统一接线 + CLI run/resume entry 路径迁移

**Files:**
- Modify: `C:/Users/xingy/Desktop/开发/SpecModule/module_harness/entry.py`（`ModuleEntry` 加方法）
- Modify: `C:/Users/xingy/Desktop/开发/SpecModule/module_harness/cli.py`（`_cmd_run` 383-401 行、`_run_resume_cmd` 467-510 行的 entry 分支）
- Test: `C:/Users/xingy/Desktop/开发/SpecModule/module_harness/tests/test_entry.py`

- [ ] **Step 1: 写失败测试**

`test_entry.py` 末尾追加（顶部确认 `import asyncio`、`import pytest`、`from module_harness.entry import ModuleEntry`、`from module_harness.module import Module`；`mock_llm` 为 conftest 既有 fixture）：

```python
_TL = {
    "Tasks": {
        "A": {"type": "script", "script": "echo", "inputs": {}},
        "B": {"type": "script", "script": "echo", "inputs": {"data": "A"}},
    },
    "Flow": "[A] --> B",
}


def _entry_with_registry():
    """tutorial 式 entry：script 翻译器 + echo 节点（零 LLM 依赖）。"""
    from module_harness import HarnessRegistry
    from module_harness.events import EventBus

    def build_registry(llm_client, template_name, event_bus):
        reg = HarnessRegistry(llm_client=llm_client, event_bus=event_bus)

        @reg.script("echo")
        def echo(view):
            return {"ok": True}

        @reg.script("tl")
        def tl(view):
            return _TL

        return reg

    return ModuleEntry(
        name="bm",
        description="build_module 测试模块",
        templates={"tpl": {"name": "tpl", "description": "固定流水线",
                           "translation": {"type": "script", "script": "tl"},
                           "tasklist": _TL}},
        build_registry=build_registry,
        default_template="tpl",
        review_harness=None,
    )


class TestBuildModule:
    def test_wires_loader_registry_and_review(self, mock_llm, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        entry = _entry_with_registry()
        mod = entry.build_module({"x": 1}, template_name="tpl",
                                 llm_client=mock_llm, module_id="bm1",
                                 base_dir=tmp_path)
        try:
            assert isinstance(mod, Module)
            assert mod.template_name == "tpl"
            assert mod._loader.get("tpl") is not None
            assert mod.review_harness is None
        finally:
            mod.close()

    def test_unknown_template_raises_with_available(self, mock_llm, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        entry = _entry_with_registry()
        with pytest.raises(ValueError, match=r"未注册.*tpl"):
            entry.build_module({"x": 1}, template_name="nope",
                               llm_client=mock_llm, base_dir=tmp_path)

    def test_tasklist_normalizes_template_none(self, mock_llm, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        entry = _entry_with_registry()
        from module_harness.spec import Tasklist, TaskDefinition
        tl = Tasklist(tasks={"A": TaskDefinition(type="script", script="echo")},
                      flow="[A]")
        mod = entry.build_module({"x": 1}, template_name="tpl", tasklist=tl,
                                 llm_client=mock_llm, base_dir=tmp_path)
        try:
            assert mod.template_name is None
            assert mod.tasklist is tl
        finally:
            mod.close()

    def test_review_false_sets_none(self, mock_llm, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        entry = ModuleEntry(name="bm2", description="",
                            templates={}, review_harness="spec_tasklist_review")
        mod = entry.build_module({"x": 1}, tasklist=Tasklist(
            tasks={"A": TaskDefinition(type="script", script="echo")}, flow="[A]"),
            llm_client=mock_llm, review=False, base_dir=tmp_path)
        try:
            assert mod.review_harness is None
        finally:
            mod.close()

    def test_end_to_end_run(self, mock_llm, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        entry = _entry_with_registry()
        mod = entry.build_module({"x": 1}, llm_client=mock_llm,
                                 module_id="bm3", base_dir=tmp_path)
        try:
            firings = asyncio.run(mod.run(max_ticks=10))
            assert {f.node for f in firings} == {"A", "B"}
        finally:
            mod.close()
```

（若 `_entry_with_registry` 里 script 翻译器的 view 访问形态报错——返回值需要 `{"Tasks":…}` 而非 Tasklist 对象——按 `translator.py` 的 script 翻译器契约修正返回形态；tutorial `tl_summarize` 直接返回 TASKLIST dict 是已验证先例。）

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest module_harness/tests/test_entry.py::TestBuildModule -q`
Expected: FAIL（`ModuleEntry` 无 `build_module`）。

- [ ] **Step 3: 实现 `build_module`**

`entry.py` 顶部 import 增加：

```python
from pathlib import Path
from .spec import Tasklist
from .translator import TemplateLoader
from .module import Module
```

（`Path`/`Any`/`EventBus`/`HarnessRegistry` 已有；确认无循环导入——`module.py` 不 import `entry.py`。）`ModuleEntry` 类内、`__post_init__` 之后追加：

```python
    def build_module(
        self,
        spec: dict[str, Any],
        *,
        template_name: str | None = None,
        tasklist: Tasklist | None = None,
        llm_client: Any,
        module_id: str | None = None,
        base_dir: Path | None = None,
        event_bus: EventBus | None = None,
        hooks: dict | None = None,
        review: bool = True,
    ) -> Module:
        """统一接线：entry 数据 → Module（CLI/MCP 共用，消除接线重复）。

        template/tasklist 二选一（Module 不变量）；tasklist 给出时
        template_name 归一化为 None（与 CLI 语义一致）；template_name 未
        注册 → ValueError 携带可用清单。review=False → review_harness=None
        （存档续跑等无需重审场景）；缺省用 entry.review_harness。
        """
        if tasklist is not None:
            template_name = None
        elif template_name is not None and template_name not in self.templates:
            raise ValueError(
                f"模板 '{template_name}' 未注册——可用: {', '.join(sorted(self.templates))}"
            )
        if event_bus is None:
            event_bus = EventBus()
        if self.build_registry is not None:
            registry = self.build_registry(llm_client, template_name, event_bus)
        else:
            registry = HarnessRegistry(llm_client=llm_client, event_bus=event_bus)
        loader = TemplateLoader()
        for name, data in self.templates.items():
            loader.register(name, data)
        return Module(
            spec=spec,
            template_name=template_name,
            tasklist=tasklist,
            llm_client=llm_client,
            event_bus=event_bus,
            template_loader=loader,
            module_id=module_id,
            base_dir=base_dir,
            registry=registry,
            review_harness=self.review_harness if review else None,
            modules=self.submodules,
            hooks=hooks,
        )
```

- [ ] **Step 4: CLI `_cmd_run` entry 分支迁移**

`_cmd_run` 的 entry 分支（383-401 行 `entry = res.entry` 起）替换为（模板存在性检查 358-361 行与 loader 注册 362-364 行删除——收编进 build_module；`event_bus = EventBus()` 行保留给 packed 分支）：

```python
        else:
            entry = res.entry
            mod = entry.build_module(
                spec,
                template_name=None if args.tasklist else template_name,
                tasklist=_load_tasklist(args.tasklist) if args.tasklist else None,
                llm_client=llm_client,
                module_id=args.run_id or args.module,
                hooks=display.hooks(),
            )
            asyncio.run(mod.run(max_ticks=args.max_ticks))
            run_id = mod.module_id
```

- [ ] **Step 5: CLI `_run_resume_cmd` entry 分支迁移**

`_run_resume_cmd` 的 registry/tasklist/modules 接线块（467-474 行 else 分支内）与 `Module(...)` 构造（498-510 行）合并为（packed 分支 460-466 行不动）：

```python
        display = RunDisplay(args.verbose)
        if res.submodule is not None:
            # packed 形态：与 run 相同的 SubModule 内部接线（固定 tasklist）
            registry = res.submodule._build_registry(
                False, llm_client=llm_client, event_bus=event_bus
            )
            tasklist = res.submodule.tasklist
            modules = res.submodule.modules
            mod = Module(
                spec=spec,
                template_name=template_name,
                tasklist=tasklist,
                llm_client=llm_client,
                event_bus=event_bus,
                template_loader=loader,
                module_id=module_id,
                registry=registry,
                review_harness=None,
                modules=modules,
                hooks=display.hooks(),
            )
        else:
            mod = res.entry.build_module(
                spec,
                template_name=None if tasklist is not None else template_name,
                tasklist=tasklist,
                llm_client=llm_client,
                module_id=module_id,
                hooks=display.hooks(),
            )
```

（保留其上 `_resolve_spec`/模板检查/`loader = TemplateLoader()` 注册段中 packed 分支仍需要的部分：`loader` 与 `event_bus` 仅 packed 路径继续使用；entry 分支的模板存在性检查 452-455 行删除——build_module 权威校验。）

- [ ] **Step 6: 跑测试 + 全量回归**

Run: `python -m pytest module_harness/tests/ -q -m "not smoke"`
Expected: 全 PASS（CLI run/resume 行为不变；如个别用例断言旧错误输出顺序，核对后按新行为更新断言并说明）。

- [ ] **Step 7: 提交（库仓库）**

```bash
git add module_harness/entry.py module_harness/cli.py module_harness/tests/test_entry.py && git commit -m "feat: ModuleEntry.build_module 统一接线——CLI run/resume entry 路径迁移消费（U1）"
```

---

### Task 6: 上游 api.md 补录 + 库基线确认

**Files:**
- Modify: `C:/Users/xingy/Desktop/开发/SpecModule/docs/references/api.md`

- [ ] **Step 1: 补录 API**

`api.md` 的 `## module_harness.query —— 运行产物查询（只读）` 小节标题改为
`## module_harness.query —— 运行产物查询与跨进程控制`，函数表追加四行：

| 函数 | 签名 | 行为 |
|------|------|------|
| `build_checkpoints` | `(module_id: str, base_dir: Path \| None = None) -> CheckpointList \| None` | 列出全部回退点（tick 快照 + manual 检查点）；`checkpoints_to_dict` 出 `{module_id, checkpoints: [{target, tick, kind, fired, label}]}`，`target` 即 resume 目标 |
| `create_checkpoint` | `(module_id: str, label: str, *, tick: int \| None = None, base_dir: Path \| None = None) -> dict` | 给 tick 快照（缺省最新）命名——复制进 checkpoints 表，覆盖同名；返回 `{label, tick, overwritten}`；无运行/无快照/tick 不存在 → `KeyError` 带可用清单 |
| `load_snapshot_summary` | `(module_id: str, *, tick: int \| None = None, base_dir: Path \| None = None) -> dict \| None` | tick 快照摘要 `{tick, status, fireable, fired, outputs}`（outputs=各节点最新值，时点输出用 review(tick=N)）；db 缺失 → `None`；无快照/tick 不存在 → `KeyError` |
| `run_db_path` | `(module_id: str, base_dir: Path \| None = None) -> Path` | run.sqlite 路径规则单一来源（`<base>/.specmodule/runs/<id>/run.sqlite`）；`base_dir` 缺省 = cwd（服务器进程 cwd ≠ agent cwd，消费方宜显式传） |

`## module_harness.entry —— 入口声明` 的符号表追加一行：

| 符号 | 形态 | 说明 |
|------|------|------|
| `ModuleEntry.build_module` | 方法 | 统一接线 `(spec, *, template_name, tasklist, llm_client, module_id, base_dir, event_bus, hooks, review=True) -> Module`：loader 注册 + registry 构建 + Module 构造一步到位（CLI/MCP 共用，消除接线重复）；tasklist 给出时 template 归一 None；模板未注册 → `ValueError` 带可用清单；`review=False` → `review_harness=None`（存档续跑免重审） |

`## Module 运行（module_harness.Module）` 小节执行段之后补：

```
续跑：`await module.resume(rollback_to=None, max_ticks=100)` —— `rollback_to` 为 tick 号 /
`"manual:<label>"` / `None`（缺省 = 最新 tick 快照）；目标不存在 → `KeyError` 带可用清单；
兼容性硬错误 → `ResumeError`；`max_ticks` 为绝对 tick 上限（restore 于 tick 95 则默认只剩 5）。
```

- [ ] **Step 2: 库基线全绿**

Run: `cd "C:/Users/xingy/Desktop/开发/SpecModule" && python -m pytest module_harness/tests/ -q -m "not smoke"`
Expected: 全 PASS。

- [ ] **Step 3: 提交（库仓库，独立 docs 提交）**

```bash
git add docs/references/api.md && git commit -m "docs: api.md 补录控制面共享层——build_module/create_checkpoint/load_snapshot_summary/run_db_path/resume 缺省"
```

- [ ] **Step 4: 记录库仓库提交号**

Run: `git log --oneline -6`
记下 U1-U5 与 docs 共 5 个提交的哈希（Task 14 回填设计文档变更日志用）。

---

## MCP 部分（本仓库）

### Task 7: RunManager 扩展 — `submit_continue` + 取消注册表

**Files:**
- Modify: `C:/Users/xingy/Desktop/开发/SpecModule_mcp/specmodule_mcp/runner.py`
- Test: `C:/Users/xingy/Desktop/开发/SpecModule_mcp/tests/test_runner.py`

- [ ] **Step 1: 写失败测试**

`test_runner.py` 末尾追加（顶部确认 `import asyncio`、`import threading` 已有）：

```python
class TestSubmitContinue:
    def test_unknown_id_accepted(self):
        m = RunManager()
        res = m.submit_continue("rc_1", _fast_factory())
        assert res == {"run_id": "rc_1", "accepted": True}
        m._threads["rc_1"].join(timeout=5)

    def test_running_rejected(self):
        m = RunManager()
        m.submit("rc_2", _slow_factory())
        assert m.submit_continue("rc_2", _slow_factory()) == {
            "error": "already running: rc_2"}
        m.cancel("rc_2")
        m._threads["rc_2"].join(timeout=10)

    def test_done_can_continue(self):
        m = RunManager()
        m.submit("rc_3", _fast_factory())
        m._threads["rc_3"].join(timeout=5)
        res = m.submit_continue("rc_3", _fast_factory())
        assert res["accepted"] is True
        m._threads["rc_3"].join(timeout=5)
        assert m._states["rc_3"] == "done"


class TestCancel:
    def test_cancel_running_task(self):
        m = RunManager()
        m.submit("rc_4", _slow_factory())
        res = m.cancel("rc_4")
        assert res["cancelling"] is True
        assert res["note"]
        m._threads["rc_4"].join(timeout=10)
        assert not m._threads["rc_4"].is_alive()
        assert m.error("rc_4") == "cancelled（用户请求）"

    def test_cancel_unknown(self):
        m = RunManager()
        assert m.cancel("nope") == {"error": "cancel 仅支持本服务器启动的运行: nope"}

    def test_cancel_after_done(self):
        m = RunManager()
        m.submit("rc_5", _fast_factory())
        m._threads["rc_5"].join(timeout=5)
        assert m.cancel("rc_5") == {"error": "not running: rc_5（已结束）"}
```

文件内 helper（若 `test_runner.py` 已有同类工厂则复用其名；追加在 import 之后、测试类之前）：

```python
async def _fast_factory():
    await asyncio.sleep(0)


async def _slow_factory():
    await asyncio.sleep(30)
```

- [ ] **Step 2: 跑测试确认失败**

Run: `cd "C:/Users/xingy/Desktop/开发/SpecModule_mcp" && python -m pytest tests/test_runner.py -q`
Expected: FAIL（`RunManager` 无 `submit_continue`/`cancel`）。

- [ ] **Step 3: 实现**

`runner.py` 全量替换为：

```python
"""后台运行管理：run_id → 工作线程注册表（单写者，线程隔离执行）。"""

from __future__ import annotations

import asyncio
import logging
import threading
from typing import Any, Awaitable, Callable

log = logging.getLogger(__name__)

_RUNNING = "running"
_DONE = "done"


async def _registered_factory(
    run_id: str,
    factory: Callable[[], Awaitable[None]],
    manager: "RunManager",
) -> None:
    """登记本任务/事件循环到取消注册表（cancel 经 call_soon_threadsafe 派发）。"""
    manager._register_active(run_id, asyncio.current_task(),
                             asyncio.get_running_loop())
    try:
        await factory()
    finally:
        manager._unregister_active(run_id)


def _run_in_thread(
    run_id: str,
    factory: Callable[[], Awaitable[None]],
    errors: dict[str, str],
    states: dict[str, str],
    manager: "RunManager",
) -> None:
    """线程入口：独立事件循环执行运行（库 CLI 同款 asyncio.run 语义）。

    为什么必须线程隔离（Windows + mcp SDK 1.29 实测）：事件循环内同步
    subprocess（command 节点渲染等）会饿死 stdio writer，导致工具响应
    永久丢失；线程内子循环执行后，服务器循环永不被阻塞。daemon 线程：
    服务器进程退出即随进程终止（运行中断，status.json 停在 running，
    由 status.stale 兜底提示）。
    """
    try:
        asyncio.run(_registered_factory(run_id, factory, manager))
    except asyncio.CancelledError:
        pass
    except Exception as e:
        errors[run_id] = f"{type(e).__name__}: {e}"
        log.exception("run %s 失败", run_id)
    finally:
        states[run_id] = _DONE


class RunManager:
    """run/resume 工具的后台执行器。

    submit 同步校验后启动工作线程并立刻返回 run_id；线程内异常捕获进
    error 表。状态唯一来源是磁盘（run.sqlite + status.json）——线程不保存结果。
    run_id 一次性（submit）：服务器生命周期内同 run_id 不可重跑；resume 例外
    （submit_continue）：允许复用已完成的 run_id（同一 run.sqlite 续跑）。
    """

    def __init__(self) -> None:
        self._threads: dict[str, threading.Thread] = {}
        self._states: dict[str, str] = {}
        self._errors: dict[str, str] = {}
        self._active: dict[str, tuple[asyncio.Task, asyncio.AbstractEventLoop]] = {}

    def _launch(self, run_id: str,
                factory: Callable[[], Awaitable[None]]) -> dict[str, Any]:
        thread = threading.Thread(
            target=_run_in_thread,
            args=(run_id, factory, self._errors, self._states, self),
            name=f"specmodule-run-{run_id}",
            daemon=True,
        )
        self._threads[run_id] = thread
        self._states[run_id] = _RUNNING
        thread.start()
        return {"run_id": run_id, "accepted": True}

    def submit(
        self, run_id: str, factory: Callable[[], Awaitable[None]]
    ) -> dict[str, Any]:
        """提交后台运行（一次性 run_id）。运行中/已用过 → error。"""
        state = self._states.get(run_id)
        if state == _RUNNING:
            return {"error": f"already running: {run_id}"}
        if state == _DONE:
            return {"error": f"already completed: {run_id}"}
        return self._launch(run_id, factory)

    def submit_continue(
        self, run_id: str, factory: Callable[[], Awaitable[None]]
    ) -> dict[str, Any]:
        """续跑提交（resume 专用）：DONE/未知 run_id 可复用，RUNNING 拒绝。

        未知 = 服务器重启后磁盘上已有 run（前置存在性检查在 resume_tool）。
        """
        state = self._states.get(run_id)
        if state == _RUNNING:
            return {"error": f"already running: {run_id}"}
        return self._launch(run_id, factory)

    def cancel(self, run_id: str) -> dict[str, Any]:
        """任务级取消（Ctrl+C 同语义）：当前 await 点中断，phase → cancelled。

        error 注记让 status 立即可见——防早期阶段（translating 等）取消后
        phase 停中间态而 stale 只盯 running 的盲区。仅支持本服务器启动的运行。
        """
        active = self._active.get(run_id)
        if active is None:
            if self._states.get(run_id) == _DONE:
                return {"error": f"not running: {run_id}（已结束）"}
            return {"error": f"cancel 仅支持本服务器启动的运行: {run_id}"}
        task, loop = active
        self._errors[run_id] = "cancelled（用户请求）"
        try:
            loop.call_soon_threadsafe(task.cancel)
        except RuntimeError:
            return {"error": f"not running: {run_id}（已结束）"}
        return {
            "run_id": run_id,
            "cancelling": True,
            "note": "当前 tick 的 await 点中断（LLM 调用最长 ~60s）；"
                    "status.phase 将转为 cancelled",
        }

    def error(self, run_id: str) -> str | None:
        """运行异常信息（线程内捕获后记录）。"""
        return self._errors.get(run_id)

    def _register_active(self, run_id: str, task: asyncio.Task,
                         loop: asyncio.AbstractEventLoop) -> None:
        self._active[run_id] = (task, loop)

    def _unregister_active(self, run_id: str) -> None:
        self._active.pop(run_id, None)
```

- [ ] **Step 4: 跑测试确认通过 + 回归**

Run: `python -m pytest tests/test_runner.py tests/test_tools_run_status.py -q`
Expected: 全 PASS（既有 run/status 行为不变）。

- [ ] **Step 5: 提交**

```bash
git add specmodule_mcp/runner.py tests/test_runner.py && git commit -m "feat: RunManager 扩展——submit_continue 复用已完成 run_id + cancel 任务级取消注册表"
```

---

### Task 8: tools.py 重构 — `_resolve_inputs` 提取 + `_execute_run` 走 `build_module`

**Files:**
- Modify: `C:/Users/xingy/Desktop/开发/SpecModule_mcp/specmodule_mcp/tools.py`（`run_tool` 83-162 行）
- Test: `C:/Users/xingy/Desktop/开发/SpecModule_mcp/tests/test_tools_run_status.py`（回归，不新增）

- [ ] **Step 1: 提取 `_resolve_inputs` 并重写 `run_tool`/`_execute_run`**

`tools.py` 中 `run_tool` 与 `_execute_run` 替换为（`_parse_json_arg`/`_resolve_entry`/`_build_llm_client` 不动；顶部 import 删除 `HarnessRegistry`、`EventBus`、`TemplateLoader`——接线已收编进 build_module）：

```python
def _resolve_inputs(
    entry: Any,
    spec: dict[str, Any] | str | None,
    template: str | None,
    tasklist: dict[str, Any] | str | None,
) -> tuple[dict[str, Any], str | None, Tasklist | None]:
    """run/resume 共用输入解析（传输级 fast-fail）：spec 归一/缺省 +
    template·tasklist 二选一。返回 (spec_data, template_name, tasklist_obj)。

    权威校验在 entry.build_module（统一 API 原则）；此处同步报错避免
    agent 盲轮询后台异常，错误文案与 build_module 一致。
    """
    if template is not None and tasklist is not None:
        raise ValueError("template 与 tasklist 互斥——只能二选一")
    spec_data = _parse_json_arg(spec, "spec")
    if spec_data is None:
        spec_data = entry.default_spec
    if spec_data is None:
        raise ValueError("缺少 spec——请传 spec 或配置 default_spec")
    template_name = template or entry.default_template
    tasklist_obj = None
    if tasklist is not None:
        tasklist_obj = Tasklist.from_json(_parse_json_arg(tasklist, "tasklist"))
        template_name = None
    elif template_name is None:
        raise ValueError("缺少 template 或 tasklist——请至少传一个")
    elif template_name not in entry.templates:
        raise ValueError(
            f"模板 '{template_name}' 未注册——可用: {', '.join(sorted(entry.templates))}"
        )
    return spec_data, template_name, tasklist_obj


def run_tool(
    manager: RunManager,
    cfg: ServerConfig,
    module: str,
    spec: dict[str, Any] | str | None = None,
    template: str | None = None,
    tasklist: dict[str, Any] | str | None = None,
    max_ticks: int = 100,
    run_id: str | None = None,
    mock: bool = False,
) -> dict[str, Any]:
    """异步发起运行：同步校验通过 → 后台 task → 立刻返回 run_id。"""
    try:
        entry = _resolve_entry(module)
        spec_data, template_name, tasklist_obj = _resolve_inputs(
            entry, spec, template, tasklist)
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
    """后台执行：统一接线走 entry.build_module + base_dir 落盘。"""
    mod = entry.build_module(
        spec_data, template_name=template_name, tasklist=tasklist_obj,
        llm_client=llm_client, module_id=rid, base_dir=cfg.base_dir,
    )
    try:
        await mod.run(max_ticks=max_ticks)
    finally:
        mod.close()
```

（import 区相应变化：删 `from module_harness.events import EventBus`、`from module_harness.translator import TemplateLoader`、`from module_harness import HarnessRegistry, Module, discover_modules` 中的 `HarnessRegistry`/`Module`（`discover_modules` 保留——`_resolve_entry` 用）；`Tasklist` 保留。）

- [ ] **Step 2: 跑回归**

Run: `python -m pytest tests/ -q`
Expected: 33+ 全 PASS（错误文案逐字保持：互斥/缺少 spec/模板未注册/缺少 template）。

- [ ] **Step 3: 提交**

```bash
git add specmodule_mcp/tools.py && git commit -m "refactor: run 接线收编至 entry.build_module——消除与 CLI 的重复构建（统一 API 原则）"
```

---

### Task 9: `checkpoints` / `checkpoint` 工具

**Files:**
- Modify: `C:/Users/xingy/Desktop/开发/SpecModule_mcp/specmodule_mcp/tools.py`
- Test: `C:/Users/xingy/Desktop/开发/SpecModule_mcp/tests/test_tools_control.py`（新建）

- [ ] **Step 1: 写失败测试**

新建 `tests/test_tools_control.py`：

```python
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
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest tests/test_tools_control.py -q`
Expected: FAIL（`tools` 无 `checkpoints_tool`/`checkpoint_tool`）。

- [ ] **Step 3: 实现两个处理器**

`tools.py` 顶部 import 的 query 块改为：

```python
from module_harness.query import (
    build_checkpoints,
    build_timeline,
    checkpoints_to_dict,
    create_checkpoint,
    filter_failed,
    filter_node,
    filter_tick,
    load_snapshot_summary,
    query_value,
    run_db_path,
    timeline_to_dict,
)
```

文件末尾追加：

```python
def checkpoints_tool(cfg: ServerConfig, run_id: str) -> dict[str, Any]:
    """列出可用回退点（tick 快照 + manual 检查点）——resume 目标清单。"""
    cl = build_checkpoints(run_id, base_dir=cfg.base_dir)
    if cl is None:
        return {"error": f"no checkpoints: {run_id}（运行未落盘——先 run）"}
    return checkpoints_to_dict(cl)


def checkpoint_tool(
    cfg: ServerConfig, run_id: str, label: str, tick: int | None = None
) -> dict[str, Any]:
    """给 tick 快照（缺省最新）起命名检查点（manual 永久保留，覆盖同名）。"""
    try:
        res = create_checkpoint(run_id, label, tick=tick, base_dir=cfg.base_dir)
    except KeyError as e:
        return {"error": f"KeyError: {e}"}
    out = {"run_id": run_id, **res}
    out["hint"] = (f"resume(run_id='{run_id}', module=<模块名>, "
                   f"target='{res['label']}') 可回退到该点")
    return out
```

- [ ] **Step 4: 跑测试确认通过**

Run: `python -m pytest tests/test_tools_control.py -q`
Expected: PASS。

- [ ] **Step 5: 提交**

```bash
git add specmodule_mcp/tools.py tests/test_tools_control.py && git commit -m "feat: checkpoints/checkpoint 工具——共享层 1:1 薄映射"
```

---

### Task 10: `resume` 工具

**Files:**
- Modify: `C:/Users/xingy/Desktop/开发/SpecModule_mcp/specmodule_mcp/tools.py`
- Test: `C:/Users/xingy/Desktop/开发/SpecModule_mcp/tests/test_tools_control.py`

- [ ] **Step 1: 写失败测试**

`test_tools_control.py` 追加：

```python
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
        await _wait_phase_done(m, cfg, "ctl_r2")   # 先跑完（A@1, B@2）
        tools.checkpoint_tool(cfg, "ctl_r2", "back1", tick=1)
        res = tools.resume_tool(m, cfg, run_id="ctl_r2", module="summarizer",
                                target="manual:back1", mock=True)
        assert res["accepted"] is True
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
```

并补 helper（放在 `_wait_phase` 后）：

```python
async def _wait_phase_done(m, cfg, run_id):
    st = await _wait_phase(m, cfg, run_id, ("done", "aborted"))
    assert st["phase"] == "done", st
    return st
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest tests/test_tools_control.py::TestResume -q`
Expected: FAIL（无 `resume_tool`）。

- [ ] **Step 3: 实现**

`tools.py` 顶部 import 增加（checkpoint 模块）：

```python
from module_harness.checkpoint import ModuleInputStore, tasklist_from_dict
```

追加处理器与后台执行体：

```python
def resume_tool(
    manager: RunManager,
    cfg: ServerConfig,
    run_id: str,
    module: str,
    target: str | int | None = None,
    max_ticks: int = 100,
    spec: dict[str, Any] | str | None = None,
    template: str | None = None,
    tasklist: dict[str, Any] | str | None = None,
    mock: bool = False,
) -> dict[str, Any]:
    """续跑/回退重跑：秒回 run_id，后台执行。

    target 缺省续最新 tick；传 tick 号或 manual:<label> 回退重跑（无效目标
    同步报错带可用清单）。spec/template/tasklist 全缺省时用 module_inputs
    存档（确定性续跑，不重翻译、免重审）；显式传入则覆盖（重走翻译 +
    兼容校验）。module 必传——接线需要 registry，磁盘不存模块名。
    """
    if not run_db_path(run_id, base_dir=cfg.base_dir).exists():
        return {"error": f"run not found: {run_id}（先 run）"}
    cl = build_checkpoints(run_id, base_dir=cfg.base_dir)
    targets = [e.target for e in cl.entries] if cl is not None else []
    if not targets:
        return {"error": f"无可恢复快照: {run_id}（运行未产生任何 tick 快照）"}
    if target is not None:
        target = str(target)
        if target not in targets:
            return {"error": f"KeyError: 回退目标 {target!r} 不存在",
                    "available": targets}
    review = True   # 显式 tasklist 照常审；模板路径 Module 本就不审
    try:
        entry = _resolve_entry(module)
        if spec is None and template is None and tasklist is None:
            store = ModuleInputStore(run_id, base_dir=cfg.base_dir)
            try:
                inputs = store.load_module_inputs()
            finally:
                store.close()
            if inputs is None:
                return {"error": "无输入存档——请显式传 spec（可选 template/tasklist）"}
            spec_data = inputs["spec"]
            tasklist_obj = tasklist_from_dict(inputs["tasklist"])
            template_name = None
            review = False   # 存档续跑：翻译产物已验证过，跳过重审
        else:
            spec_data, template_name, tasklist_obj = _resolve_inputs(
                entry, spec, template, tasklist)
        llm_client = _build_llm_client(mock)
    except ValueError as e:
        return {"error": f"ValueError: {e}"}
    return manager.submit_continue(run_id, lambda: _execute_resume(
        cfg, entry, spec_data, template_name, tasklist_obj, target,
        max_ticks, llm_client, run_id, review,
    ))


async def _execute_resume(
    cfg: ServerConfig,
    entry: Any,
    spec_data: dict[str, Any],
    template_name: str | None,
    tasklist_obj: Tasklist | None,
    target: str | None,
    max_ticks: int,
    llm_client: Any,
    rid: str,
    review: bool,
) -> None:
    """后台续跑：统一接线 build_module → Module.resume（rollback_to 直传）。"""
    mod = entry.build_module(
        spec_data, template_name=template_name, tasklist=tasklist_obj,
        llm_client=llm_client, module_id=rid, base_dir=cfg.base_dir,
        review=review,
    )
    try:
        await mod.resume(rollback_to=target, max_ticks=max_ticks)
    finally:
        mod.close()
```

- [ ] **Step 4: 跑测试确认通过**

Run: `python -m pytest tests/test_tools_control.py -q`
Expected: PASS。

- [ ] **Step 5: 提交**

```bash
git add specmodule_mcp/tools.py tests/test_tools_control.py && git commit -m "feat: resume 工具——存档缺省续跑/显式覆盖/target 快失败（合一 rollback）"
```

---

### Task 11: `snapshot` 工具

**Files:**
- Modify: `C:/Users/xingy/Desktop/开发/SpecModule_mcp/specmodule_mcp/tools.py`
- Test: `C:/Users/xingy/Desktop/开发/SpecModule_mcp/tests/test_tools_control.py`

- [ ] **Step 1: 写失败测试**

`test_tools_control.py` 追加：

```python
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
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest tests/test_tools_control.py::TestSnapshot -q`
Expected: FAIL（无 `snapshot_tool`）。

- [ ] **Step 3: 实现**

`tools.py` 追加：

```python
def snapshot_tool(
    cfg: ServerConfig,
    run_id: str,
    tick: int | None = None,
    max_chars: int = 20000,
) -> dict[str, Any]:
    """检视某 tick（缺省最新）的运行时快照摘要。"""
    try:
        s = load_snapshot_summary(run_id, tick=tick, base_dir=cfg.base_dir)
    except KeyError as e:
        return {"error": f"KeyError: {e}"}
    if s is None:
        return {"error": f"run not found: {run_id}"}
    truncated = False
    if max_chars is not None:
        for key, value in list(s["outputs"].items()):
            if value is None:
                continue
            text = json.dumps(value, ensure_ascii=False, default=str)
            if len(text) > max_chars:
                s["outputs"][key] = text[:max_chars]
                truncated = True
    out: dict[str, Any] = {"run_id": run_id, **s}
    if truncated:
        out["truncated"] = True
    return out
```

- [ ] **Step 4: 跑测试确认通过**

Run: `python -m pytest tests/test_tools_control.py -q`
Expected: PASS。

- [ ] **Step 5: 提交**

```bash
git add specmodule_mcp/tools.py tests/test_tools_control.py && git commit -m "feat: snapshot 检视工具——tick 快照摘要 + outputs 截断"
```

---

### Task 12: `cancel` 工具

**Files:**
- Modify: `C:/Users/xingy/Desktop/开发/SpecModule_mcp/specmodule_mcp/tools.py`
- Test: `C:/Users/xingy/Desktop/开发/SpecModule_mcp/tests/test_tools_control.py`

- [ ] **Step 1: 写失败测试**

`test_tools_control.py` 追加：

```python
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
        res = tools.cancel_tool(m, "ctl_c1")
        assert res["cancelling"] is True
        st = await _wait_phase(m, cfg, "ctl_c1",
                               ("cancelled", "done", "aborted"))
        assert st["phase"] == "cancelled", st
        m._threads["ctl_c1"].join(timeout=10)

    def test_unknown_run(self, cfg, modules_path):
        assert "仅支持本服务器" in tools.cancel_tool(RunManager(), "nope")["error"]
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest tests/test_tools_control.py::TestCancel -q`
Expected: FAIL（无 `cancel_tool`）。

- [ ] **Step 3: 实现**

`tools.py` 追加：

```python
def cancel_tool(manager: RunManager, run_id: str) -> dict[str, Any]:
    """取消本服务器启动的运行中 run（任务级，Ctrl+C 同语义）。"""
    return manager.cancel(run_id)
```

- [ ] **Step 4: 跑测试确认通过**

Run: `python -m pytest tests/test_tools_control.py -q`
Expected: PASS。

- [ ] **Step 5: 提交**

```bash
git add specmodule_mcp/tools.py tests/test_tools_control.py && git commit -m "feat: cancel 工具——任务级取消（RunManager 派发）"
```

---

### Task 13: server.py 注册五工具 + 协议冒烟控制链

**Files:**
- Modify: `C:/Users/xingy/Desktop/开发/SpecModule_mcp/specmodule_mcp/server.py`
- Test: `C:/Users/xingy/Desktop/开发/SpecModule_mcp/tests/test_server.py`

- [ ] **Step 1: 写失败测试**

`test_server.py` 追加：

```python
@pytest.mark.asyncio
async def test_protocol_control_chain(tmp_path):
    """控制链协议冒烟：截断 run → checkpoints → checkpoint → snapshot → resume。"""
    env = dict(os.environ)
    env["SPECMODULE_PATH"] = str(LIB_MODULES)
    env["SPECMODULE_HOME"] = str(tmp_path / "home")
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "specmodule_mcp.server",
              "--base-dir", str(tmp_path / "runs"),
              "--modules-dir", str(LIB_MODULES)],
        env=env,
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            listed = await session.list_tools()
            names = {t.name for t in listed.tools}
            assert {"run", "status", "peek", "review", "list_modules",
                    "checkpoints", "checkpoint", "resume", "snapshot",
                    "cancel"} <= names

            # 截断运行（max_ticks=1）→ tick 1 快照落盘
            res = await _call_text(session, "run", {
                "module": "summarizer", "mock": True,
                "run_id": "ctl_proto", "max_ticks": 1,
            })
            assert res["accepted"] is True
            cps = {}
            for _ in range(100):
                cps = await _call_text(session, "checkpoints",
                                       {"run_id": "ctl_proto"})
                if cps.get("checkpoints"):
                    break
                await asyncio.sleep(0.05)
            assert any(c["target"] == "1" for c in cps["checkpoints"])

            ck = await _call_text(session, "checkpoint", {
                "run_id": "ctl_proto", "label": "good",
            })
            assert ck["label"] == "manual:good"

            snap = await _call_text(session, "snapshot",
                                    {"run_id": "ctl_proto"})
            assert snap["tick"] == 1
            assert "A" in snap["fired"]

            res = await _call_text(session, "resume", {
                "run_id": "ctl_proto", "module": "summarizer", "mock": True,
            })
            assert res["accepted"] is True
            st = {}
            for _ in range(100):
                st = await _call_text(session, "status",
                                      {"run_id": "ctl_proto"})
                if st.get("phase") in ("done", "aborted"):
                    break
                await asyncio.sleep(0.05)
            assert st["phase"] == "done", st

            res = await _call_text(session, "cancel", {"run_id": "mod_nope"})
            assert "仅支持本服务器" in res["error"]
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest tests/test_server.py::test_protocol_control_chain -q`
Expected: FAIL（tools/list 缺五工具）。

- [ ] **Step 3: 注册五工具**

`server.py` 的 `build_server` docstring 改"注册十个工具"，`list_modules` 注册之后追加：

```python
    @mcp.tool()
    def checkpoints(run_id: str) -> dict[str, Any]:
        """列出可用回退点（tick 快照 + manual 检查点）——resume 目标清单。"""
        return tools.checkpoints_tool(cfg, run_id)

    @mcp.tool()
    def checkpoint(run_id: str, label: str,
                   tick: int | None = None) -> dict[str, Any]:
        """给 tick 快照（缺省最新）起命名检查点（manual 永久保留）。"""
        return tools.checkpoint_tool(cfg, run_id, label, tick)

    @mcp.tool()
    def resume(
        run_id: str,
        module: str,
        target: str | int | None = None,
        max_ticks: int = 100,
        spec: dict[str, Any] | str | None = None,
        template: str | None = None,
        tasklist: dict[str, Any] | str | None = None,
        mock: bool = False,
    ) -> dict[str, Any]:
        """续跑/回退重跑：target 缺省续最新 tick；传 tick 或 manual:<label> 回退。"""
        return tools.resume_tool(manager, cfg, run_id, module, target,
                                 max_ticks, spec, template, tasklist, mock)

    @mcp.tool()
    def snapshot(run_id: str, tick: int | None = None,
                 max_chars: int = 20000) -> dict[str, Any]:
        """检视某 tick（缺省最新）的运行时快照摘要（fireable/fired/各节点最新输出）。"""
        return tools.snapshot_tool(cfg, run_id, tick, max_chars)

    @mcp.tool()
    def cancel(run_id: str) -> dict[str, Any]:
        """取消本服务器启动的运行中 run（当前 tick 的 await 点中断）。"""
        return tools.cancel_tool(manager, run_id)
```

- [ ] **Step 4: 跑全量确认通过**

Run: `python -m pytest tests/ -q`
Expected: 全 PASS。

- [ ] **Step 5: 提交**

```bash
git add specmodule_mcp/server.py tests/test_server.py && git commit -m "feat: server 注册五控制工具 + 协议冒烟控制链（截断→命名→检视→续跑→取消错误路径）"
```

---

### Task 14: 文档同步 + 变更日志回填 + 双仓最终验证

**Files:**
- Modify: `C:/Users/xingy/Desktop/开发/SpecModule_mcp/skill.md`
- Modify: `C:/Users/xingy/Desktop/开发/SpecModule_mcp/roadmap.md`
- Modify: `C:/Users/xingy/Desktop/开发/SpecModule_mcp/AGENTS.md`
- Modify: `C:/Users/xingy/Desktop/开发/SpecModule_mcp/docs/superpowers/specs/2026-08-26-control-tools-design.md`

- [ ] **Step 1: skill.md 五工具契约**

在 `### list_modules` 小节之后、`## 标准工作流` 之前插入：

```markdown
### checkpoints —— 列出回退点

参数：`run_id`。返回 `{module_id, checkpoints: [{target, tick, kind, fired, label}]}`；
`target` 即 resume 的目标（`"<tick>"` 或 `"manual:<label>"`，原样复制使用）。运行未落盘 → error。

### checkpoint —— 命名检查点

参数：`run_id, label, tick?`（缺省最新）。给已有 tick 快照加 manual 标签（永久保留，
覆盖同名）。返回 `{run_id, label, tick, overwritten?}` + 回退 hint。纯数据操作，运行中也可执行。

### resume —— 续跑/回退重跑（合一 rollback）

参数：`run_id, module`（必传——接线需要，磁盘不存模块名）`, target?`（缺省续最新
tick；tick 号或 `manual:<label>` 回退重跑）`, max_ticks=100`（绝对 tick 上限）`,
spec?/template?/tasklist?/mock?`。全缺省输入时用上次运行的存档（翻译后的 tasklist，
确定性续跑不重翻译）；显式传参则覆盖（重走翻译 + 兼容校验）。秒回 accepted，轮询
status 看进度；无效 target 同步报错带可用清单。

### snapshot —— 检视 tick 快照

参数：`run_id, tick?`（缺省最新）`, max_chars=20000`。返回
`{run_id, tick, status, fireable, fired, outputs}`——outputs 为各节点最新值（超限截断
+ truncated 标记）；查某 tick 的时点输出用 `review(tick=N)`。

### cancel —— 取消运行

参数：`run_id`。仅支持本服务器启动的运行；当前 await 点中断（LLM 调用最长 ~60s），
phase → cancelled；`status.error` 立即出现 "cancelled（用户请求）"。
```

`## 标准工作流` 小节末尾追加一行：

```markdown
8. 截断/中断后：`checkpoints` 查回退点 → `checkpoint` 命名关键点 → `resume`（续最新或
   `target` 回退重跑）；修改 spec 重试用 resume 显式传 spec+template；失控运行 `cancel`。
```

（编号衔接既有列表——按文件实际序号续写。）

- [ ] **Step 2: roadmap.md 勾选 + cancel 行**

工具集路线图中 `- [ ] **snapshot / resume / rollback** — 快照/回退/续跑` 改为：

```markdown
- [x] **snapshot / resume / rollback** — 快照/回退/续跑（resume 合一：target 可选）
- [x] **cancel** — 取消本服务器运行中 run（任务级取消，Ctrl+C 同语义）
```

- [ ] **Step 3: AGENTS.md 现状同步**

- Project Overview：`Current state: five tools` → `Current state: ten tools`，列出 `run/status/peek/review/list_modules + checkpoints/checkpoint/resume/snapshot/cancel`；`Suite: 33 tests` → 实际数（Step 5 跑出）。
- 库接口 → 工具映射表：`run` 行的 Library call 改 `entry.build_module(...)` → `Module.run()`；`snapshot / resume / rollback` 行拆为四行（checkpoints/checkpoint/snapshot/resume 各自的库调用）；新增 cancel 行（`RunManager.cancel` → 任务级取消）。
- Key Directories：`tests/` 数量更新；`tools.py` 描述补控制面。

- [ ] **Step 4: 设计文档变更日志回填**

`docs/superpowers/specs/2026-08-26-control-tools-design.md` 的"变更日志（库仓库，实施时回填提交号）"各项填入 Task 6 Step 4 记录的库仓库提交哈希与标题。

- [ ] **Step 5: 双仓最终验证**

Run:
```bash
cd "C:/Users/xingy/Desktop/开发/SpecModule_mcp" && python -m pytest tests/ -q
cd "C:/Users/xingy/Desktop/开发/SpecModule" && python -m pytest module_harness/tests/ -q -m "not smoke"
```
Expected: 双仓全绿；记录 MCP 套件精确测试数并回填 Step 3 的 AGENTS.md。

- [ ] **Step 6: 提交**

```bash
git add skill.md roadmap.md AGENTS.md docs/superpowers/specs/2026-08-26-control-tools-design.md && git commit -m "docs: 同步十工具现状——skill 契约/roadmap 勾选/AGENTS 现状/设计文档变更日志回填"
```

---

## 计划自审记录

1. **规格覆盖**：U1（Task 5）/U2（Task 2）/U3（Task 3）/U4（Task 4）/U5（Task 1）/api.md（Task 6）；五工具（Task 9-12）；RunManager 扩展（Task 7）；接线收编修复存量违规（Task 8）；测试三块（库内/MCP 单测/协议冒烟，各任务内）；文档同步四方（Task 14）；非目标未越界（无 packed、无跨进程 cancel、无全量 JSON 导出）。规格"resume 显式路径走 run_tool 同款校验"落在 `_resolve_inputs` 提取（Task 8 Step 1）。
2. **占位符扫描**：无 TBD/TODO；所有代码步骤含完整代码；Task 5 Step 4/5 的 CLI 替换段给了精确新代码与保留边界。
3. **类型一致性**：`resume_tool(target: str | int | None)` ↔ server.py `resume(target: str | int | None)` ↔ `Module.resume(rollback_to=None)` 数字串兼容（`_resolve_target` 接受 digit-str）；`create_checkpoint`/`load_snapshot_summary` 返回 dict 键名与工具层展开一致；`RunManager._active: dict[str, tuple[Task, Loop]]` 与 `cancel` 解包一致。
