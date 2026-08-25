# Task 2 报告：库 — `Module(base_dir=...)` 落盘位置可控

- 状态：DONE_WITH_CONCERNS（brief 对调用点数量的描述与代码实际不符，已按 brief 自身指令"改完确认无遗漏"补全，见自审）
- 提交：`3aaaba6b444b600e8dd666777e8543d654742d13`
- 提交信息：`feat: Module(base_dir=...) 落盘位置可控（MCP --base-dir 依赖）`
- 提交内容：`module_harness/tests/test_base_dir.py`（新增）+ `module_harness/module.py`（修改），2 files changed, 68 insertions(+), 12 deletions(-)

## 完成的步骤

1. **读 brief**：`task-2-brief.md` 全文。
2. **Step 1 写失败测试**：创建 `C:/Users/xingy/Desktop/开发/SpecModule/module_harness/tests/test_base_dir.py`（内容与 brief 逐字一致）。
3. **Step 2 确认失败**：
   - 命令：`python -m pytest module_harness/tests/test_base_dir.py -q`（库根）
   - 输出摘要：`1 failed, 1 passed` — `FAILED test_base_dir_persists_under_base - TypeError: Module.__init__() got an unexpected keyword argument 'base_dir'`（与 brief 预期完全一致；`test_default_stays_cwd` 本就通过，符合预期）。
4. **Step 3 实现 base_dir**：按 brief 代码块逐字修改 `module.py`：
   - `_persist_dir(module_id, base_dir=None)` / `_status_path(module_id, base_dir=None)`：`(base_dir or Path.cwd()) / ".specmodule" / "runs" / ...`
   - `__init__` 签名：`module_id` 之后插入 `base_dir: Path | None = None,`
   - 构造体：`self.module_id = ...` 之后追加 `self._base_dir = base_dir or Path.cwd()`
   - `_write_phase`：`_status_path(self.module_id, self._base_dir)`
   - `_build_runner_async`：`SqliteBackend(_persist_dir(self.module_id, self._base_dir)) if self.persist else NullBackend()`
   - **补全遗漏调用点**（见自审 1）：`list_checkpoints`、`resume` 的 `_persist_dir(...)` 与 `_archive_module_inputs`、`resume` 的 `ModuleInputStore(...)` 均补传 `self._base_dir`。
   - grep 复核：`_persist_dir(` / `_status_path(` / `ModuleInputStore(` 全部 6 个调用点均携带 `self._base_dir`，无遗漏。
5. **Step 4 确认通过**：`python -m pytest module_harness/tests/test_base_dir.py -q` → `2 passed in 0.17s`。
6. **Step 5 baseline**：`python -m pytest module_harness/tests/ llm/tests/ -q -m "not smoke"`（库根）→ `496 passed, 17 deselected, 9 warnings in 42.08s`。全绿。9 warnings 均为既有 `PytestUnknownMarkWarning`（smoke mark 未注册），与本次改动无关。
7. **Step 6 提交**：`git add module_harness/tests/test_base_dir.py module_harness/module.py && git commit -m "feat: Module(base_dir=...) 落盘位置可控（MCP --base-dir 依赖）"` → `3aaaba6`。

## 自审发现

1. **brief 对调用点数量的描述与现状不符（已处理）**：brief 称"module.py 中 `_persist_dir`/`_status_path` 只有这两处调用点（`_write_phase` 与 `_build_runner_async`）"，但实际代码有 4 处持久化路径调用点：`_status_path` 1 处（`_write_phase`）+ `_persist_dir` 3 处（`_build_runner_async`、`list_checkpoints`、`resume`），另有 2 处 `ModuleInputStore(...)` 构造（`_archive_module_inputs`、`resume`），其构造器 `checkpoint.py` 早已支持 `base_dir`。若只改 brief 点名的两处，`base_dir` 模式下 `run()` 写 `<base_dir>` 而 `resume()`/`list_checkpoints()` 读 cwd，跨进程续跑/查询会静默错位。故按 brief 自身指令"改完确认无遗漏"，将全部 6 处调用点统一传 `self._base_dir`。默认值 `base_dir=None` 时 `_base_dir = Path.cwd()`，行为与改前逐字节一致，baseline 全绿验证无回归。
2. **测试覆盖**：brief 的两个测试覆盖 run() 的 status.json/run.sqlite 落盘位置与默认 cwd 行为；`resume`/`list_checkpoints`/`ModuleInputStore` 的 base_dir 透传无新增用例（roadmap 中 resume 尚未勾选，属后续特性），靠 baseline 保证默认路径无回归。若需要，可在后续任务补 resume+base_dir 的测试。
3. **未触碰**：仓库内其它脏文件（docs/dev/progress/module-roadmap.md、docs/references/cli-usage.md、requirements.txt、example/ppt_writer* 等）为他人/他任务的工作，未纳入本次提交。
