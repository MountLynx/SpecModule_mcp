# Task 6 报告：`tools.py` — run + status

- 状态：DONE
- 提交：`3f48baa`（`feat: run/status 工具处理器（异步发起 + 状态查询 + stale）`）
- 测试：`python -m pytest tests/test_tools_run_status.py -q` → **11 passed**（brief 写的是 10 passed，见自审发现）

## 完成的步骤

1. **读 brief**：`.superpowers/sdd/task-6-brief.md`（365 行 + 末尾，全部读完；代码块经 raw 读取确认无省略，`…` 仅为 read 工具截断标记）。
2. **环境预检**（在动手前确认依赖就绪）：
   - 库侧 Task 1-3 产物已就位：`llm.mock.MockLLMClient`、`llm.config.LLMConfig`、`llm.client.create_llm_client`、`module_harness.status.query_run_status`、`module_harness.store.resolve_module/store_home`、`module_harness.spec.Tasklist`、`module_harness.translator.TemplateLoader`、`module_harness.events.EventBus`、`Module(..., base_dir=...)` 均可导入且签名匹配 brief 接口。
   - 真实库 fixture 存在：`C:/Users/xingy/Desktop/开发/SpecModule/examples/tutorial/modules/summarizer.py`（单文件 entry 模块），`resolve_module('summarizer')` + `discover_modules` 可解析出 entry（`default_spec`/`default_template='summarize'`/`templates={'summarize'}`/`build_registry`/`review_harness=None`/`submodules={}` 与测试假设一致）。
   - 环境说明：`pip show specmodule` 的 editable 指向 `C:\Users\xingy\Desktop\开发\SpecModule`，`llm`/`module_harness` 从该路径导入成功；`specmodule` 顶层包不存在（库是扁平多包布局），与任务无关。
3. **Step 1**：逐字创建 `tests/conftest.py`（`cfg` + `modules_path` fixtures）与 `tests/test_tools_run_status.py`（11 个测试用例）。
4. **Step 2（红）**：`python -m pytest tests/test_tools_run_status.py -q`
   - 输出摘要：collection 阶段报 `ImportError: cannot import name 'tools' from 'specmodule_mcp'`（`specmodule_mcp/tools.py` 不存在；与 brief 预期的 `ModuleNotFoundError` 同根因——文件缺失），1 error，测试中断。
5. **Step 3**：逐字创建 `specmodule_mcp/tools.py`（`run_tool` / `status_tool` / `_execute_run` / `_build_llm_client` / `_resolve_entry` / `_parse_json_arg`）。
6. **Step 4（绿）**：`python -m pytest tests/test_tools_run_status.py -q`
   - 输出摘要：`11 passed in 0.71s`。含：mock 冒烟提交→done + `outputs["B"]["summary"] == "mock"`、自定义 spec/template、5 个同步校验错误路径、重复提交拒绝、status not found、stale 判定（旧 running → stale=True / 新 running → stale=False）。
7. **Step 5**：`git add specmodule_mcp/tools.py tests/conftest.py tests/test_tools_run_status.py && git commit -m "feat: run/status 工具处理器（异步发起 + 状态查询 + stale）"` → `3f48baa`（3 files changed, 314 insertions）。工作树仅剩未跟踪的 `.superpowers/`（需求单/报告目录，按约定不入库）。

## 自审发现

- **brief 的 "10 passed" 与测试文件实际用例数不一致**：brief Step 1 给定的测试文件逐字包含 11 个测试函数（3 个 sync 校验错误 + 2 个 stale + status not found + 3 个 asyncio 冒烟 + 重复提交 + bad tasklist = 11），而 Step 4 期望写的是 10 passed。代码逐字使用 brief，实际为 11 passed。属计划文档计数笔误，不影响验收。
- **红阶段错误类型与 brief 描述略异**：brief 预期 `ModuleNotFoundError: No module named 'specmodule_mcp.tools'`，实际为 `ImportError: cannot import name 'tools' from 'specmodule_mcp'`（本仓库包已存在，缺的是子模块文件）。同根因（tools.py 缺失），TDD 红阶段语义成立。
- 实现按 brief 逐字落地，未做任何改写；未运行 formatter/linter（按约束）；除 brief 指定命令外未运行其他测试。
