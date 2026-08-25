# Task 3: 库 — `MockLLMClient` 移至 `llm/mock.py`

> 来源：docs/superpowers/plans/2026-08-26-specmodule-mcp-mvp.md（Task 3）。
> 这是你的需求单——所有精确值（签名、测试用例、代码）以此为准，逐字使用。

**Files:**
- Create: `../SpecModule/llm/mock.py`
- Modify: `../SpecModule/module_harness/cli.py`（删除类定义，改 import）
- Modify: `../SpecModule/llm/__init__.py`（导出 `MockLLMClient`）

**Interfaces:**
- Consumes: 现有 `MockLLMClient`（cli.py 内 10 行类，`async def complete(**kwargs) -> LLMResponse`）
- Produces: `llm.mock.MockLLMClient`（同名同行为）；`module_harness.cli.MockLLMClient` 仍可导入（re-import 兼容）；`llm.MockLLMClient` 新导出。MCP 服务器从 `llm.mock` 导入。

## Step 1: 创建 llm/mock.py 并改 cli.py

创建 `../SpecModule/llm/mock.py`：

```python
"""Mock LLM 客户端：--mock / 测试用假客户端（免 key 免网络）。"""

from __future__ import annotations

import json
from typing import Any

from .client import LLMResponse


class MockLLMClient:
    """通用假客户端：output_format=json_object 时返回宽松合法 JSON。

    翻译通道（script 翻译器）不经 LLM，天然可用；json_object 输出可通过
    OutputValidator；text 输出为占位文本。
    """

    async def complete(self, **kwargs: Any) -> LLMResponse:
        fmt = kwargs.get("output_format") or {}
        if fmt.get("type") == "json_object":
            content = json.dumps(
                {"result": "mock output", "summary": "mock", "issues": []}
            )
        else:
            content = "mock output"
        return LLMResponse(content=content)
```

`../SpecModule/module_harness/cli.py`：删除 `class MockLLMClient:` 整段（原 ~62-78 行，含 docstring 与 `complete`），在文件顶部 import 区追加：

```python
from llm.mock import MockLLMClient
```

`../SpecModule/llm/__init__.py`：`from .client import (...)` 之后追加 `from .mock import MockLLMClient`，`__all__` 追加 `"MockLLMClient"`。

## Step 2: 验证 CLI --mock 路径不回归

Run（库根）：`python -m pytest module_harness/tests/test_store_run.py example/test_ppt_cli.py -q`
Expected: PASS（这两个文件覆盖 CLI `--mock` 运行路径）。

## Step 3: 跑库 baseline + 提交

Run：`python -m pytest module_harness/tests/ llm/tests/ -q -m "not smoke"`
Expected: 全绿。

```bash
cd ../SpecModule
git add llm/mock.py llm/__init__.py module_harness/cli.py
git commit -m "refactor: MockLLMClient 移至 llm/mock.py（第二个消费者：MCP 服务器）"
```
