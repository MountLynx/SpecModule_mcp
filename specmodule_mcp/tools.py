"""传输无关工具处理器：run / status / peek / review / list_modules（薄封装，零业务逻辑）。

签名只用 JSON 可序列化参数、返回 JSON 可序列化 dict——不依赖 MCP SDK 类型。
"""

from __future__ import annotations

import json
import time
import uuid
from typing import Any

from llm.client import create_llm_client
from llm.config import LLMConfig
from llm.mock import MockLLMClient
from module_harness import HarnessRegistry, Module, discover_modules
from module_harness.events import EventBus
from module_harness.spec import Tasklist
from module_harness.status import query_run_status
from module_harness.store import list_modules, resolve_module, store_home
from module_harness.query import (
    build_timeline,
    filter_failed,
    filter_node,
    filter_tick,
    query_value,
    timeline_to_dict,
)
from module_harness.translator import TemplateLoader

from .config import ServerConfig
from .runner import RunManager


def _build_llm_client(mock: bool) -> Any:
    """--mock 用假客户端；否则从环境加载（失败提示 --mock）。"""
    if mock:
        return MockLLMClient()
    try:
        config = LLMConfig.from_env(store_root=store_home())
    except ValueError as e:
        raise ValueError(f"LLM 环境配置失败: {e}\n提示：可加 mock=true 免 key 冒烟")
    if not config.is_configured:
        raise ValueError("LLM 未配置 API key——请配置 config.json + .env，或加 mock=true")
    return create_llm_client(config)


def _resolve_entry(module: str) -> Any:
    """按库搜索链解析 entry 模块；packed 形态 MVP 不支持。"""
    src = resolve_module(module)
    if src is None:
        raise ValueError(f"模块 '{module}' 未找到")
    if src.is_packed:
        raise ValueError(f"模块 '{module}' 为 packed 形态——MVP 仅支持 entry 模块")
    entries = discover_modules(src.path.parent)
    entry = entries.get(module)
    if entry is None:
        raise ValueError(f"模块 '{module}' 入口解析失败")
    return entry


def _parse_json_arg(
    raw: dict[str, Any] | str | None, label: str
) -> dict[str, Any] | None:
    """归一化 spec/tasklist 参数：dict（MCP 原生对象）或 JSON 文本。

    FastMCP pre_parse_json 会把合法 JSON 字符串参数解析为原生类型，因此
    两种形态都可能到达；非 JSON 文本仍按字符串处理并报错。
    """
    if raw is None:
        return None
    if isinstance(raw, dict):
        return raw
    try:
        data = json.loads(raw)
    except json.JSONDecodeError as e:
        raise ValueError(f"{label} 不是合法 JSON: {e}")
    if not isinstance(data, dict):
        raise ValueError(f"{label} 必须是 JSON 对象")
    return data


def run_tool(
    manager: RunManager,
    cfg: ServerConfig,
    module: str,
    spec: dict[str, Any] | str | None = None,
    template: str | None = None,
    tasklist: dict[str, Any] | str | None = None,
    max_ticks: int = 100,
    run_id: str | None = None,
    mock: bool = False,
) -> dict[str, Any]:
    """异步发起运行：同步校验通过 → 后台 task → 立刻返回 run_id。"""
    if template and tasklist:
        return {"error": "ValueError: template 与 tasklist 互斥——只能二选一"}
    try:
        entry = _resolve_entry(module)
        spec_data = _parse_json_arg(spec, "spec")
        if spec_data is None:
            spec_data = entry.default_spec
        if spec_data is None:
            return {"error": "ValueError: 缺少 spec——请传 spec 或配置 default_spec"}
        template_name = template or entry.default_template
        if tasklist is None and template_name is None:
            return {"error": "ValueError: 缺少 template 或 tasklist——请至少传一个"}
        if tasklist is None and template_name not in entry.templates:
            available = ", ".join(sorted(entry.templates))
            return {"error": f"ValueError: 模板 '{template_name}' 未注册——可用: {available}"}
        tasklist_obj = None
        if tasklist is not None:
            data = _parse_json_arg(tasklist, "tasklist")
            tasklist_obj = Tasklist.from_json(data)
        llm_client = _build_llm_client(mock)
    except ValueError as e:
        return {"error": f"ValueError: {e}"}
    rid = run_id or f"mod_{uuid.uuid4().hex[:8]}"
    return manager.submit(rid, lambda: _execute_run(
        cfg, entry, spec_data, template_name, tasklist_obj,
        max_ticks, llm_client, rid,
    ))


async def _execute_run(
    cfg: ServerConfig,
    entry: Any,
    spec_data: dict[str, Any],
    template_name: str | None,
    tasklist_obj: Tasklist | None,
    max_ticks: int,
    llm_client: Any,
    rid: str,
) -> None:
    """后台执行：接线与库 CLI _cmd_run 一致 + base_dir 落盘。"""
    loader = TemplateLoader()
    for name, data in entry.templates.items():
        loader.register(name, data)
    event_bus = EventBus()
    if entry.build_registry is not None:
        registry = entry.build_registry(
            llm_client, None if tasklist_obj is not None else template_name, event_bus
        )
    else:
        registry = HarnessRegistry(llm_client=llm_client, event_bus=event_bus)
    # Module 二选一不变量：tasklist 覆盖时 template_name 置 None（同 CLI）
    mod = Module(
        spec=spec_data,
        template_name=None if tasklist_obj is not None else template_name,
        tasklist=tasklist_obj,
        llm_client=llm_client,
        event_bus=event_bus,
        template_loader=loader,
        module_id=rid,
        base_dir=cfg.base_dir,
        registry=registry,
        review_harness=entry.review_harness,
        modules=entry.submodules,
    )
    try:
        await mod.run(max_ticks=max_ticks)
    finally:
        mod.close()


def status_tool(manager: RunManager, cfg: ServerConfig, run_id: str) -> dict[str, Any]:
    """查询运行状态：query_run_status 全字段 + stale 提示。"""
    st = query_run_status(run_id, base_dir=cfg.base_dir)
    if st is None:
        err = manager.error(run_id)
        return {"error": err} if err else {"error": f"run not found: {run_id}"}
    out: dict[str, Any] = {
        "module_id": st.module_id,
        "phase": st.phase,
        "status": st.status,
        "tick": st.tick,
        "fireable": list(st.fireable),
        "fired": list(st.fired),
        "outputs": st.outputs,
        "node_states": st.node_states,
        "error": st.error,
        "updated_at": st.updated_at,
    }
    out["stale"] = (
        st.phase == "running"
        and (time.time() - st.updated_at) > cfg.stale_after_seconds
    )
    if st.error is None:
        bgerr = manager.error(run_id)
        if bgerr:
            out["error"] = bgerr
    return out


def peek_tool(
    cfg: ServerConfig,
    run_id: str,
    path: str,
    max_chars: int = 20000,
) -> dict[str, Any]:
    """细粒度查询：运行中 dict 特定键的当前值（dot-path 寻址）。"""
    res = query_value(run_id, path, base_dir=cfg.base_dir)
    if res is None:
        return {"error": f"run not found: {run_id}"}
    if not res.found:
        return {"error": f"path not found: {path}", "available": res.available}
    value = res.value
    truncated = False
    if max_chars is not None and value is not None:
        text = json.dumps(value, ensure_ascii=False, default=str)
        if len(text) > max_chars:
            value = text[:max_chars]
            truncated = True
    out: dict[str, Any] = {
        "run_id": run_id, "tick": res.tick, "path": path, "value": value,
    }
    if truncated:
        out["truncated"] = True
    return out


def review_tool(
    cfg: ServerConfig,
    run_id: str,
    tick: int | None = None,
    node: str | None = None,
    failed_only: bool = False,
) -> dict[str, Any]:
    """历史时间线（可选 tick/node/failed 过滤）。"""
    tl = build_timeline(run_id, base_dir=cfg.base_dir)
    if tl is None:
        return {"error": f"no timeline: {run_id}"}
    if tick is not None:
        tl = filter_tick(tl, tick)
    if node is not None:
        tl = filter_node(tl, node)
    if failed_only:
        tl = filter_failed(tl)
    return timeline_to_dict(tl)


def list_modules_tool() -> dict[str, Any]:
    """列出全部可用模块（完整搜索链，同名多来源全量展示；查询展示定位）。"""
    mods = list_modules()
    rows = []
    for name in sorted(mods):
        for src in mods[name]:
            rows.append({
                "name": src.name,
                "kind": src.kind,
                "version": src.version,
                "description": src.description,
                "path": str(src.path),
            })
    return {"modules": rows}
