# SpecModule MCP

SpecModule 的 **agent 消费通道**：一个 MCP 服务器，把 specmodule 的执行 / 查询能力暴露给外部 agent——发起运行、监控进度、细粒度检查运行中变量、审阅历史时间线。

**薄层零逻辑**：库接口 1:1 映射为 MCP 工具，不实现业务逻辑；运行状态以库的落盘产物（`run.sqlite` + `status.json`）为唯一事实源，跨进程可查。库仓库见 [`../SpecModule`](../SpecModule)（PyPI 包 `specmodule`）。

## 工具集

| 工具 | 一句话 | 库接口 |
|---|---|---|
| `run` | 按 module + spec 异步发起运行（秒回 run_id，后台执行） | `Module.run` |
| `status` | 查询运行状态（phase/tick/outputs/stale 提示） | `query_run_status` |
| `peek` | 细粒度查询运行中 dict 特定键当前值（dot-path） | `query_value` |
| `review` | 历史时间线 + tick/node/failed 过滤 | `build_timeline` + 过滤 |
| `list_modules` | 列出可用模块（查询展示；选择由用户指定） | `store.list_modules` |

路线图剩余：`snapshot` / `resume` / `rollback`（见 [`roadmap.md`](roadmap.md)）。

## 架构

```
agent → MCP 工具调用（stdio）→ specmodule 库（module_harness）→ tickflow 引擎
                                    │
                                    └→ <base_dir>/.specmodule/runs/<run_id>/run.sqlite + status.json
```

- 处理器与传输解耦（`tools.py` 不依赖 MCP SDK 类型；HTTP 传输架构预留）
- 模块选择由用户人工指定掌控——`list_modules` 供查询展示，agent 不自主挑选

## 快速开始

```bash
pip install -e .            # 或 pip install specmodule-mcp

# 服务器（stdio，常驻被 agent 客户端拉起；从项目根启动——entry 模块依赖同项目包）
specmodule-mcp --base-dir <运行根目录> --modules-dir <模块目录>
# 等价开发形态
python -m specmodule_mcp.server --base-dir <运行根> --modules-dir <模块目录>
```

agent 客户端侧（以 MCP 配置为例）：

```json
{
  "mcpServers": {
    "specmodule": {
      "command": "specmodule-mcp",
      "args": ["--base-dir", "<运行根目录>", "--modules-dir", "<模块目录>"]
    }
  }
}
```

标准工作流：`run(module, spec, mock)` → `status(run_id)` 轮询至 `done/aborted`（或 `stale`）→ 运行中 `peek` 看关键变量 → 结束后 `review` 审阅时间线。完整契约与陷阱见 [`skill.md`](skill.md)。

## 测试

```bash
python -m pytest tests/ -q                                            # 本仓库套件（33 tests）
python -m pytest ../SpecModule/module_harness/tests/ -q -m "not smoke"  # 库基线
```

## 文档导航

- [`skill.md`](skill.md) — MCP 服务器使用指南：五工具契约、标准工作流、最佳实践与陷阱
- [`roadmap.md`](roadmap.md) — 工具集路线图、协议决策、验收标准
- [`docs/superpowers/`](docs/superpowers/) — 设计 spec 与实施计划（带日期过程记录）
- [`../SpecModule/docs/references/api.md`](../SpecModule/docs/references/api.md) — 库面编程 API 参考（按消费增量生长）
