# 设计：module list 工具 + 库 API 参考文档

> 日期：2026-08-26　状态：已确认（用户逐项拍板）
> 范围：两个仓库——SpecModule_mcp（新工具）+ ../SpecModule（API 文档）

## 背景

MVP（run/status/peek/review）已完成并实测定标。roadmap 剩余两项中，本里程碑做 **module list**。
用户新增要求：同步完善库仓库的 API 文档，**做到哪里写哪里**——每消费一个库 API，就在文档里落一笔。

## 决策记录

- **定位：查询展示**。模块选择由用户人工指定掌控（SpecModule 设计理念：用户主导，agent 执行），
  agent 不自主发现/挑选模块。列表工具供人查看、agent 转述。
- **形态：最薄单工具**。只映射 `store.list_modules()`，不带 entry 富信息
  （templates/default_spec/spec_schema）——那是 agent 自主构造 run 参数的场景，与定位相悖。
  不做 `module_info` 第二工具（YAGNI）。

## 设计一：`list_modules` 工具（本仓库）

### 库调用（1:1，零组合）

`store.list_modules()` 默认参数即覆盖完整搜索链（modules-dir → cwd/modules →
$SPECMODULE_PATH → ~/.specmodule/modules → pip entry points）。`--modules-dir` 已由
`ServerConfig.apply_env()` 注入 `SPECMODULE_PATH` 头部，因此 **run 能解析到的模块就是列表里
能看到的**，两个工具天然一致。含 pip 来源；库内部对导入失败逐文件跳过、pip 枚举失败整源
跳过，均不抛错。

### 返回形状（镜像 CLI `list --json`）

```json
{
  "modules": [
    {"name": "ppt_writer", "kind": "entry",  "version": "",      "description": "…", "path": "…/modules/ppt_writer.py"},
    {"name": "demo_pack",  "kind": "packed", "version": "0.1.0", "description": "…", "path": "…/modules/demo_pack"}
  ]
}
```

- `kind`：`entry | packed | pip`——entry 可 run；packed/pip 现阶段 run 报明确错误，agent 据 kind 自知
- 同名多来源**全量展示**（库语义：不静默改名，解析按首项），按 name + priority 排序
- 空列表 → `{"modules": []}`，不是错误
- **无参数**（搜索/过滤 YAGNI）；**无错误路径**（库侧不抛，工具层无需映射）

### 落点

- `tools.py`：`list_modules_tool() -> dict`（无状态，不需要 manager/cfg）
- `server.py`：注册为第五个工具 `list_modules`
- `skill.md`：补契约节；`roadmap.md`：勾掉 module list 项

## 设计二：库 API 参考文档（../SpecModule）

### 现状与缺口

库仓库 `docs/references/` 只有 CLI/语法/集成三篇，**编程 API 无独立参考**；
`guides/embedding.md` 仅覆盖最小嵌入形态。MCP 仓库作为库面消费者，已消费约 15 个 API，
正好构成文档首批内容。

### 新文档：`docs/references/api.md`

- **分层**：参考层（面向查询），进 `docs/README.md` 正式索引（维护契约：新增文档必须同步索引）
- **结构**：按模块分节——`module_harness.query` / `module_harness.store` / `module_harness.entry` /
  `module_harness.status` / `Module 运行` / `llm 引导`，每 API 一行签名 + 行为要点
- **首批内容 = MCP 仓库已消费面**：
  - query：`build_timeline` / `timeline_to_dict` / `filter_tick` / `filter_node` / `filter_failed` / `query_value`
  - store：`list_modules`（本里程碑新增消费）/ `resolve_module` / `store_home`
  - entry：`discover_modules` / `ModuleEntry` 字段
  - status：`query_run_status` / `ModuleStatus` 字段
  - 运行：`Module(spec, template_name|tasklist, llm_client=REQUIRED)` / `await run(max_ticks=100)`
  - llm：`create_llm_client` / `LLMConfig.from_env` / `MockLLMClient`
- **增长契约（做到哪里写哪里）**：后续里程碑（如 snapshot/resume/rollback）消费新 API 时，
  同步在该文档补节——写入本仓库后续里程碑的设计文档作为标准检查项

### 库仓库提交

独立 commit 于 `../SpecModule`（遵循其 AGENTS.md 约定）；本仓库设计文档记录变更日志条目。

## 测试

- `tests/test_tools_list_modules.py`（沿用现有隔离模式）：
  - tmp_path 建 entry 模块（`<name>.py` 声明 `entry = ModuleEntry(...)`）+ packed 目录（`module.json`），
    monkeypatch 搜索路径 → 断言行内容（name/kind/description/path）与排序
  - 空搜索路径 → `{"modules": []}`
  - 无 pip 模块环境 → 不炸，pip 来源缺席
  - 同名 entry + packed → 两行全量展示
- 库基线：`python -m pytest ../SpecModule/module_harness/tests/ -q -m "not smoke"`（文档变更应保持绿）

## 非目标

- `module_info` 详情工具、entry 富信息附带（与"人工指定"定位相悖）
- 搜索/过滤参数
- packed/pip 模块的 run 支持（独立里程碑）
- API 文档一次性全量覆盖库面（只写已消费面，增量生长）

## 变更日志（库仓库）

- 2026-08-26 `../SpecModule` `beaea7e`：新建 `docs/references/api.md`（编程 API 参考首建，
  首批 = MCP 消费面）+ `docs/README.md` 索引同步。纯文档，无代码变更。
