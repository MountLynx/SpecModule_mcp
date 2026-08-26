# module list 工具 + 库 API 参考文档 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 给 MCP 服务器加第五个工具 `list_modules`（查询展示定位），并在库仓库首建编程 API 参考文档（做到哪里写哪里）。

**Architecture:** 处理器与传输解耦的既有模式——`tools.py` 加无状态 `list_modules_tool()`（1:1 映射 `store.list_modules()`，零组合），`server.py` 注册为 FastMCP 工具。库仓库新建 `docs/references/api.md` 并入正式文档索引。两个仓库各自独立提交。

**Tech Stack:** Python ≥3.10 + FastMCP 1.x（mcp<2）+ specmodule 库；pytest + pytest-asyncio。

**规格：** `docs/superpowers/specs/2026-08-26-module-list-tool-design.md`（本仓库）
**关键前提（已核实）：** `specmodule` 发行版不注册 `specmodule.modules` entry points（`../SpecModule/pyproject.toml` 无此项）——测试环境 pip 来源恒为空；`discover_modules` 按 `entry.name`（非文件名）键控，fixture 中文件名与 entry.name 保持一致。

---

## File Structure

**SpecModule_mcp（本仓库）：**
- Modify: `specmodule_mcp/tools.py` — 加 `list_modules_tool()` + import 增补
- Modify: `specmodule_mcp/server.py` — 注册第五个工具
- Test: `tests/test_tools_list_modules.py` — 新建
- Modify: `tests/test_server.py` — 协议冒烟扩 list_modules
- Modify: `skill.md` — 契约节 + 计数同步
- Modify: `roadmap.md` — 勾选 module list
- Modify: `docs/superpowers/specs/2026-08-26-module-list-tool-design.md` — 追加库变更日志

**../SpecModule（库仓库，只加文档）：**
- Create: `docs/references/api.md`
- Modify: `docs/README.md` — 参考层表格加一行

---

### Task 1: `list_modules_tool()` 处理器（TDD）

**Files:**
- Test: `tests/test_tools_list_modules.py`（新建）
- Modify: `specmodule_mcp/tools.py`

- [ ] **Step 1: 写失败测试**

新建 `tests/test_tools_list_modules.py`，完整内容：

```python
"""list_modules_tool：模块发现列表（查询展示，完整搜索链）。"""

import json

import pytest

from specmodule_mcp import tools


@pytest.fixture
def mods_dir(tmp_path, monkeypatch):
    """隔离搜索链：SPECMODULE_PATH 唯一来源 + 空 store + cwd 无 modules/。

    search_paths() = cwd/modules + $SPECMODULE_PATH + $SPECMODULE_HOME/modules，
    三处全部指向 tmp（cwd 换到 tmp 根、home 指向空目录）——真实 ~/.specmodule
    与仓库 cwd 不参与。
    """
    mods = tmp_path / "mods"
    mods.mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SPECMODULE_PATH", str(mods))
    monkeypatch.setenv("SPECMODULE_HOME", str(tmp_path / "home"))
    return mods


def _write_entry(d, name, description):
    """entry 单文件 fixture：模块级 entry 变量（文件名 = entry.name）。"""
    (d / f"{name}.py").write_text(
        "from module_harness import ModuleEntry\n"
        f"entry = ModuleEntry(name='{name}', description='{description}',"
        " templates={})\n",
        encoding="utf-8",
    )


def test_empty_chain(mods_dir):
    assert tools.list_modules_tool() == {"modules": []}


def test_entry_and_packed_rows(mods_dir):
    _write_entry(mods_dir, "goodmod", "entry test module")
    pack = mods_dir / "demo_pack"
    pack.mkdir()
    (pack / "module.json").write_text(
        json.dumps({"name": "demo_pack", "description": "packed demo",
                    "version": "0.1.0"}),
        encoding="utf-8",
    )
    res = tools.list_modules_tool()
    names = [m["name"] for m in res["modules"]]
    assert names == sorted(names) == ["demo_pack", "goodmod"]
    by_name = {m["name"]: m for m in res["modules"]}
    assert by_name["goodmod"]["kind"] == "entry"
    assert by_name["goodmod"]["version"] == ""
    assert by_name["goodmod"]["description"] == "entry test module"
    assert by_name["goodmod"]["path"].replace("\\", "/").endswith("goodmod.py")
    assert by_name["demo_pack"]["kind"] == "packed"
    assert by_name["demo_pack"]["version"] == "0.1.0"


def test_same_name_multi_source(mods_dir):
    """同名 entry + packed：全量展示（不静默改名），entry 行在前。"""
    _write_entry(mods_dir, "dup", "dup entry")
    pack = mods_dir / "dup_pack"
    pack.mkdir()
    (pack / "module.json").write_text(
        json.dumps({"name": "dup", "description": "dup packed"}),
        encoding="utf-8",
    )
    res = tools.list_modules_tool()
    rows = [m for m in res["modules"] if m["name"] == "dup"]
    assert [r["kind"] for r in rows] == ["entry", "packed"]
    assert {r["description"] for r in rows} == {"dup entry", "dup packed"}
```

- [ ] **Step 2: 跑测试确认失败**

Run: `python -m pytest tests/test_tools_list_modules.py -q`
Expected: FAIL —— `AttributeError: module 'specmodule_mcp.tools' has no attribute 'list_modules_tool'`

- [ ] **Step 3: 最小实现**

`specmodule_mcp/tools.py` 两处修改：

（a）import 行（第 20 行附近）：

```python
from module_harness.store import list_modules, resolve_module, store_home
```

（b）文件末尾（`review_tool` 之后）追加：

```python
def list_modules_tool() -> dict[str, Any]:
    """列出全部可用模块（完整搜索链，同名多来源全量展示；查询展示定位）。"""
    mods = list_modules()
    rows = []
    for name in sorted(mods):
        for src in mods[name]:
            rows.append({
                "name": src.name,
                "kind": src.kind,
                "version": src.version,
                "description": src.description,
                "path": str(src.path),
            })
    return {"modules": rows}
```

（同名多来源时库返回的列表已按 priority 升序，直接顺序展开即可。）

- [ ] **Step 4: 跑测试确认通过**

Run: `python -m pytest tests/test_tools_list_modules.py -v`
Expected: 3 passed

- [ ] **Step 5: 全量回归**

Run: `python -m pytest tests/ -q`
Expected: 33 passed（原 30 + 新 3）

- [ ] **Step 6: Commit**

```bash
git add tests/test_tools_list_modules.py specmodule_mcp/tools.py
git commit -m "feat: list_modules 工具处理器（store.list_modules 1:1 映射）"
```

---

### Task 2: server 注册 + 协议层冒烟（TDD）

**Files:**
- Modify: `tests/test_server.py`（`test_protocol_smoke` 内两处）
- Modify: `specmodule_mcp/server.py`

- [ ] **Step 1: 改冒烟测试（先红）**

`tests/test_server.py` 的 `test_protocol_smoke` 中：

（a）工具名断言（`assert {"run", "status", "peek", "review"} <= names`）改为：

```python
            assert {"run", "status", "peek", "review", "list_modules"} <= names
```

（b）紧接其后加协议级调用：

```python
            # 模块列表：查询展示（搜索链含 --modules-dir，与 run 解析一致）
            lm = await _call_text(session, "list_modules", {})
            assert any(m["name"] == "summarizer" and m["kind"] == "entry"
                       for m in lm["modules"])
```

- [ ] **Step 2: 跑冒烟确认失败**

Run: `python -m pytest tests/test_server.py::test_protocol_smoke -q`
Expected: FAIL —— 工具名集合不含 `list_modules`（后加的调用也会 `unknown tool`）

- [ ] **Step 3: 注册工具**

`specmodule_mcp/server.py` 两处修改：

（a）`review` 注册块之后、`return mcp` 之前加：

```python
    @mcp.tool()
    def list_modules() -> dict[str, Any]:
        """列出全部可用模块（查询展示；kind 标记 entry/packed/pip）。"""
        return tools.list_modules_tool()
```

（b）`build_server` docstring「注册四个工具」改为「注册五个工具」。

- [ ] **Step 4: 跑冒烟确认通过 + 全量回归**

Run: `python -m pytest tests/test_server.py -v && python -m pytest tests/ -q`
Expected: test_protocol_smoke、test_entry_project_import 均 PASS；全量 33 passed

- [ ] **Step 5: Commit**

```bash
git add tests/test_server.py specmodule_mcp/server.py
git commit -m "feat: list_modules 注册为第五个 MCP 工具 + 协议层冒烟"
```

---

### Task 3: skill.md 契约 + roadmap 勾选

**Files:**
- Modify: `skill.md`
- Modify: `roadmap.md`

- [ ] **Step 1: skill.md 三处同步**

（a）frontmatter `description` 中「（run/status/peek/review 四工具）」改为「（run/status/peek/review/list_modules 五工具）」。

（b）「### review」节之后、「## 标准工作流」之前插入：

```markdown
### list_modules —— 列出可用模块（查询展示）

参数：无。

返回：`{modules: [{name, kind, version, description, path}]}`（镜像 CLI `list --json`）。

- 完整搜索链（modules-dir → cwd/modules → $SPECMODULE_PATH → store/modules → pip）；与 run 的模块解析同一链——**列表可见即可解析**
- `kind`：`entry`（可 run）| `packed` / `pip`（现阶段 run 报明确错误）
- 同名多来源全量展示（不静默改名）；无模块 → `{"modules": []}`
- **定位：查询展示**——模块选择由用户指定掌控，agent 转述列表供人决策，不自主挑选
```

（c）「与 specmodule 库的关系」节中「四个工具 = 库接口 1:1 映射（`query_run_status` / `build_timeline`+过滤 / `Module.run` / `query_value`）」改为「五个工具 = 库接口 1:1 映射（`query_run_status` / `build_timeline`+过滤 / `Module.run` / `query_value` / `store.list_modules`）」。

- [ ] **Step 2: roadmap.md 勾选**

「工具集路线图」节：

```markdown
- [x] **module list** — 列出可用 module（查询展示；选择由用户指定）
```

- [ ] **Step 3: 全量回归（文档改动不影响，照跑）**

Run: `python -m pytest tests/ -q`
Expected: 33 passed

- [ ] **Step 4: Commit**

```bash
git add skill.md roadmap.md
git commit -m "docs: skill.md/roadmap 同步 list_modules 契约（第五工具）"
```

---

### Task 4: 库 API 参考文档（../SpecModule）

**Files:**
- Create: `../SpecModule/docs/references/api.md`
- Modify: `../SpecModule/docs/README.md`（参考层表格）
- Modify: `docs/superpowers/specs/2026-08-26-module-list-tool-design.md`（追加变更日志，本仓库）

- [ ] **Step 1: 新建 `../SpecModule/docs/references/api.md`**

完整内容：

```markdown
# 编程 API 参考（库面）

> 面向把 SpecModule 当库嵌入的宿主项目（MCP 服务器 / TUI / Web 后端等）。
> **按消费增量生长**：新 API 进入消费者通道时在此补录（做到哪里写哪里）。
> CLI 面见 [cli-usage.md](cli-usage.md)，声明语法见 [spec-harness-syntax.md](spec-harness-syntax.md)，
> 嵌入教程见 [../guides/embedding.md](../guides/embedding.md)。
>
> 首批内容 = MCP 消费通道（SpecModule_mcp）当前消费面。

## module_harness.query —— 运行产物查询（只读）

查询函数**永不抛错**：run 目录不存在 / 无 DB / 无数据 → 返回 `None`，由调用方决定错误呈现。

| 函数 | 签名 | 行为 |
|------|------|------|
| `build_timeline` | `(module_id: str, base_dir: Path \| None = None) -> ReviewTimeline \| None` | 读 `run.sqlite` firings 构建历史时间线；无数据 → `None` |
| `timeline_to_dict` | `(timeline: ReviewTimeline) -> dict` | `{module_id, latest_tick, entries: [{tick, node, status, output, error}]}`；entry status ∈ `ok \| failed \| aborted` |
| `filter_tick` | `(timeline: ReviewTimeline, tick: int) -> ReviewTimeline` | 只留指定 tick |
| `filter_node` | `(timeline: ReviewTimeline, node: str) -> ReviewTimeline` | 只留指定节点 |
| `filter_failed` | `(timeline: ReviewTimeline) -> ReviewTimeline` | 只留失败条目 |
| `query_value` | `(module_id: str, path: str, *, base_dir: Path \| None = None) -> QueryValueResult \| None` | dot-path 细粒度查询（见下）；run 不存在 → `None`；空 path → `ValueError` |

`query_value` 寻址语法：顶层标量 `phase` / `status` / `tick` / `fireable` / `fired` / `error` / `updated_at`；
输出 `outputs.<node>.<key...>`（节点最新输出内部键）；可变状态 `state.<node>.<key...>`（含 `_llm_raw`
等调试字段）；整数段 = list 下标。`QueryValueResult: {tick, value, found, available}`——路径未命中
`found=False` 且 `available` 给出该前缀下的可用键。

## module_harness.status —— 运行状态

| 函数 | 签名 | 行为 |
|------|------|------|
| `query_run_status` | `(module_id: str, base_dir: Path \| None = None) -> ModuleStatus \| None` | 读 `status.json`（+ DB 若有）合成静态快照；目录不存在 → `None`；失败 run 只有 status.json 也返回 |

`ModuleStatus` 字段：`module_id`、`phase`（`idle → translating → reviewing → building → ready →
running → done | aborted | cancelled`）、`status`（tickflow RunStatus，无 DB 时 None）、`tick`、
`fireable`、`fired`、`outputs`（node → 最新输出）、`node_states`（node → 可变状态）、`error`、`updated_at`。

`base_dir` 默认 cwd——跨进程消费（服务器形态）必须显式传。

## module_harness.store —— 模块发现与解析

| 函数 | 签名 | 行为 |
|------|------|------|
| `list_modules` | `(search: list[Path] \| None = None, include_pip: bool = True) -> dict[str, list[ModuleSource]]` | 枚举全部可用模块：entry 单文件 / packed 目录（`module.json`）/ pip entry points 三类来源合并；同名多来源**全量展示**（列表按 priority 升序，首项即解析命中项）；`search=None` 用 `search_paths()` |
| `resolve_module` | `(name: str, search: list[Path] \| None = None) -> ModuleSource \| None` | 按名解析：搜索序第一个命中（PATH 惯例，不静默改名）；未命中 → `None` |
| `search_paths` | `() -> list[Path]` | 搜索链 `cwd/modules + $SPECMODULE_PATH（os.pathsep 分隔）+ <store>/modules`，只含存在的目录 |
| `store_home` | `() -> Path` | `SPECMODULE_HOME` 环境变量或 `~/.specmodule`（惰性创建，幂等） |

`ModuleSource` 字段：`name`、`kind`（`entry | packed | pip`）、`path`（entry 文件 / pack 目录）、
`description`、`version`、`priority`（搜索路径序，0 最高；pip 排最后）、`pip_dist`。

entry 发现失败（缺 `entry` 变量 / 导入异常）逐文件跳过并 log，不阻断整体；pip 枚举失败整源跳过。

## module_harness.entry —— 入口声明

| 符号 | 形态 | 说明 |
|------|------|------|
| `discover_modules` | `(modules_dir: Path \| str) -> dict[str, ModuleEntry]` | 扫描 `*.py`（`_` 前缀跳过），收集模块级 `entry = ModuleEntry(...)` 变量；**键 = `entry.name`**（非文件名）；目录不存在 → 空 dict |
| `ModuleEntry` | dataclass | 见下 |

`ModuleEntry` 字段：`name`、`description`、`templates`（`{模板名: TasklistTemplate JSON}`）、
`submodules`（`{tasklist 名: SubModule 类}`）、`build_registry`（registry 构建器，可选）、
`default_spec`、`default_template`、`spec_schema`（`{字段: 类型名}`，可选校验）、
`review_harness`（默认 `"spec_tasklist_review"`）。

## Module 运行（module_harness.Module）

构造（`template_name` 与 `tasklist` **互斥**，都传或都不传 → `ValueError`；`llm_client` 必传）：

```python
Module(
    spec: dict,                     # 自由 dict（spec 通道输入）
    *,
    template_name: str | None,      # 模板通道（翻译器路径）
    tasklist: Tasklist | None,      # 内联 tasklist 通道（覆盖翻译）
    llm_client,                     # REQUIRED——见 llm 引导
    event_bus: EventBus | None,     # 事件订阅（不传零开销）
    template_loader: TemplateLoader | None,
    module_id: str | None,          # 缺省 mod_<8hex>；SubModule 为 <name>_<6hex>
    base_dir: Path | None,          # 落盘根（默认 cwd）；跨进程消费显式传
    registry: HarnessRegistry | None,
    persist: bool = True,           # False = NullBackend 全内存零落盘
    status_file: bool = True,       # False = 不写 status.json
    keep_records: bool = True,
    ...
)
```

执行：`await module.run(max_ticks=100)` —— 翻译 → 构建 → 运行一步跑完，返回 tickflow
firings 列表。**协程跑完整 run，无超时/取消 API**；`max_ticks` 是唯一运行上限（每次 LLM 调用
超时 60s）。落盘产物 `<base_dir>/.specmodule/runs/<run_id>/{run.sqlite, status.json}`，跨进程可查。
单写者约束：同一 `run_id` 并发写需调用方串行化。

## llm 引导（llm 包）

| 符号 | 签名 | 行为 |
|------|------|------|
| `create_llm_client` | `(config: LLMConfig)` | 按 `config.provider` 返回 `AnthropicClient` / `OpenAIClient`（`openai-compatible` 同） |
| `LLMConfig.from_env` | `(project_root=None, store_root=None, **overrides) -> LLMConfig` | 配置回退链：环境变量 → project_root → store_root 下的 `config.json` + `rules.txt` + `.env`；key 只经 `api_key_env` 指名的环境变量 / `.env`，config.json 不存密钥 |
| `MockLLMClient` | 类（`await complete(**kw) -> LLMResponse`） | 免 key 冒烟：`json_object` 输出返回宽松合法 JSON，text 输出为占位文本 |

客户端创建一次复用（per-connection / per-process），不要 per-call 创建。
```

- [ ] **Step 2: `../SpecModule/docs/README.md` 索引加行**

参考层表格（tickflow-integration 行之后）加：

```markdown
| [references/api.md](references/api.md) | 编程 API 参考：库面函数签名/行为/返回形状（按消费者增量生长，现覆盖 MCP 通道消费面） | 嵌入/二次开发 | 2026-08-26 |
```

- [ ] **Step 3: 库基线回归（纯文档，应保持绿）**

Run: `python -m pytest ../SpecModule/module_harness/tests/ -q -m "not smoke"`
Expected: 与改动前相同的全绿基线（无 fail/error）

- [ ] **Step 4: 库仓库 Commit**

```bash
cd ../SpecModule && git add docs/references/api.md docs/README.md \
  && git commit -m "docs: references/api.md——编程 API 参考首建（MCP 消费面，按消费增量生长）"
```

- [ ] **Step 5: 本仓库设计文档追加变更日志**

`docs/superpowers/specs/2026-08-26-module-list-tool-design.md` 末尾追加（`<hash>` 用
Step 4 实际提交哈希）：

```markdown
## 变更日志（库仓库）

- 2026-08-26 `../SpecModule` `<hash>`：新建 `docs/references/api.md`（编程 API 参考首建，
  首批 = MCP 消费面）+ `docs/README.md` 索引同步。纯文档，无代码变更。
```

- [ ] **Step 6: Commit**

```bash
git add docs/superpowers/specs/2026-08-26-module-list-tool-design.md
git commit -m "docs: 设计文档记录库仓库 api.md 变更日志"
```

---

### Task 5: 终验

- [ ] **Step 1: 本仓库全量**

Run: `python -m pytest tests/ -q`
Expected: 33 passed

- [ ] **Step 2: 库基线**

Run: `python -m pytest ../SpecModule/module_harness/tests/ -q -m "not smoke"`
Expected: 全绿（与 main 基线一致）

- [ ] **Step 3: 两仓库工作区干净**

Run: `git status --short && cd ../SpecModule && git status --short`
Expected: 均无输出（全部已提交）
