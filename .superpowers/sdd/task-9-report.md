# Task 9 验收与收尾报告

> 日期：2026-08-26 ｜ 仓库：`C:/Users/xingy/Desktop/开发/SpecModule_mcp`（main 直接提交）
> 需求单：`.superpowers/sdd/task-9-brief.md`

## 状态：DONE

## Step 1 — 本仓库全量测试

**命令**（`C:/Users/xingy/Desktop/开发/SpecModule_mcp`）：`python -m pytest tests/ -q`

```
.............................                                            [100%]
29 passed in 2.78s
```

**结果**：✅ PASS（29 passed，与 brief 预期一致）

## Step 2 — 库 baseline 测试

**命令**（`C:/Users/xingy/Desktop/开发/SpecModule`，不提交库仓库）：`python -m pytest module_harness/tests/ llm/tests/ -q -m "not smoke"`

```
496 passed, 17 deselected, 9 warnings in 42.38s
```

**结果**：✅ 全绿。496 passed（non-smoke）+ 17 deselected（smoke）。注：brief 预估"500+ passed"，实际命令输出为 496 passed + 17 deselected（smoke 被 `-m "not smoke"` 排除，总量 513）；PytestUnknownMarkWarning 仅因 smoke mark 未注册，属既有库内情况，非本任务改动引入。

## Step 3 — roadmap.md 工具集路线图更新

`roadmap.md` 工具集路线图按 brief 内容替换：run / status / review / peek 勾选为 `[x]`（peek 标注"新增，见设计文档"），snapshot/resume/rollback 与 module list 保留 `[ ]`。已先读现有文件确认格式后替换。

## Step 4 — 设计文档变更日志 + 提交

`docs/superpowers/specs/2026-08-26-specmodule-mcp-mvp-design.md` 变更日志表 #1/#2/#3 行尾均追加 `（已实现）`（query_value 库侧实现 / Module base_dir 参数 / MockLLMClient 抽取，三行）。

**提交**：
```
git add roadmap.md docs/superpowers/specs/2026-08-26-specmodule-mcp-mvp-design.md
git commit -m "docs: MVP 验收——roadmap 勾选 + 变更日志标记已实现"
```

**提交哈希**：`b2a8b2cd1e630d07ed2f8d536dd31e3efe421580`（短哈希 `b2a8b2c`，2 files changed, 7 insertions(+), 6 deletions(-)）

## Step 5 — console script 前置验证

**命令**（`C:/Users/xingy/Desktop/开发/SpecModule_mcp`）：`specmodule-mcp --help`

```
usage: specmodule-mcp [-h] [--base-dir BASE_DIR] [--modules-dir MODULES_DIR]
                      [--stale-after-seconds STALE_AFTER_SECONDS]

options:
  -h, --help            show this help message and exit
  --base-dir BASE_DIR   运行根目录（默认 $SPECMODULE_BASE_DIR 或 cwd）
  --modules-dir MODULES_DIR
                        module 搜索目录（追加到库搜索链头部）
  --stale-after-seconds STALE_AFTER_SECONDS
                        status.stale 判定阈值（秒，默认 600）
```

**结果**：✅ 退出码 0；帮助输出含 `--base-dir` / `--modules-dir` / `--stale-after-seconds`，console script 注册可用。
（用户侧完整验收——MCP inspector/Claude Desktop 接入后 run(mock=true) → status/peek 轮询 → review 看时间线——按 brief 由用户手工执行，本任务不代跑。）

## 自审发现

1. **测试计数差异**：Step 2 实际 496 passed（+17 deselected），低于 brief 预估"500+"。系 brief 粗估（513 总量、496 non-smoke），非失败；命令退出码 0，全绿。
2. **smoke mark 未注册警告**：库中 `module_harness/tests/smoke/` 使用 `pytest.mark.smoke` 但无 `pytest.ini`/配置注册该 mark，产生 9 条 PytestUnknownMarkWarning。为库仓库既有状态，本任务仅运行不提交库仓库，未改动。
3. **docs 行内追加**：变更日志按 brief 要求"行尾追加（已实现）"，未重排表格列或改动其它内容；roadmap 未勾选项（snapshot/resume/rollback、module list）保持不变，符合 MVP 边界。
4. **未跑 formatter/linter**：按 brief 约束只跑指定测试命令。
