# Task 3 报告：库 — `MockLLMClient` 移至 `llm/mock.py`

- 状态：DONE
- 提交哈希：`4d26454`（库仓库 `C:/Users/xingy/Desktop/开发/SpecModule`，main 分支直提）
- 提交信息：`refactor: MockLLMClient 移至 llm/mock.py（第二个消费者：MCP 服务器）`

## 完成的步骤

### Step 1：创建 llm/mock.py 并改 cli.py / llm/__init__.py

1. **创建 `llm/mock.py`**（brief 代码逐字）：`MockLLMClient`（`async def complete(**kwargs) -> LLMResponse`），含模块 docstring、`from __future__ import annotations`、`import json`、`from typing import Any`、`from .client import LLMResponse`。
2. **`module_harness/cli.py`**：
   - grep 定位 class 精确行号（原 62–78 行）后删除整段（类 docstring + `complete` 方法）。
   - import 区追加 `from llm.mock import MockLLMClient`（置于 `from llm import LLMConfig, create_llm_client` 之后，与既有 llm 导入分组一致）。
   - **自审清理**：原 `from llm.client import LLMResponse` 在类删除后成为悬空导入（grep 确认 cli.py 中 LLMResponse 仅剩 import 行与类内使用点），一并移除，符合"纯搬移重构、不留死代码"。
3. **`llm/__init__.py`**：`from .client import (...)` 之后追加 `from .mock import MockLLMClient`；`__all__` 按既有习惯（镜像导入顺序）在 `"create_llm_client"` 之后追加 `"MockLLMClient"`。

### Step 2：验证 CLI --mock 路径不回归

命令（库根）：`python -m pytest module_harness/tests/test_store_run.py example/test_ppt_cli.py -q`

输出摘要：`7 passed in 1.36s` → **PASS**

### Step 3：库 baseline + 提交

命令（库根）：`python -m pytest module_harness/tests/ llm/tests/ -q -m "not smoke"`

输出摘要：`496 passed, 17 deselected, 9 warnings in 42.08s` → **全绿**

- 17 deselected = smoke 用例（`-m "not smoke"` 预期排除）。
- 9 条 warning 均为既有 `PytestUnknownMarkWarning`（`pytest.mark.smoke` 未注册），与本次改动无关。

提交（库根，按 brief 的 add 清单与提交信息）：

```bash
git add llm/mock.py llm/__init__.py module_harness/cli.py
git commit -m "refactor: MockLLMClient 移至 llm/mock.py（第二个消费者：MCP 服务器）"
```

结果：`[main 4d26454]`，3 files changed, 29 insertions(+), 19 deletions(-)，`llm/mock.py` 新建。仓库中其余未提交文件（`docs/...`、`requirements.txt`、`example/ppt_writer*` 等）为其他并行任务/既有工作，未纳入本次提交。

## 自审发现

1. **三条导入路径一致且行为不变**（额外验证）：
   - `from llm.mock import MockLLMClient`、`from llm import MockLLMClient`、`from module_harness.cli import MockLLMClient` 三处解析为同一类（re-import 兼容达成）。
   - 行为快照：`output_format={'type': 'json_object'}` → `{"result": "mock output", "summary": "mock", "issues": []}`；默认 text → `mock output`。与搬移前一致。
2. **悬空导入清理**：`module_harness/cli.py` 删除类后 `from llm.client import LLMResponse` 无剩余使用点（grep 确认），已移除——属 brief 未显式要求但符合"纯搬移"意图的清理，报告备案。
3. **`llm/__init__.py` 排序习惯**：现有 `__all__` 镜像 import 语句顺序（非字母序），故 `MockLLMClient` 追加在 `"create_llm_client"` 之后末尾，不破坏既有习惯。
4. **遗留告警（非本次引入）**：`smoke` mark 未在 pytest 配置注册产生 PytestUnknownMarkWarning（9 条，仅 smoke 目录文件），与本次改动无关。
5. 未运行 formatter/linter（按约束），仅跑 brief 指定的两条测试命令。
