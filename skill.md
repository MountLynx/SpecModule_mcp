---
name: specmodule-mcp
description: 通过 SpecModule MCP 服务器发起并监控 specmodule 运行（run/status/peek/review/list_modules + checkpoints/checkpoint/resume/snapshot/cancel 十工具）。当 agent 需要执行 LLM 工作流（spec 驱动的 tasklist 流水线）、监控运行进度、细粒度检查运行中变量、审阅历史时间线、列出可用模块、或回退/续跑/取消运行时使用。服务器是 specmodule 库（sibling 仓库 ../SpecModule）的薄层消费通道——零业务逻辑，库接口 1:1 映射为工具。
---

# SpecModule MCP 使用指南

## 快速开始

```bash
# 服务器（stdio，常驻被 agent 客户端拉起；从项目根启动——entry 模块依赖同项目包）
specmodule-mcp --base-dir <运行根目录> --modules-dir <模块目录>

# 等价开发形态
python -m specmodule_mcp.server --base-dir <运行根> --modules-dir <模块目录>
```

- `--base-dir`：运行落盘根（`<base>/.specmodule/runs/<run_id>/`），默认服务器 cwd；环境变量 `SPECMODULE_BASE_DIR` 兜底
- `--modules-dir`：模块搜索目录（注入库搜索链头部；链 = modules-dir → cwd/modules → $SPECMODULE_PATH → ~/.specmodule/modules → pip 入口点）
- `--stale-after-seconds`：status.stale 判定阈值，默认 600
- 模块形态：entry 单文件（`modules/<name>.py` 声明 `entry = ModuleEntry(...)`）；packed（SubModule）形态 MVP 不支持，报明确错误

## 工具契约

### run —— 异步发起运行（秒回 run_id，后台执行）

参数：

| 参数 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `module` | string | 是 | 模块名（经库搜索链解析） |
| `spec` | object / string | 否 | spec 对象（原生 dict 或 JSON 文本均可）；缺省回落 `entry.default_spec` |
| `template` | string | 否 | 多模板模块选择（如 ppt_writer 的 `ppt_render`/`template_review`）；缺省 `default_template` |
| `tasklist` | object / string | 否 | 内联 tasklist JSON，与 template **互斥**；覆盖模块固定 tasklist（registry 仍来自模块） |
| `max_ticks` | integer | 否 | 默认 100（库侧唯一运行上限） |
| `run_id` | string | 否 | 缺省 `mod_<8hex>`；**一次性**——服务器生命周期内不可重跑 |
| `mock` | boolean | 否 | true = 假 LLM 客户端（免 key 冒烟） |

返回：`{"run_id": "...", "accepted": true}`——同步校验通过即返回。同步校验失败（spec 非 JSON 对象 / module 未找到 / template·tasklist 互斥 / 模板未注册 / 缺 spec 或 template）→ `{"error": "ValueError: <原因>"}`，不建后台运行。tasklist 语义校验失败（harness 未注册等）异步暴露，经 status.error 呈现。

### status —— 查询运行状态

参数：`run_id`（必填）。

返回：`{module_id, phase, status, tick, fireable, fired, outputs, node_states, error, updated_at, stale}`。

- `phase`：`idle → translating → reviewing → building → ready → running → done | aborted | cancelled`
- `outputs`：node → 最新输出；`node_states`：node → 可变状态（含 `_llm_raw` 等调试字段）
- `stale`：phase=running 且 updated_at 超阈值 → true（服务器进程死亡后运行中断的提示，agent 应据此判断）
- run 不存在 → `{"error": "run not found: <run_id>"}`；后台异常 → error 字段

### peek —— 细粒度查询（偏移参考 / 大上下文控制）

参数：`run_id`（必填）、`path`（必填）、`max_chars`（可选，默认 20000，超出截断带 `truncated: true`）。

**寻址语法**（dot-path，整数段 = list 下标）：
- 顶层标量：`phase` / `tick` / `status` / `fireable` / `fired` / `error` / `updated_at`
- 输出：`outputs.<node>.<key...>` —— 节点最新输出内部键
- 可变状态：`state.<node>.<key...>` —— 含 `_llm_raw`

示例：`outputs.review.summary`、`state.translator._llm_raw`、`outputs.review.sections.2.title`。

返回：`{run_id, tick, path, value[, truncated]}`；路径未命中 → `{"error": "path not found: ...", "available": [<该前缀可用键>]}`。

**典型用法**：
- 偏移参考：agent 持有期望值，轮询 `peek` 对比当前值，不必拖整棵 output dict
- 上下文控制：只取关键变量（`_llm_raw` 局部、某段 summary），控制注入 agent 上下文的体积

### review —— 历史时间线

参数：`run_id`（必填）、`tick`（可选过滤）、`node`（可选过滤）、`failed_only`（可选，默认 false）。

返回：`{module_id, latest_tick, entries: [{tick, node, status, output, error}]}`，entry status 为 `ok | failed | aborted`。无数据 → `{"error": "no timeline: <run_id>"}`。

### list_modules —— 列出可用模块（查询展示）

参数：无。

返回：`{modules: [{name, kind, version, description, path}]}`（镜像 CLI `list --json`）。

- 完整搜索链（modules-dir → cwd/modules → $SPECMODULE_PATH → store/modules → pip）；与 run 的模块解析同一链——**列表可见即可解析**
- `kind`：`entry`（可 run）| `packed` / `pip`（现阶段 run 报明确错误）
- 同名多来源全量展示（不静默改名）；无模块 → `{"modules": []}`
- **定位：查询展示**——模块选择由用户指定掌控，agent 转述列表供人决策，不自主挑选

### checkpoints —— 列出回退点

参数：`run_id`。返回 `{module_id, checkpoints: [{target, tick, kind, fired, label}]}`；
`target` 即 resume 的目标（`"<tick>"` 或 `"manual:<label>"`，原样复制使用）。运行未落盘或
DB 不可读 → error。

### checkpoint —— 命名检查点

参数：`run_id, label, tick?`（缺省最新）。给已有 tick 快照加 manual 标签（永久保留，
覆盖同名）。返回 `{run_id, label, tick, overwritten?}` + 回退 hint。纯数据操作，运行中也可执行。

### resume —— 续跑/回退重跑（合一 rollback）

参数：`run_id, module`（必传——接线需要，磁盘不存模块名）`, target?`（缺省续最新
tick；tick 号或 `manual:<label>` 回退重跑）`, max_ticks=100`（绝对 tick 上限）`,
spec?/template?/tasklist?/mock?`。全缺省输入时用上次运行的存档（翻译后的 tasklist，
确定性续跑不重翻译）；显式传参则覆盖（重走翻译 + 兼容校验）。秒回 accepted，轮询
status 看进度；无效 target 同步报错带可用清单；ResumeError 细节经 status 的
`error_detail` 字段呈现。

### snapshot —— 检视 tick 快照

参数：`run_id, tick?`（缺省最新）`, max_chars=20000`。返回
`{run_id, tick, status, fireable, fired, outputs}`——outputs 为各节点最新值；超限值被
截断为 JSON 文本字符串（`truncated` 标记提示），其余保持原类型；查某 tick 的时点输出
用 `review(tick=N)`。注意 `fired`/`fireable` 是**当前 tick 的调度窗**（done 终态下
两者为空，不代表没跑过）——判断节点是否完成看 `outputs` 键。

### cancel —— 取消运行

参数：`run_id`。仅支持本服务器启动的运行；当前 await 点中断（LLM 调用最长 ~60s），
phase → cancelled；`status.error` 立即出现 "cancelled（用户请求）"。刚提交的运行返回
"尚未就绪"提示——稍后重试即可。

## 标准工作流

```text
1. run(module=..., spec=..., mock=false)  →  {run_id, accepted: true}
2. status(run_id) 轮询（间隔几秒）直到 phase ∈ {done, aborted} 或 stale=true
3. 运行中：peek(run_id, "state.<node>._llm_raw") 检查关键变量
4. 结束后：review(run_id) 审阅完整时间线；review(run_id, failed_only=true) 只看失败节点
5. 截断/中断后：`checkpoints` 查回退点 → `checkpoint` 命名关键点 → `resume`（续最新或
   `target` 回退重跑）；修改 spec 重试用 resume 显式传 spec+template；失控运行 `cancel`。
```

## 最佳实践与陷阱

- **run_id 一次性**：完成/失败的 run_id 不可重跑（`already completed`）——重跑用新 run_id；默认 `mod_<8hex>` 随机，安全
- **spec 双形态**：原生 dict 或 JSON 文本均可；非 JSON 文本会报"不是合法 JSON"
- **mock 优先**：无 key 环境先 `mock: true` 冒烟（MockLLMClient 返回占位输出）；真 LLM 需 `config.json` + `.env`（库 store 家目录或服务器 cwd），未配置会报错提示
- **长运行**：max_ticks 是唯一上限（默认 100，每 tick 内 LLM 调用超时 60s）；轮询期间 agent 可同时 peek 监控
- **后台异常**：校验期后的运行失败（如 harness 未注册）通过 status.error 呈现，phase 可能停在 running/aborted——以 error 字段为准
- **模块未找到**：检查 modules-dir / SPECMODULE_PATH 指向、entry 文件是否声明 `entry` 变量、packed 形态（不支持）
- **服务器重启**：run 中断，status.json 停在 running → `stale: true`；历史运行仍可 status/review/peek（磁盘持久化）
- **早期取消边界**：cancel 落在 translating/reviewing/building 阶段时 phase 停在中间态（不转 cancelled）——以 `status.error` 的 "cancelled（用户请求）" 注记为准（`stale` 只盯 running，不覆盖此盲区）

## 与 specmodule 库的关系

- 薄层零逻辑：十个工具 = 库接口 1:1 映射（`query_run_status` / `build_timeline`+过滤 / `entry.build_module`→`Module.run`·`resume` / `query_value` / `store.list_modules` / `build_checkpoints`·`create_checkpoint`·`load_snapshot_summary`）
- 运行落盘 `<base_dir>/.specmodule/runs/<run_id>/{run.sqlite, status.json}`，跨进程可查
- 库 API 缺口直接改 sibling 仓库（`../SpecModule`），本仓库设计文档维护变更日志
- 协议：MCP stdio（HTTP 传输架构预留）；工具处理器与传输解耦
