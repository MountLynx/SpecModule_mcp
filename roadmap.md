# SpecModule MCP 服务器（agent 形态）

> 生态项目之一。本目录是 SpecModule 的 **agent 消费通道**，独立于库仓库。

## 定位

把 specmodule 的执行 / 查询能力暴露给外部 agent（agent-first 落地）。
消费 `module_harness/query.py` 共享层，**薄层零逻辑**——query 函数映射为 MCP 工具，
不实现业务逻辑。

## 消费的库接口

| 库接口 | 暴露为 |
|--------|--------|
| `query_run_status` | status 工具 |
| `build_timeline / timeline_to_dict` | review 工具 |
| `Module` 运行 | run 工具 |
| `checkpoint`（snapshot/resume/rollback） | 快照/续跑 工具 |
| `discover_modules` / `ModuleEntry` | module 注册/发现 |

## 工具集路线图

- [x] **run** — 按 module + spec 发起运行（异步发起 + 后台执行）
- [x] **status** — 查询运行状态（含 stale 提示）
- [x] **review** — 历史时间线 + 过滤（复用 `build_timeline`）
- [x] **peek** — 细粒度查询运行中 dict 特定键当前值（新增，见设计文档）
- [x] **snapshot / resume / rollback** — 快照/回退/续跑（resume 合一：target 可选）
- [x] **cancel** — 取消本服务器运行中 run（任务级取消，Ctrl+C 同语义）
- [x] **module list** — 列出可用 module（查询展示；选择由用户指定）

## 协议选择

**已定：MCP**（stdio 传输，FastMCP 1.x——`mcp>=1.0,<2` 钉版本；HTTP 传输架构预留，处理器与传输解耦）。
原候选 ACP 弃用：生态成熟度与目标 agent 环境均以 MCP 为准。

## 验收

M2 PPT module 开发启动：agent 通过 MCP 发起运行与审阅。

**已验收（2026-08-27）**：`scripts/m2_acceptance.py` 经真实 stdio MCP 会话驱动
ppt_writer（M2 模块）三腿全绿——ppt_render 全链路（run → status 轮询 → peek →
review → checkpoints → checkpoint → snapshot → .pptx 产物机器校验）、控制链
（截断 → 存档缺省 resume → cancel 错误契约）、template_review 真实 DeepSeek 腿
（Opinion 节点真实调用，Reject 零写入 + 库仓库 git status 前后一致）。前置：
库根 `.env`/`config.json` + python-pptx；服务器以库根为 cwd 启动。

## 依赖

`specmodule` 库（`pip install specmodule`）。