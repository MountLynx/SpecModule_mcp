# Task 7 报告：tools.py — peek + review

状态：DONE

## 完成的步骤

1. **Step 1** — 创建 `tests/test_tools_peek_review.py`（代码逐字取自 brief，7 个异步测试）。
2. **Step 2** — 运行新测试，确认失败（`AttributeError: module 'specmodule_mcp.tools' has no attribute 'peek_tool'` / `'review_tool'`）。
3. **Step 3** — 修改 `specmodule_mcp/tools.py`：
   - import 区追加 `from module_harness.query import (build_timeline, filter_failed, filter_node, filter_tick, query_value, timeline_to_dict)`；
   - 文件末尾追加 `peek_tool` 与 `review_tool`（代码逐字取自 brief）；既有函数（run_tool / status_tool 等）未改动。
4. **Step 4** — 运行新测试，确认通过（7 passed）。
5. **Step 5** — 全量回归，通过（28 passed）。
6. **Step 6** — git add + commit。

## 测试命令与输出摘要

| 步骤 | 命令 | 输出摘要 |
|---|---|---|
| Step 2 | `python -m pytest tests/test_tools_peek_review.py -q` | `7 failed in 0.81s` — 全部因 AttributeError 失败（peek_tool / review_tool 不存在），符合 TDD 预期 |
| Step 4 | `python -m pytest tests/test_tools_peek_review.py -q` | `7 passed in 0.71s` |
| Step 5 | `python -m pytest tests/ -q` | `28 passed in 1.44s` |

## 提交

- 哈希：`55b9cafaa94d60e4513b55af76b292b1af9c54e8`（短：`55b9caf`）
- 信息：`feat: peek/review 工具处理器（细粒度查询 + 时间线审阅）`
- 变更：`specmodule_mcp/tools.py`（+93）、`tests/test_tools_peek_review.py`（新增，+42），共 2 files changed, 135 insertions

## 自审发现

1. **全量回归数量与 brief 预期不符**：brief 预期 18 passed（Task 6 的 11 + 本任务 7），实际 **28 passed**。原因是计划计数只覆盖 `tests/test_tools_run_status.py`（11）与本任务（7），遗漏了既有 `tests/test_config.py`（6）与 `tests/test_runner.py`（4）。全部通过，无回归；属计划文档计数偏差，非实现问题。
2. **代码逐字核对**：测试文件与 tools.py 追加代码均与 brief 逐字一致（仅缩进/空行保持文件既有风格），未引入额外逻辑或别名。
3. **依赖确认**：`module_harness.query` 的 6 个符号（Task 1 的 `query_value` 及既有 query.py 的 5 个）均存在且可导入；`cfg.base_dir` 用于落盘寻址，与 Task 2 base_dir 契约一致。
4. **未命中语义验证**：`peek_tool` 未知 run → `{"error": "run not found: …"}`；路径未命中 → `{"error": "path not found: …", "available": […]}`；`review_tool` 未知 run → `{"error": "no timeline: …"}`，均由测试覆盖。
5. **未跑 formatter/linter**（按约束）；只运行了 brief 指定的 pytest 命令。

## 修复报告（Task 7 复审修复：tick 过滤分支测试覆盖）

- 命令：`python -m pytest tests/test_tools_peek_review.py -q` → `7 passed in 0.73s`
- 命令：`python -m pytest tests/ -q` → `28 passed in 1.48s`
- 提交：`231203c` — `test: 补 review_tool tick 过滤与组合过滤覆盖`（tests/test_tools_peek_review.py +9）
- 说明：在 `test_review_shape_and_filters` 的 failed 断言后追加 tick 过滤断言（entries 全部为该 tick、latest_tick 重算）与组合过滤断言（tick+node+failed_only 交集语义，B 恒 ok → 空）。全量 28 passed，无回归。
