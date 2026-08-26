# Repository Guidelines

## Project Overview

`SpecModule_mcp` is the **agent consumption channel** for the SpecModule LLM framework: an MCP server (protocol decided — MCP over stdio via FastMCP 1.x, HTTP transport reserved architecturally) that lets external agents launch and monitor specmodule runs. The library lives in the sibling repo `C:/Users/xingy/Desktop/开发/SpecModule` (PyPI package `specmodule`).

**Thin layer, zero business logic.** The library's query functions map 1:1 to MCP tools; `module_harness/query.py` was explicitly designed as the shared query layer for CLI/MCP/Web consumers. Import it, never reimplement. Anything that looks like logic belongs upstream in the library repo.

**Current state: ten tools live, real-world calibrated.** `run`/`status`/`peek`/`review`/`list_modules` + `checkpoints`/`checkpoint`/`resume`/`snapshot`/`cancel` are implemented, protocol-smoke-tested, and calibrated against a real agent client (线程隔离执行、cwd 入 sys.path、spec/tasklist dict|str 契约——见设计文档实测定标节). Suite: 62 tests green. Acceptance target: M2 PPT module — agent initiates runs and reviews them via MCP.

## Architecture & Data Flow

```
agent → MCP tool call → specmodule library (module_harness) → tickflow engine (tickflow-py)
                              │
                              └→ <base_dir>/.specmodule/runs/<run_id>/run.sqlite + status.json
```

Library interfaces → tool mapping (all verified in `../SpecModule/module_harness/`):

| Tool | Library call | Shape |
|---|---|---|
| status | `query_run_status(module_id, base_dir=None) -> ModuleStatus \| None` | `module_id, phase, status, tick, fireable, fired, outputs, node_states, error, updated_at` |
| peek | `query_value(module_id, path, *, base_dir=None) -> QueryValueResult \| None` | dot-path 寻址（`outputs.<node>.<key>` / `state.<node>.<key>`，整数段 = list 下标）；`{tick, value, found, available}`；未命中 `found=False` + available 键提示 |
| review | `build_timeline(module_id, base_dir=None) -> ReviewTimeline \| None` + `timeline_to_dict(tl) -> dict`; filters `filter_failed/filter_tick/filter_node` | `{module_id, latest_tick, entries: [{tick, node, status, output, error}]}`; entry status `ok\|failed\|aborted` |
| checkpoints | `build_checkpoints(module_id, base_dir=None) -> CheckpointList \| None` + `checkpoints_to_dict(cl)` | `{module_id, checkpoints: [{target, tick, kind, fired, label}]}`; `target` = direct resume arg (`"<tick>"` or `"manual:<label>"`) |
| run | `entry.build_module(spec, template_name\|tasklist, llm_client, …)` → `async run(max_ticks=100) -> list` | `template_name` XOR `tasklist` (else `ValueError`); returns tickflow firings |
| checkpoint | `create_checkpoint(module_id, label, *, tick=None, base_dir=None) -> dict` | `{label, tick, overwritten}`；label 自动补 `manual:` 前缀、覆盖同名；db 缺失/无快照/tick 不存在 → `KeyError` 带可用清单 |
| snapshot | `load_snapshot_summary(module_id, *, tick=None, base_dir=None) -> dict \| None` | `{tick, status, fireable, fired, outputs}`（outputs = 各节点最新值）；db 缺失/读失败 → None；无快照/tick 不存在 → `KeyError` |
| resume | 存档缺省：`ModuleInputStore(run_id).load_module_inputs()` + `tasklist_from_dict`；接线 `entry.build_module(review=False)` → `async Module.resume(rollback_to, max_ticks=100)` | target: tick 号或 `"manual:<label>"`（缺省最新）；unknown → `KeyError` with available list；输入全缺省走存档（不重翻译），显式传入重走翻译 |
| cancel | `RunManager.cancel`（任务级取消——`loop.call_soon_threadsafe(task.cancel)`，仅本服务器启动的运行） | phase → cancelled + error 注记 "cancelled（用户请求）"；早期阶段取消 phase 停中间态（已知边界，见设计文档） |
| module list | `store.list_modules(search=None, include_pip=True) -> dict[str, list[ModuleSource]]`（run 侧经 `resolve_module`+`discover_modules`） | `{name, kind: entry\|packed\|pip, version, description, path}`；同名多来源全量展示（查询展示定位——模块选择由用户指定） |

**Run lifecycle.** `Module.run()` is a coroutine that completes when the run finishes — no timeout/cancel API; `max_ticks` (default 100) is the only run limit, per-call LLM timeout is 60s. `status.json` phase machine: `idle → translating → reviewing → building → ready → running → done | aborted | cancelled`. A run tool that awaits `run()` blocks for the whole run — the `feed.py` polling pattern (`GET /feed.json?run_id=` composing status+timeline+checkpoints) is the reference for an async "launch → return run_id → poll status" design, and `feed.py` shows the exact JSON composition to mirror.

**Monitoring.** Progress rides runner hooks `hooks={"on_tick_start": cb(tick, fireable), "on_fire": cb(NodeState), …}` and `EventBus` typed events. Persistence is file-based and cross-process readable: `run.sqlite` (tables `snapshots`, `firings`, `checkpoints`, `module_inputs`; WAL) + `status.json`.

**Key constraints**
- `base_dir` defaults to `cwd` — an MCP server's cwd differs from the agent's; pass `base_dir` explicitly and consistently (one runs root per server).
- Failed runs write only `status.json` (no `run.sqlite`) — status tool must tolerate a run dir without sqlite.
- Single-writer per `run_id` (WAL) — serialize concurrent requests touching the same run.
- `llm_client` is REQUIRED for `Module`. Create once: `create_llm_client(LLMConfig.from_env(store_root=store.store_home()))`, reuse; or accept `--mock`-style mock clients for key-free smoke.
- `run_id`: Module default `mod_<8hex>`, SubModule `{name}_<6hex>`; consumers may supply their own (CLI `--run-id`).
- **不重复构建（统一 API 原则）**：同步完善 API 文档与 CLI 先行的目的就是统一 API——出现第二个消费端（本仓库/TUI/Web）时，共享逻辑收编进库（共享层函数/入口方法），消费端只留传输级薄映射；消费端代码里出现与 CLI 重复的接线/校验逻辑即为违规——要么本轮收编上游，要么记录偏差并排期收编。上游不是不可动，视情况而定：值得统一的改动直接改 sibling 库仓库（遵守其 AGENTS.md），api.md 补录、库仓库独立提交，发新版后同步依赖。
- **库 API 文档同步完善**：消费新的 specmodule API 时，同步补录 `../SpecModule/docs/references/api.md`（做到哪里写哪里，按消费增量生长）；文档变更在库仓库独立提交（`docs:` 前缀，遵循其 AGENTS.md），并在本仓库对应里程碑设计文档记录变更日志。

## Key Directories

- `C:/Users/xingy/Desktop/开发/SpecModule_mcp/` — this repo:
  - `specmodule_mcp/` — server package: `config.py` (`ServerConfig` + CLI args), `runner.py` (`RunManager` 后台任务注册表), `tools.py` (传输无关处理器——查询面 + 控制面处理器), `server.py` (FastMCP stdio 入口 + 工具注册)
  - `tests/` — 7 files / 62 tests（协议层冒烟走子进程 stdio 会话）
  - `skill.md` — MCP 服务器使用指南（实测定标契约，agent 客户端侧配套）
  - `roadmap.md`、`docs/superpowers/`（设计 spec + 实施计划，带日期过程记录）
- `C:/Users/xingy/Desktop/开发/SpecModule/` — the consumed library (read-only for this repo):
  - `module_harness/` — `query.py` (timeline/checkpoint queries), `status.py` (`ModuleStatus`), `module.py` (`Module` orchestrator), `submodule.py`, `store.py` (module store), `entry.py` (`ModuleEntry`/`discover_modules`), `loader.py`, `registry.py` (`HarnessRegistry`), `checkpoint.py`, `feed.py`, `outputfmt.py`, `cli.py` (18-subcommand `specmodule` CLI), `templates/builtin/*.json`
  - `llm/` — `config.py` (`LLMConfig.from_env`), `client.py` (`AnthropicClient`/`OpenAIClient`)
  - `docs/` — `concepts/SpecModule.md`, `references/cli-usage.md`, `guides/`, `dev/`
  - `example/`, `examples/` — demo modules (incl. M2 `ppt_writer`)
- Run artifacts (created at runtime): `<base_dir>/.specmodule/runs/<run_id>/`; module store: `$SPECMODULE_HOME` or `~/.specmodule/` (`modules/`, `manifests/`, `cache/`, `config.json`, `.env`, `rules.txt`).

## Development Commands

```bash
# install the library (the only dependency)
pip install specmodule
# or editable against the sibling checkout
pip install -e "../SpecModule"

# run tests
python -m pytest tests/ -q                  # this repo's suite (62 tests)
python -m pytest ../SpecModule/module_harness/tests/ -q -m "not smoke"   # library baseline (no LLM keys)
python -m pytest ../SpecModule/module_harness/tests/smoke/ -v -s         # real-LLM smoke (needs config.json + .env)

# run the server (stdio; launched by an MCP agent client; start from project root — entry modules import sibling packages)
specmodule-mcp --base-dir <运行根目录> --modules-dir <模块目录>
# equivalent dev form
python -m specmodule_mcp.server --base-dir <运行根> --modules-dir <模块目录>

# library CLI reference (mirror of the MCP tool semantics)
python -m module_harness.cli run --module <name> --spec '{"...": "..."}' --mock
python -m module_harness.cli status --run-id <id>
python -m module_harness.cli review --run-id <id>
```

Python ≥3.10 (library dev'd on 3.13). No lint/format/type tooling in this ecosystem — don't introduce any.

## Code Conventions & Common Patterns

- **Thin mapping**: one MCP tool = one library call + shape conversion. No validation beyond what the library raises, no caching, no parallel state — the library's run state is the single source of truth.
- `from __future__ import annotations` as first line; `@dataclass` models with `field(default_factory=...)`; typed public signatures; explicit `__all__` in `__init__.py`; Chinese docstrings (library convention).
- **Error handling** — mirror the library's split:
  - Queries **never raise**; missing/corrupt data → `None` → tool error result with the module_id.
  - Operations raise typed exceptions: `SpecValidationError(errors)`, `ConsistencyError(report)`, `ResumeError(errors)`, `KeyError` (resume target missing), `RuntimeError` (snapshot/checkpoint before build or with `persist=False`), `ValueError` (template/tasklist exclusivity, bad spec JSON), `LLMError` (infra failure → run ABORTED). Map each to a structured error result; include `str(e)` and, for `KeyError`/`ResumeError`, the available targets list.
- **Async**: all library entry points are `async` (`Module.run`, `SubModule.run`); handlers must `await`. CLI precedent: `asyncio.run()`.
- **Mock pattern** for key-free tests: `mock_llm.complete = AsyncMock(return_value=LLMResponse(content='{"ok": true}', usage={}, finish_reason="end_turn"))`.
- Spec is a free-form dict; resolution priority `--spec` inline > `--spec-file` > `entry.default_spec`. Two mutually exclusive channels: `--template <name>` (translator) or tasklist dict.
- Config: `LLMConfig.from_env()` fallback chain env → project root → store home; `config.json` holds provider/model registry only (no secrets; keys come from `api_key_env`-named env vars / `.env`).

## Important Files

- `roadmap.md` — the plan: tool list, protocol decision, acceptance criteria. Re-read before implementing.
- `skill.md` — MCP 服务器使用指南：十工具契约、标准工作流、最佳实践与陷阱（实测定标产物）。
- `../SpecModule/module_harness/query.py` — the shared query layer to import (timeline/checkpoint dict shapes).
- `../SpecModule/module_harness/feed.py` — reference JSON composition for a monitor/review endpoint.
- `../SpecModule/module_harness/status.py`, `module.py`, `store.py`, `entry.py` — status, run, module-discovery contracts.
- `../SpecModule/llm/config.py` — client bootstrap (`LLMConfig.from_env(store_root=store.store_home())`).
- `../SpecModule/docs/references/api.md` — 库面编程 API 参考（按消费增量生长，本仓库消费新 API 必须同步补录）；`cli-usage.md` — parameter semantics/exit codes for every operation; `docs/concepts/SpecModule.md` — design rationale.
- `../SpecModule/AGENTS.md` — sibling guidelines (architecture rules, gotchas); mirror its conventions.

## Runtime/Tooling Preferences

- **Python ≥3.10**, pip + setuptools; package manager: pip only (no uv/poetry in ecosystem).
- Runtime dep: `specmodule` (which pulls `tickflow-py` — imported as `tickflow`; import name ≠ package name).
- Protocol: MCP or ACP — check `roadmap.md`/decide before scaffolding the transport.
- No formatter/linter/type-checker configs anywhere in the ecosystem; keep it that way (stdlib + pytest only).
- API keys live in `.env` (gitignored); `config.json` never stores secrets.
- Sibling consumer repos (`SpecModule_tui/`, `SpecModule_webview/`) are the precedent for this repo's thin-consumer shape.

## Testing & QA

- **pytest** + `pytest-asyncio` (install manually — missing from library `requirements.txt`) + `unittest.mock` (`MagicMock`/`AsyncMock`). No pytest config, no coverage tooling, no thresholds — match that.
- Async tests: `@pytest.mark.asyncio`; group in `Test*` classes; files `test_<area>.py`.
- **Isolation pattern** (library convention, required): real run stores under `tmp_path` — `tmp_path/.specmodule/runs/<id>/run.sqlite` + `status.json` read back through the public query API; `monkeypatch` `SPECMODULE_HOME`/`SPECMODULE_PATH`/`cwd` for store tests. Never touch real `~/.specmodule`.
- Key-free tests use the mock-LLM pattern above; real-LLM tests get marked `smoke` (run separately with `-m "not smoke"` for the default suite).
- Verify end-to-end: mocked `Module.run` → assert `query_run_status`/`build_timeline` roundtrip through the actual tool handlers (exercises the exact surface agents will call).
- Library baseline before merging anything: `python -m pytest ../SpecModule/module_harness/tests/ -q -m "not smoke"`.
