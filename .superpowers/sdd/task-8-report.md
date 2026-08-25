# Task 8 报告：`server.py` FastMCP 入口 + 协议冒烟

**状态**：DONE_WITH_CONCERNS（见「自审发现」——brief 测试代码与已钉 mcp 1.x API 的一处不兼容，已最小适配）
**提交**：`5a00dc9b1d13535e110a24f4e0beeac87e81c678`（`feat: FastMCP stdio 入口 + 协议层冒烟（4 工具注册）`，仅含 brief 指定的两个文件）
**工作仓库**：C:/Users/xingy/Desktop/开发/SpecModule_mcp（main）

## 完成的步骤

### Step 1 — 创建 `tests/test_server.py`（TDD 红）
- 按 brief 逐字创建（`_call_text` 为 `async def`；`REPO_ROOT`/`LIB_MODULES` 路径；`StdioServerParameters` + `stdio_client`/`ClientSession` 用法；run/status/peek/review 四工具断言、error dict 断言、mock 端到端 roundtrip）。
- 一处必要的 API 适配：见「自审发现 1」。

### Step 2 — 运行测试确认失败（红）
命令：`python -m pytest tests/test_server.py -q`
- 首跑：`pydantic_core.ValidationError: StdioServerParameters.command  Input should be a valid string`（见自审发现 1）→ 适配后重跑。
- 适配后：`FAILED tests/test_server.py::test_protocol_smoke - McpError('Connection closed')`；子进程 stderr 明确输出 `No module named specmodule_mcp.server`（即 brief 预期的红：server 模块未实现，子进程立即退出 → 协议层 Connection closed）。

### Step 3 — 实现 `specmodule_mcp/server.py`
- 按 brief 逐字创建：`build_server(cfg) -> FastMCP` 注册 run/status/peek/review 四工具（docstring 逐字），`main(argv=None) -> int`（`ServerConfig.from_args` → `build_server` → `mcp.run(transport="stdio")`），`if __name__ == "__main__": sys.exit(main())`。
- 依赖的 `tools` 四函数签名 / `RunManager` / `ServerConfig` 均与 Task 6/7/4 产物一致（已核对 `tools.py`、`runner.py`、`config.py`）。
- console script `specmodule-mcp = "specmodule_mcp.server:main"` 已在 pyproject（Task 4）注册，无需改动。

### Step 4 — 运行测试确认通过（绿）
命令：`python -m pytest tests/test_server.py -q`
输出摘要：`. [100%]  1 passed in 1.36s`
完整协议 roundtrip 通过：子进程启动（editable 安装的 `python -m specmodule_mcp.server`）→ initialize → list_tools 含 run/status/peek/review → status 不存在 run 返回业务 error → run(mock) 接受 → status 轮询至 done → peek `outputs.B.summary == "mock"` → review 节点 {A, B}。

### Step 5 — 全量回归 + 提交
命令：`python -m pytest tests/ -q`
输出摘要：`............................. [100%]  29 passed in 2.72s`（= 既有 28 + 本任务 1，符合 brief 的计数说明；计划文档写的 18 为笔误）。

```bash
git add specmodule_mcp/server.py tests/test_server.py
git commit -m "feat: FastMCP stdio 入口 + 协议层冒烟（4 工具注册）"
```
提交哈希：`5a00dc9b1d13535e110a24f4e0beeac87e81c678`（2 files changed, 131 insertions(+)，均为新文件）。

## 每个测试命令及其输出摘要

| 步骤 | 命令 | 结果摘要 |
|---|---|---|
| 2 | `python -m pytest tests/test_server.py -q` | FAIL：先 ValidationError（command 类型，见发现 1）；适配后 `McpError('Connection closed')`，stderr 显示 `No module named specmodule_mcp.server` |
| 4 | `python -m pytest tests/test_server.py -q` | `1 passed in 1.36s` |
| 5 | `python -m pytest tests/ -q` | `29 passed in 2.72s` |

未运行 formatter/linter（按约束）。

## 自审发现

1. **brief 测试代码与已钉 mcp 1.x API 不兼容（唯一偏离，最小适配）**：brief 的 `StdioServerParameters(command=[sys.executable, "-m", "specmodule_mcp.server"], args=[...])` 把命令整体放进 `command` 列表。已钉/已装的 mcp 1.29.1（`mcp>=1.0,<2`）中 `command: str`（可执行文件），参数须放 `args: list[str]`——列表形式在构造参数时即触发 pydantic ValidationError，子进程根本无法启动，brief 自己的 Step 4 验收（1 passed、完整 roundtrip）在逐字代码下不可达。已核实 `mcp.StdioServerParameters is mcp.client.stdio.StdioServerParameters` 且 `stdio_client(server: StdioServerParameters)` 接受实例。**适配**：`command=sys.executable, args=["-m", "specmodule_mcp.server", "--base-dir", ..., "--modules-dir", ...]`——生成的子进程命令行与 brief 逐字意图完全一致（`python -m specmodule_mcp.server --base-dir <tmp> --modules-dir <LIB_MODULES>`），env 不变，测试可观察契约不变。其余测试代码（含 `_call_text`）与 brief 逐字一致。
2. **红→绿闭环完整**：红阶段子进程 stderr 即 brief 预期的 `No module named specmodule_mcp.server`；绿阶段 1 passed 覆盖完整协议 roundtrip。
3. **回归计数**：29 passed 与 brief 注记一致（28 既有 + 1 新增）。
4. `server.py` 与 brief 逐字一致；console script 入口复用已有 pyproject 注册，无需额外改动；HTTP 传输未启用（stdio 已满足本任务，docstring 注明「HTTP 传输预留」）。
