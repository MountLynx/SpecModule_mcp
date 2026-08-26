# SpecModule MCP 服务器（MVP）设计

日期：2026-08-26
状态：已批准（用户 2026-08-26 确认全部分节）

## 定位

`SpecModule_mcp` 是 SpecModule 库（sibling 仓库 `../SpecModule`，PyPI 包 `specmodule`）的 **agent 消费通道**：一个 MCP 服务器，让外部 agent 通过 MCP 工具发起 specmodule 运行并监控。

**薄层零逻辑**：库的查询函数 1:1 映射为 MCP 工具，不实现业务逻辑。任何逻辑性内容属于库，不属于本仓库。

**开发即 API 定型**：开发过程中发现的库 API 缺口，直接修改 sibling 库仓库（见「specmodule API 协作」节）；本设计文档维护库 API 变更日志。

## 范围（MVP 里程碑）

四个工具，构成「发起运行 → 监控 → 细粒度窥查 → 审阅」闭环：

- `run` — 异步发起运行（秒回 run_id，后台执行）
- `status` — 查询运行状态
- `peek` — 细粒度查询：运行中 dict 内特定关键变量的当前值
- `review` — 历史时间线 + 过滤

**非目标（YAGNI，留待后续里程碑）**：snapshot / resume / rollback 工具、module list 工具、HTTP 传输入口（仅架构预留）、历史 tick 的 peek、per-run LLM 模型覆盖、run 超时/取消 API（库侧也没有）、**packed（SubModule）形态模块运行**（run 工具 MVP 仅支持 entry 模块 + tasklist 覆盖；packed 报明确错误）。

## 架构与仓库结构

```
SpecModule_mcp/
  pyproject.toml              # name: specmodule-mcp; deps: mcp + specmodule; console script specmodule-mcp
  specmodule_mcp/
    __init__.py               # 版本号
    config.py                 # ServerConfig：base_dir、modules_dir；CLI args + env 解析
    tools.py                  # 传输无关纯函数处理器：run_tool / status_tool / peek_tool / review_tool
    runner.py                 # RunManager：run_id → asyncio.Task 注册表；每 run_id 单写者锁
    server.py                 # FastMCP 实例 + 工具注册 + main()；stdio 入口
  tests/
    conftest.py               # mock LLM、tmp_path 运行库、SPECMODULE_HOME 隔离
    test_tools.py             # 处理器直测（不起 MCP 会话）
    test_runner.py            # 后台任务生命周期、异常、单写者
    test_server.py            # in-process MCP 客户端冒烟
  .gitignore
  AGENTS.md
  roadmap.md
  docs/superpowers/specs/     # 设计文档
```

**数据流**：

```
agent → MCP stdio → server.py 工具注册 → tools.py 处理器 → runner.py 后台 task
    → specmodule（Module / SubModule）→ tickflow
    → <base_dir>/.specmodule/runs/<run_id>/{run.sqlite, status.json}
status/review/peek ← 库 query.py / status.py 读回（跨进程文件持久化）
```

**关键决定**：

- `tools.py` 处理器签名只用 JSON 可序列化参数、返回 JSON 可序列化 dict，不依赖 MCP SDK 类型——可脱离协议单测，换 HTTP 传输原样复用（FastMCP 原生支持 streamable HTTP，HTTP 入口 = server.py 加一个分支）。
- `runner.py` 用 `asyncio.create_task` + 每 run_id 一把锁（库是 WAL 单写者，同 run_id 并发写不安全）。
- **后台 task 不保存结果**：状态唯一来源是磁盘（run.sqlite + status.json，与库侧「RunState 单一真源」一致）。服务器进程重启后 status/review/peek 依然可查——这是 run 异步化成立的前提。
- 依赖：`mcp`（官方 Python SDK，FastMCP）+ `specmodule`（开发期 editable 装 sibling checkout）。Python ≥3.10（开发环境 3.13）。

## 工具契约

### run（异步发起）

参数：

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `module` | str | 是 | 经库 `store.resolve_module` 解析（搜索链：cwd/modules → $SPECMODULE_PATH → ~/.specmodule/modules → pip 入口点） |
| `spec` | str / dict | 否 | spec 对象：MCP 原生 dict 或 JSON 文本均可（FastMCP pre_parse_json 会把合法 JSON 字符串解析为原生类型，处理器双形态归一化）；优先级：显式 spec > entry.default_spec |
| `template` | str | 否 | 多模板模块选择（如 ppt_writer 的 ppt_render / template_review）；缺省 entry.default_template |
| `tasklist` | str / dict | 否 | 内联 tasklist JSON（dict 或文本），与 template 互斥；覆盖入口模块的固定 tasklist（与 CLI 一致——registry 仍来自模块解析，harness 需由模块 build_registry 注册）。语义校验失败（harness 未注册等）异步暴露，经 status.error 呈现 |
| `max_ticks` | int | 否 | 默认 100（库侧唯一运行上限） |
| `run_id` | str | 否 | 缺省 `mod_<8hex>` |
| `mock` | bool | 否 | 默认 false；true 时注入假 llm_client（key-free 冒烟） |

返回：`{"run_id": "...", "accepted": true}`——同步校验通过即返回，后台执行。

同步校验失败（spec JSON 坏 / module 不存在 / template·tasklist 互斥 / tasklist 缺 spec）→ `{"error": "<TypeName>: <msg>"}`，不建后台任务。

### status

参数：`run_id`（必填）。

返回（`query_run_status` 全字段 + stale）：

```
{module_id, phase, status, tick, fireable, fired, outputs, node_states, error, updated_at, stale}
```

`stale`：`phase == "running"` 且 `now - updated_at > stale_after_seconds`（默认 600，可配置）→ true，提示进程可能已死（服务器重启后 run 中断的已知盲区）。已知限制：长时间 tick 期间 status.json 不更新可能误报 stale——纯提示性，agent 自行判断。

库返回 None（run 不存在）→ `{"error": "run not found: <run_id>"}`。

### peek（细粒度查询）

库侧新增 API（见「API 变更日志」#1）：

```python
query_value(module_id: str, path: str, *, base_dir: Path | None = None)
    -> QueryValueResult | None    # run 不存在/无数据 → None
```

`QueryValueResult`：`{tick: int | None, value: Any, found: bool, available: list[str] | None}`。

**寻址语法**（dot-path，整数段 = list 下标）：
- 顶层标量：`phase`、`tick`、`status`、`fireable`、`fired`、`error`、`updated_at`
- 输出：`outputs.<node>.<key...>` —— 某节点最新输出的内部键
- 可变状态：`state.<node>.<key...>` —— 含 `_llm_raw` 等调试字段

示例：`state.translator._llm_raw`、`outputs.review.summary`、`outputs.review.sections.2.title`。

语义：命中 → `{tick, value}`（tick = 当前最新 tick；历史 tick 查询不在 MVP）；路径不存在 → `{found: false, available: 该前缀下的键列表}`。

MCP 工具参数：`run_id`（必填）、`path`（必填）、`max_chars`（可选，默认 20000，超出截断并带 `truncated: true`——大上下文控制场景，防止 `_llm_raw` 类巨值撑爆 agent 上下文）。

返回：`{run_id, tick, path, value, truncated?}`；run 不存在 → error；路径缺失 → error + available 列表。

### review

参数：`run_id`（必填）、`tick`（可选过滤）、`node`（可选过滤）、`failed_only`（可选，默认 false）。

返回 `timeline_to_dict` 原样：`{module_id, latest_tick, entries: [{tick, node, status, output, error}]}`；过滤走库的 `filter_failed / filter_tick / filter_node`。

库返回 None → `{"error": "no timeline: <run_id>"}`。

### 错误约定

- 查询类（status/review/peek）一律不 raise；库返回 None → error 字段。
- 操作类（run 校验）异常映射为 `{"error": "<TypeName>: <msg>"}`。

## 后台执行生命周期（RunManager）

1. **提交**：同步校验 → 生成 run_id（agent 提供或 `mod_<8hex>`）→ 启动 daemon 工作线程（独立事件循环执行 `_execute`，库 CLI 同款 `asyncio.run` 语义）→ 返回 run_id。
2. **_execute**：构造 llm_client（`LLMConfig.from_env(store_root=store_home())`；mock 时注入假 client）→ 解析/加载 module（或 tasklist 覆盖）→ `await run(max_ticks)` → 丢弃返回值。
3. **异常**：线程内 try/except 捕获，错误进注册表；库侧 status.json 已写 aborted（校验类失败不建线程，直接同步报错）。
4. **单写者 + 一次性**：run_id 状态机 running → done；运行中 → `{"error": "already running"}`；已用过 → `{"error": "already completed"}`（服务器生命周期内不可重跑，防止时间线混轮）。
5. **进程退出**：daemon 线程随进程终止，run 中断，status.json 停在 running——由 status 的 `stale` 字段兜底提示。

> **线程隔离原因**（Windows + mcp SDK 1.29 实测定标）：事件循环内同步 subprocess（command 节点渲染等）会饿死 stdio writer，工具响应永久丢失；线程内子循环执行后服务器循环永不被阻塞。

## 配置

- `--base-dir`：运行根目录（默认服务器进程 cwd）；所有库查询显式传此值。环境变量 `SPECMODULE_BASE_DIR` 兜底。
- **从项目根启动**：服务器 `main()` 把 cwd 放入 `sys.path`（console script 的 sys.path 不含 cwd）——entry 模块可 import 同项目包（如 `example/modules` 下的入口依赖 `example` 包）。
- `--modules-dir`：追加 module 搜索路径（对应 $SPECMODULE_PATH 语义）；M2 验收时指向 sibling `example/modules`（ppt_writer 所在）。
- `--stale-after-seconds`：status 的 stale 判定阈值，默认 600。
- LLM 配置：`LLMConfig.from_env(store_root=store.store_home())`，与库 CLI 同款；mock=true 注入假 client。
- **无服务器配置文件**：agent 客户端通过命令 + 环境变量拉起服务器，env 透传即配置（库的既有约定）。

## specmodule API 协作

流程：
1. 发现缺口 → 直接改 sibling 库仓库，遵守其 `AGENTS.md`：层顺序 `tickflow → llm → module_harness` 无环、`RunState` 单一真源、命名空间隔离；敏感改动先读 `docs/dev/superpowers/specs/` 相关设计。
2. 每次增补必配库侧测试（`module_harness/tests/` 约定）+ 更新库文档（`docs/README.md` 索引契约 + `docs/references/`）。
3. 本仓库设计文档维护 API 变更日志（见下）。
4. 每次库变更后跑库测试 baseline：`python -m pytest ../SpecModule/module_harness/tests/ -q -m "not smoke"`。

### 库 API 变更日志

| # | 日期 | 接口 | 动机 |
|---|---|---|---|
| 1 | 2026-08-26 | `query_value(module_id, path, *, base_dir) -> QueryValueResult \| None`（query.py） | peek 工具的库侧实现：运行中 dict 细粒度查询（偏移参考 / 大上下文控制）。第二个消费者：CLI/feed 可复用（已实现） |
| 2 | 2026-08-26 | `Module.__init__(..., base_dir: Path \| None = None)`（module.py，`_persist_dir`/`_status_path` 加 base_dir 参数） | MCP 服务器 `--base-dir` 需要控制落盘位置；库默认 None → cwd，行为不变（已实现） |
| 3 | 2026-08-26 | `MockLLMClient` 从 module_harness/cli.py 移至 `llm/mock.py`（cli.py 保留 re-import） | 第二个消费者（MCP 服务器 --mock）确认，按库 AGENTS「出现第二消费者才抽取」规则（已实现） |

预判缺口（MVP 不做，仅记录）：run 无 timeout/cancel API（max_ticks 唯一限制）；`Module` 无 `harness_overrides`（`SubModule` 有）；进程死亡 status.json 停 in running（MVP 用 stale 字段兜底）。

## 测试策略

- pytest + pytest-asyncio + unittest.mock（库约定；pytest-asyncio 需手动安装，库 requirements 未列）。
- `conftest.py`：mock LLM（`complete = AsyncMock(return_value=LLMResponse(content='{"ok": true}', usage={}, finish_reason="end_turn"))`）、tmp_path 运行库、`SPECMODULE_HOME` / `SPECMODULE_PATH` monkeypatch 隔离；绝不触碰真实 `~/.specmodule`。
- `test_tools.py`：处理器直测——run 提交秒回 run_id → 等待后台完成 → status/review/peek 走真实磁盘 roundtrip（mock LLM 下 Module.run 真实执行，库测试先例）。
- `test_runner.py`：单写者（同 run_id 并发提交拒绝）、校验失败不建 task、运行中异常进注册表、mock 模式。
- `test_server.py`：in-process FastMCP 客户端冒烟——tools/list + 调用工具。
- 库侧新增 `test_query_value.py`（sibling 仓库）：寻址、缺路径 available 列表、None 语义。

## 验收

1. 本仓库 `python -m pytest tests/ -q` 全绿。
2. 库 baseline `python -m pytest ../SpecModule/module_harness/tests/ -q -m "not smoke"` 全绿。
3. 端到端手工验证：`specmodule-mcp` 起 stdio，MCP inspector / Claude Desktop 接入 → `run`（ppt_writer，mock）→ `status` / `review` / `peek` 轮询 → 时间线符合 spec。
4. roadmap 验收达成：agent 通过 MCP 发起运行并审阅。
