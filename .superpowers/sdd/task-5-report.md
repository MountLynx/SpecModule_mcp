# Task 5 报告：`runner.py` 后台任务注册表

- 执行者：ImplTask5Runner
- 日期：2026-08-26
- 状态：DONE

## 完成的步骤

### Step 1 — 创建 `tests/test_runner.py`
- 按 brief 逐字创建 `tests/test_runner.py`，含 4 个用例：
  1. `test_submit_returns_run_id_and_executes` — submit 返回 `{"run_id", "accepted": True}` 且 factory 被执行
  2. `test_duplicate_running_rejected` — 同 run_id 未完成时返回 `{"error": "already running: r1"}`
  3. `test_error_captured` — task 内异常被捕获，`error("r1") == "ValueError: boom"`
  4. `test_finished_allows_resubmit` — 完成后可再次提交同 run_id

### Step 2 — 运行测试确认失败（TDD 红灯）
- 命令：`python -m pytest tests/test_runner.py -q`
- 结果：FAIL（符合预期）— collection 阶段 `ImportError: No module named 'specmodule_mcp.runner'`（runner.py 尚不存在），1 error，0.15s。

### Step 3 — 实现 `specmodule_mcp/runner.py`
- 按 brief 逐字创建 `specmodule_mcp/runner.py`：
  - `RunManager`：`submit(run_id, factory) -> dict` 同步校验后 `asyncio.create_task` 立即返回 run_id；同 run_id 未完成 → `{"error": "already running: <id>"}`
  - `error(run_id) -> str | None`：task 内捕获的异常信息
  - `_execute`：`CancelledError` 重抛（不记 error），其他异常记入 `_errors` 并 `log.exception`
  - 状态唯一来源是磁盘（run.sqlite + status.json），task 不保存结果

### Step 4 — 运行测试确认通过（TDD 绿灯）
- 命令：`python -m pytest tests/test_runner.py -q`
- 结果：PASS — `4 passed in 0.17s`

### Step 5 — 提交
- 命令：`git add specmodule_mcp/runner.py tests/test_runner.py && git commit -m "feat: RunManager 后台任务注册表（单写者 + 异常捕获）"`
- 提交哈希：`800355083d923e365f91b8060034af395b7762ec`（main，2 files changed, 108 insertions(+)，两个文件均为新建）

## 测试命令输出摘要

| 步骤 | 命令 | 结果 |
|---|---|---|
| Step 2 | `python -m pytest tests/test_runner.py -q` | FAIL — ImportError: No module named 'specmodule_mcp.runner'（1 error during collection） |
| Step 4 | `python -m pytest tests/test_runner.py -q` | PASS — `.... [100%] 4 passed in 0.17s` |

## 提交哈希

- `800355083d923e365f91b8060034af395b7762ec`
- 提交信息：`feat: RunManager 后台任务注册表（单写者 + 异常捕获）`

## 自审发现

1. 代码与测试均逐字取自 brief，无任何改动；未运行 formatter/linter（遵守约束）。
2. TDD 流程完整：红灯（ImportError）→ 绿灯（4 passed）。
3. 设计核对：
   - 单写者语义：`submit` 在 event loop 中同步执行，检查与写入之间无 `await` 点，无竞态。
   - `CancelledError` 在 `_execute` 中重抛且不记 error，符合 brief 要求（`test_duplicate_running_rejected` 依赖此行为：取消不会污染 error 表）。
   - `test_duplicate_running_rejected` 中 `t.cancel()` 后测试结束，取消的 task 由事件循环自然清理，无泄漏告警。
4. 观察（非缺陷，超出本任务范围，供后续任务参考）：
   - `_errors[run_id]` 在 run 完成后不清理：若 run_id 复用时新 run 成功，旧 error 条目会残留（新异常会覆盖，成功不会清除）。按 brief 设计"状态唯一来源是磁盘"，此处内存表仅作任务生命周期辅助，后续任务（status/disk 落盘）可决定是否同步清除。
   - `_tasks[run_id]` 中的已完成 task 不会主动移除（但 `done()` 检查使其不影响 resubmit 语义）。
