# Task 9: 验收与收尾

> 来源：docs/superpowers/plans/2026-08-26-specmodule-mcp-mvp.md（Task 9）。
> 这是你的需求单——所有精确值以此为准。
> 注：Step 1 全量预期为 **29 passed**（计划文档写的 18 是计数笔误）；Step 5 为**用户侧**手工验收，本任务只做前置验证（console script 可用）。

**Files:**
- Modify: `roadmap.md`（勾选 run/status/review，标注 peek 为新增监控工具）
- Modify: `docs/superpowers/specs/2026-08-26-specmodule-mcp-mvp-design.md`（变更日志补实现状态）

**Interfaces:**
- Consumes: 全部前序任务产物（tools.py 四处理器、server.py、库 query_value/Module(base_dir)/llm.mock）

## Step 1: 本仓库全量测试

Run（本仓库根 `C:/Users/xingy/Desktop/开发/SpecModule_mcp`）：`python -m pytest tests/ -q`
Expected: PASS（29 passed）。

## Step 2: 库 baseline

Run（库根 `C:/Users/xingy/Desktop/开发/SpecModule`）：`python -m pytest module_harness/tests/ llm/tests/ -q -m "not smoke"`
Expected: 全绿。

## Step 3: 更新 roadmap.md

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

## Step 4: 更新设计文档变更日志状态 + 提交

`docs/superpowers/specs/2026-08-26-specmodule-mcp-mvp-design.md` 变更日志表 #1/#2/#3 每行尾追加 `（已实现）`，然后：

```bash
git add roadmap.md docs/superpowers/specs/2026-08-26-specmodule-mcp-mvp-design.md
git commit -m "docs: MVP 验收——roadmap 勾选 + 变更日志标记已实现"
```

## Step 5: console script 前置验证（用户侧手工验收的前置）

Run：`specmodule-mcp --help`
Expected: 输出 argparse 帮助（--base-dir / --modules-dir / --stale-after-seconds），退出码 0。验证 console script `specmodule-mcp` 已注册可用。
（完整的用户侧验收：用 MCP inspector 或 Claude Desktop 接入后 run(module="ppt_writer"|"summarizer", mock=true) → status/peek 轮询 → review 看时间线——由用户执行，本任务不代跑。）
