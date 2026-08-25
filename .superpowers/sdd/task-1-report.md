# Task 1 报告：库 — `query_value` 细粒度查询

- 状态：DONE_WITH_CONCERNS（brief 测试存在一处必然失败的缺陷，已最小修复，见「自审发现」）
- 提交：`f6f99122ca43415aa505415814a1c726392a6e49`（main，3 files changed, 147 insertions）
- 提交信息：`feat: query_value 细粒度查询（MCP peek 库侧实现）`

## 完成的步骤

| 步骤 | 内容 | 结果 |
|---|---|---|
| Step 1 | 创建 `module_harness/tests/test_query_value.py`（brief 逐字） | 完成 |
| Step 2 | `python -m pytest module_harness/tests/test_query_value.py -q`（TDD 红灯） | FAIL：`ImportError: cannot import name 'QueryValueResult' from 'module_harness.query'`（与 brief 预期一致，pytest: 1 error in 0.22s） |
| Step 3 | `query.py` 末尾追加 `QueryValueResult` / `_ROOT_FIELDS` / `_resolve_path` / `query_value`（brief 逐字）；`__init__.py` 的 `from .query import (...)` 与 `__all__` 同步追加 `QueryValueResult, query_value` | 完成 |
| Step 4 | `python -m pytest module_harness/tests/test_query_value.py -q` | PASS：**7 passed in 0.30s**（首次运行 1 failed / 6 passed，见自审发现 #1，修复后 7 passed） |
| Step 5 | baseline：`python -m pytest module_harness/tests/ llm/tests/ -q -m "not smoke"` | 全绿：**494 passed, 17 deselected, 9 warnings in 42.37s** |
| Step 6 | `git add module_harness/tests/test_query_value.py module_harness/query.py module_harness/__init__.py && git commit -m "feat: query_value 细粒度查询（MCP peek 库侧实现）"` | `f6f99122ca43415aa505415814a1c726392a6e49` |

## 测试命令及输出摘要

1. **Step 2（预期失败）**：`python -m pytest module_harness/tests/test_query_value.py -q`
   → `ImportError: cannot import name 'QueryValueResult' from 'module_harness.query'`，`pytest: 1 error in 0.22s`，exit code 2。
2. **Step 4（预期通过）**：`python -m pytest module_harness/tests/test_query_value.py -q`
   → 修复前 `1 failed, 6 passed in 0.41s`（见自审 #1）；修复后 `7 passed in 0.30s`。
3. **Step 5（baseline）**：`python -m pytest module_harness/tests/ llm/tests/ -q -m "not smoke"`
   → `494 passed, 17 deselected, 9 warnings in 42.37s`。9 个 warnings 均为 `PytestUnknownMarkWarning: Unknown pytest.mark.smoke`（仓库既有状态，smoke 测试文件自身，与本改动无关）。

## 自审发现

1. **（已修复）brief 测试缺陷——断言对任何实现都不可能通过**：`test_missing_path_reports_available` 中对 `res.available` 调用 `sorted()`，但期望列表写作 `["error", "fired", "fireable", ...]`——`sorted()` 结果必然为 `"fireable"` 先于 `"fired"`（字典序 'a' < 'd'），因此该断言无论实现如何都无法通过，与 brief Step 4 验收「7 passed」直接冲突。已核实计划文档 `docs/superpowers/plans/2026-08-26-specmodule-mcp-mvp.md` 第 100-103 行同文本，属上游源头缺陷而非转写错误。**最小修复**：将期望列表调整为正确排序 `["error", "fireable", "fired", "outputs", "phase", "state", "status", "tick", "updated_at"]`（仅交换 `fired`/`fireable` 两项，测试意图不变：未命中根键时列出全部可用顶层字段）。实现代码保持 brief 逐字，未改动。
2. `query.py` 头部已导入 `dataclass`/`field`、`Path`、`Any`（`from __future__ import annotations` 亦在），无需补 import，实现按 brief 原样追加在 `timeline_to_dict` 之后。
3. `__init__.py` 两处导出（import 括号内 + `__all__`）均按仓库既有排序约定插入 `QueryValueResult`（Q 位于 C 与 R 之间）与 `query_value`（q 位于 filter_* 与 timeline_to_dict 之间），两列表保持一致。
4. 未跑 formatter/linter；未跑项目级全量测试（仅执行 brief 指定的 baseline 命令）；未创建任务要求之外的任何文件。
