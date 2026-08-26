# 设计：控制面五工具（checkpoints / checkpoint / resume / snapshot / cancel）

## 背景

五工具（run/status/peek/review/list_modules）已实测定标后，roadmap 剩余控制面：
快照/回退/续跑（snapshot/resume/rollback 三件套）。本轮补全为**五工具全量**（用户
决策）：`checkpoints`（列回退点）、`checkpoint`（命名检查点）、`resume`（续跑/回退
重跑，合一）、`snapshot`（检视 tick 历史状态）、`cancel`（取消运行）——工具总数 5→10。

全部走**跨进程语义**：操作 run.sqlite 落盘数据 + 新建 `Module` 实例，不碰运行中对象
（线程安全，与库 CLI 同构）；后台执行沿用 RunManager 线程隔离（Windows stdio 饿死
问题的既定解法）。

## 决策记录

1. **范围五工具全量**（含 snapshot 检视与 cancel，超出 roadmap 原三件套）。
2. **resume 参数形态**：`module` 必传（接线需要 registry/节点实现，磁盘不存模块名），
   spec/tasklist 缺省从 `module_inputs` 存档取（用翻译后的 tasklist，确定性续跑不重
   翻译）；显式传入则覆盖（修改后重试，重走翻译+兼容校验）。服务器重启安全。
3. **resume/rollback 合一**：`resume(run_id, module, target=None)`——target 缺省续
   最新 tick，传 tick 号/`manual:<label>` 即回退重跑。实现只有一条路。
4. **方案一**：上游共享层收编 + 本地薄映射 + 任务级 cancel。
5. **统一 API 原则**（本轮新增，已落 AGENTS.md，提交 `6720792`）：不重复构建——API
   文档同步与 CLI 先行的目的就是统一 API；上游不是不可动，视情况而定。

## 上游改动（../SpecModule，独立提交 + api.md 补录）

| # | 收编项 | 位置 |
|---|---|---|
| U1 | `ModuleEntry.build_module(spec, *, template_name=None, tasklist=None, llm_client, module_id=None, base_dir=None, event_bus=None, hooks=None) -> Module` | entry.py |
| U2 | `create_checkpoint(module_id, label, *, tick=None, base_dir=None) -> dict` | query.py |
| U3 | `load_snapshot_summary(module_id, *, tick=None, base_dir=None) -> dict \| None` | query.py |
| U4 | `Module.resume(rollback_to=None)`——None = 库内解析最新 tick | module.py |
| U5 | `run_db_path(module_id, base_dir=None) -> Path` 公开（路径规则单一来源） | query.py |

**U1 接线收编**：TemplateLoader 注册 `entry.templates`；event_bus 缺省 `EventBus()`；
registry 走 `entry.build_registry(llm_client, template_name, event_bus)`，无则默认
`HarnessRegistry`；Module 构造带 `review_harness=entry.review_harness`、
`modules=entry.submodules`、`hooks=hooks`。前置校验：`template_name` 不在
`entry.templates` → `ValueError` 携带可用清单（CLI/MCP 各自的友好报错统一于此）；
template/tasklist 互斥仍由 Module 自身不变量把守（tasklist 给出时 template 置 None，
同 CLI 归一化）。**CLI 的 `_cmd_run`/`_run_resume_cmd` entry 路径同步迁移**（packed
路径不动）——修复存量违规：`tools.py` run 接线与 CLI 重复构建。

**U2**：收编 CLI `_cmd_checkpoint` 核心。label 自动补 `manual:` 前缀；tick 缺省 =
最新；db 缺失/无快照/tick 不存在 → `KeyError` 携带可用清单；同名覆盖。返回
`{label, tick, overwritten}`（JSON-ready）。CLI 改为调用 + 渲染。

**U3**：收编 CLI `_cmd_snapshot` 文本模式数据源。返回
`{tick, status, fireable, fired, cancel_reason, outputs: {node: 最新输出}}`——outputs
取 `latest_firings`（各节点最新值，非该 tick 时点值，与 CLI 语义一致；时点输出用
review(tick=N) 查）。db 缺失 → None（查询容错，同 build_timeline）；无快照/tick 不
存在 → `KeyError`。

**U4**：`rollback_to=None` → `list_snapshots()` 取 max；无快照 → `KeyError`。解析
发生在 `_build_runner_async` 之前（fail-fast 时序保持）。向后兼容（必填变可选）。

**U5**：`<base_dir>/.specmodule/runs/<id>/run.sqlite` 路径规则目前在 module.py /
query.py / cli.py 三处私有重复，公开为 query 层函数，MCP 直接消费。

## MCP 侧设计

### 工具契约（tools.py 处理器 + server.py 注册）

**1. `checkpoints(run_id) -> dict`** —— 纯查询：`build_checkpoints` +
`checkpoints_to_dict` 1:1；db 缺失 → `{"error": "no checkpoints: <run_id>（先 run）"}`。
条目 `target` 字段即 resume 目标（`"<tick>"` 或 `"manual:<label>"`）。

**2. `checkpoint(run_id, label, tick=None) -> dict`** —— 调 U2；`KeyError` →
`{"error": "KeyError: ..."}`；成功返回 `{run_id, label, tick, overwritten?}` +
`hint`（resume 回退提示）。

**3. `resume(run_id, module, target=None, max_ticks=100, spec=None, template=None,
tasklist=None, mock=False) -> dict`** —— 秒回后台执行：

- 前置：`run_db_path` 存在（否则 `run not found`）；
- target 快失败：`build_checkpoints` 一次——entries 空 → error"无可恢复快照"；target
  给定且不在 targets → error 带可用清单（免 agent 盲轮询后台错误）；
- 输入解析：`spec`/`template`/`tasklist` 全未传 → `ModuleInputStore(run_id,
  base_dir).load_module_inputs()`（`{"spec", "tasklist"}` | None）→ 无存档 → error
  要求显式传参；有 → `tasklist_from_dict` 走 tasklist 通道（template 置 None）。
  任一显式 → run_tool 同款校验序列（`_resolve_entry`/`_parse_json_arg`/互斥/模板
  注册检查/`_build_llm_client`）；
- 后台工厂：`entry.build_module(...)` → `await mod.resume(rollback_to=target,
  max_ticks=max_ticks)` → `finally mod.close()`；
- `target` 类型 str（int 自动转 str——即 checkpoints 条目 `target` 字段原样复制）。

**4. `snapshot(run_id, tick=None, max_chars=20000) -> dict`** —— 调 U3；None →
`run not found`；`KeyError` → error；outputs 各值 JSON 序列化超 `max_chars` 截断 +
`truncated` 标记（peek 同款）；返回附 `run_id`。

**5. `cancel(run_id) -> dict`** —— 任务级取消：`loop.call_soon_threadsafe(task.cancel)`
（与 CLI Ctrl+C 同语义，phase 落 `cancelled`）；同时 RunManager 记 error 注记
"cancelled（用户请求）"，让 `status` 立即可见——防早期阶段（translating/reviewing/
building）取消后 phase 停中间态而 `stale` 只盯 running 的盲区。已知边界：早期阶段
取消 phase 停中间态（`Module.run` 的 `except Exception` 不捕 CancelledError），靠
error 注记兜底；上游 phase 机修正记为后续项。仅支持本服务器启动的运行。

### RunManager 扩展（runner.py）

- `submit_continue(run_id, factory)`：resume 专用——RUNNING → 拒绝（单写者）；
  DONE/未知（服务器重启后磁盘上有 run）→ 允许，state 回 RUNNING。`run` 的 `submit`
  一次性语义不变。两者共用私有 `_launch`。
- 取消注册表：`_run_in_thread` 内 wrapper 首行登记 `asyncio.current_task()` +
  `get_running_loop()`，结束注销；`cancel(run_id)` 查表派发（loop 已关闭的竞态按
  "已结束" error 处理）。

### 错误映射（沿用现有约定）

注：handler 内的同步前置校验（spec 解析、template 是否在 `entry.templates`、LLM
配置）是**传输级 fast-fail UX**（秒回错误，免 agent 盲轮询后台异常），错误文案与
U1 权威校验一致；接线本体（loader/registry/Module 构造）零重复，全部走
`build_module`。

查询类不抛错（None → error dict）；操作类 `KeyError`（含可用清单）/`ResumeError`
（兼容性硬错误）/`ValueError`（参数）/`RuntimeError` 映射结构化 error dict；后台
线程内异常进 `_errors`，`status_tool` 既有合并通道带出。`LLMError` → run ABORTED
由 phase 反映。`RuntimeError`（persist）理论不触发（MCP 恒 persist=True）。

## 测试

- 本仓库 `tests/test_tools_control.py`：mock LLM + `tmp_path` 真实 run 产物闭环——
  run 截断（循环流 tasklist，参考库 tests 既有 resume 用例构造）→ checkpoints →
  checkpoint 命名（含覆盖同名）→ resume 存档缺省续跑（tick 前进）→ resume 指定
  `manual:<label>` 回退 → snapshot 摘要（含截断）→ 慢 mock 运行中 cancel（phase →
  cancelled、status error 注记）；错误路径：resume 无存档无显式参、target 不存在、
  checkpoint 无运行、cancel 非本服务器运行/已结束、resume 打破单写者。
- `tests/test_server.py` 协议冒烟扩展：tools/list 含十工具；一条 stdio 会话内跑通
  控制链（mock）。
- 库仓库：U1–U5 各自库内测试；合并前双仓基线绿。

## 文档同步

- `skill.md`：五工具契约小节 + 标准工作流补"回退/续跑/取消"环节。
- `roadmap.md`：勾选三件套 + 新增 cancel 行（记录用户决策）。
- AGENTS.md：现状同步（十工具、测试数、库接口表补 build_module/run_db_path 等）。
- 库仓库 api.md 补录 U1–U5（独立 `docs:` 提交），本设计文档下方记变更日志。

## 非目标

- packed 模块的 run/resume（MVP 仅 entry，与 run 一致）。
- 跨进程 cancel（CLI 启动的运行无法经 MCP 取消）。
- snapshot 全量 JSON 导出（restore 素材，MCP 面检视摘要足够）。
- CLI `_cmd_visualize` 接线迁移（记录为后续项）。
- 上游 phase 机对早期取消的修正（记录为后续项）。
- HTTP 传输。

## 偏差记录（统一 API 原则视角）

- `tools.py` run 接线与 CLI `_cmd_run` 重复构建（存量违规）→ 本轮 U1 收编修复。
- AGENTS.md 旧表述"Library must never be modified here"缺统一 API 理由与上游可动
  立场 → 已改写（`6720792`）。

## 变更日志（库仓库，已回填）

- U5 `run_db_path` 公开 — `c06cf53`
- U2 `create_checkpoint` + CLI checkpoint 迁移 — `509b365`（含 `checkpoint.py` 路径副本委托）
- U3 `load_snapshot_summary` + CLI snapshot 迁移 — `1ab02f7`；DB 读错误容错修复 — `4ff8723`
- U4 `Module.resume` 缺省最新 — `b2f68f6`；失败写 aborted+error 修复 — `4ec7e50`
- U1 `ModuleEntry.build_module` + CLI run/resume 迁移 — `455dca9`；审查收尾 — `6c809b7`
- api.md 补录 — `28cc5ff`；query 小节导语修正 — `cb4fdbc`
