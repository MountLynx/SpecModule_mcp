"""M2 验收驱动：ppt_writer 模块经 MCP stdio 服务器全链路真实运行。

用法::

    python scripts/m2_acceptance.py

前置条件（缺一即明确报错退出）：
- 库仓库根（../SpecModule）存在 ``.env``（DEEPSEEK_API_KEY）与 ``config.json``
  （真实 LLM 引导：服务器以库根为 cwd 启动，LLMConfig 回退链项目根命中）
- python-pptx 已安装（渲染 command 子进程依赖）

三条验收腿：
  A   ppt_render 全链路（真实客户端引导；渲染路径零 LLM）：
      list_modules → run → status 轮询 → peek → review → checkpoints →
      checkpoint → snapshot → 产物 .pptx 机器校验（zip 结构 + 页数）
  A2  控制链（截断 → 续跑）：run max_ticks=1 → checkpoints → resume
      （存档缺省）→ done；cancel 错误契约（已结束 / 非本服务器启动）
  B   template_review 真实 LLM 腿：不合规草稿（picture 版式缺图片占位符）
      → Dump → Verify → Opinion（DeepSeek 真实调用）→ Reject 零写入；
      库仓库 git status 前后一致性断言（__pycache__ 噪声过滤）

隔离约定：base_dir / SPECMODULE_HOME / 产物输出全部落在临时目录；渲染信封
由库写入系统 tempdir（PID 键控），不触碰任何仓库工作区。
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
import sys
import tempfile
import traceback
import zipfile
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from pptx import Presentation

REPO_ROOT = Path(__file__).resolve().parents[1]            # SpecModule_mcp
LIB_ROOT = REPO_ROOT.parent / "SpecModule"                 # 库仓库根（真实 LLM 配置 + example 包）
MODULES_DIR = LIB_ROOT / "example" / "modules"

TEN_TOOLS = {"run", "status", "peek", "review", "list_modules",
             "checkpoints", "checkpoint", "resume", "snapshot", "cancel"}


def _git_noise_filtered(lib_root: Path) -> list[str]:
    """库仓库 git status（过滤 __pycache__/*.pyc 噪声行）。"""
    out = subprocess.run(
        ["git", "-C", str(lib_root), "status", "--porcelain"],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
    ).stdout.splitlines()
    return [ln for ln in out if "__pycache__" not in ln and not ln.endswith(".pyc")]


def _build_draft_with_issues(path: Path) -> None:
    """构造必被拒绝的草稿：默认模板版式 0（无图片占位符）申报 kind=picture。"""
    prs = Presentation()
    prs.slides.add_slide(prs.slide_layouts[0])
    prs.save(path)


async def _call(session: ClientSession, name: str, args: dict) -> dict:
    """调用工具并解析 JSON（协议级错误立即抛，业务 error 由调用方断言）。"""
    result = await session.call_tool(name, args)
    assert result.isError is False, f"{name} 协议级错误: {result.content[0].text}"
    return json.loads(result.content[0].text)


async def _wait_phase(session: ClientSession, run_id: str,
                      timeout_s: float = 180.0) -> dict:
    """轮询 status 至 done/aborted；aborted 属验收失败，由调用方断言 phase。"""
    loop = asyncio.get_event_loop()
    deadline = loop.time() + timeout_s
    st: dict = {}
    while loop.time() < deadline:
        st = await _call(session, "status", {"run_id": run_id})
        if st.get("phase") in ("done", "aborted"):
            return st
        await asyncio.sleep(0.5)
    raise AssertionError(f"等待 {run_id} 完成超时（最后状态: {st}）")


def _show(label: str, payload: dict, keys: tuple[str, ...] = ()) -> None:
    brief = {k: payload[k] for k in keys if k in payload}
    print(f"    {label}: {json.dumps(brief, ensure_ascii=False)[:400]}")


async def main() -> int:
    for pre, ok in (("库根 .env（LLM 密钥）", (LIB_ROOT / ".env").exists()),
                    ("库根 config.json（provider 注册）", (LIB_ROOT / "config.json").exists()),
                    ("模块目录 example/modules", MODULES_DIR.is_dir())):
        if not ok:
            print(f"M2 验收前置缺失: {pre}")
            return 2

    work = Path(tempfile.mkdtemp(prefix="m2_mcp_acceptance_"))
    base_dir = work / "runs"
    out_pptx = work / "deck" / "m2_deck.pptx"
    out_pptx.parent.mkdir(parents=True)
    draft = work / "draft_bad_picture.pptx"
    _build_draft_with_issues(draft)
    lib_git_before = _git_noise_filtered(LIB_ROOT)

    spec_render = {
        "title": "M2 MCP 验收",
        "output": str(out_pptx),
        "sections": [{"id": "s", "title": "验收",
                      "defaults": {"layout": "content"}}],
        "pages": [
            {"index": 1, "section": "s", "title": "MCP 通道验收", "layout": "title"},
            {"index": 2, "section": "s", "title": "十工具链",
             "content": {"points": ["run 发起", "status 轮询", "review 审阅",
                                    "checkpoints 回退", "resume 续跑"]}},
            {"index": 3, "title": "谢谢", "layout": "thanks"},
        ],
    }

    env = dict(os.environ)
    env["SPECMODULE_HOME"] = str(work / "home")           # store 隔离
    env["SPECMODULE_PATH"] = str(MODULES_DIR)             # list_modules 搜索链
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "specmodule_mcp.server",
              "--base-dir", str(base_dir),
              "--modules-dir", str(MODULES_DIR)],
        env=env,
        cwd=str(LIB_ROOT),   # 项目根回退链：.env + config.json + example 包导入
    )

    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            listed = await session.list_tools()
            names = {t.name for t in listed.tools}
            assert names == TEN_TOOLS, f"工具集不符: {names ^ TEN_TOOLS}"
            print(f"[0] 工具注册: {len(names)}/10 ✓")

            # ── 腿 A：ppt_render 全链路 ─────────────────────────────
            lm = await _call(session, "list_modules", {})
            ppt_rows = [m for m in lm["modules"] if m["name"] == "ppt_writer"]
            assert any(r["kind"] == "entry" for r in ppt_rows), ppt_rows
            _show("list_modules", ppt_rows[0], ("name", "kind", "path"))

            res = await _call(session, "run", {
                "module": "ppt_writer", "template": "ppt_render",
                "spec": spec_render, "run_id": "m2_render",
            })   # mock 缺省 False：真实 DeepSeek 客户端引导（渲染路径零调用）
            assert res["accepted"] is True, res
            st = await _wait_phase(session, "m2_render")
            assert st["phase"] == "done", st
            assert not st.get("error"), st
            print(f"[A] run m2_render done: tick={st['tick']} "
                  f"nodes={list(st.get('node_states') or {})}")

            pk = await _call(session, "peek",
                             {"run_id": "m2_render", "path": "outputs.Report.status"})
            assert pk["value"] == "ok", pk   # 工具层成功形状 {run_id,tick,path,value}
            _show("peek Report", pk, ("tick", "value"))

            rv = await _call(session, "review", {"run_id": "m2_render"})
            pairs = [(e["node"], e["status"]) for e in rv["entries"]]
            assert pairs == [("Render", "ok"), ("Report", "ok")], pairs
            print(f"[A] review: {pairs}")

            cps = await _call(session, "checkpoints", {"run_id": "m2_render"})
            targets = [c["target"] for c in cps["checkpoints"]]
            assert targets, cps
            print(f"[A] checkpoints: {targets}")

            ck = await _call(session, "checkpoint",
                             {"run_id": "m2_render", "label": "m2mark"})
            assert (ck["label"] == "manual:m2mark" and ck["tick"] == st["tick"]
                    and ck["overwritten"] is False), ck
            print(f"[A] checkpoint: manual:m2mark @tick{st['tick']}")

            snap = await _call(session, "snapshot", {"run_id": "m2_render"})
            # 终态快照：fired 是当前 tick 调度窗（done 时为空），节点完成看 outputs
            assert snap["tick"] == st["tick"] and {"Render", "Report"} <= set(snap["outputs"]), snap
            _show("snapshot", snap, ("tick",))

            assert out_pptx.exists() and out_pptx.stat().st_size > 4096, out_pptx
            slide_xmls = [n for n in zipfile.ZipFile(out_pptx).namelist()
                          if re.fullmatch(r"ppt/slides/slide\d+\.xml", n)]
            assert len(slide_xmls) == 3, slide_xmls
            print(f"[A] 产物校验: {out_pptx.name} "
                  f"({out_pptx.stat().st_size} B, {len(slide_xmls)} slides) ✓")

            # ── 腿 A2：控制链（截断 → 存档续跑）+ cancel 契约 ─────────
            res = await _call(session, "run", {
                "module": "ppt_writer", "template": "ppt_render",
                "spec": spec_render, "run_id": "m2_ctl", "max_ticks": 1,
            })
            assert res["accepted"] is True, res
            for _ in range(100):
                cps = await _call(session, "checkpoints", {"run_id": "m2_ctl"})
                if cps.get("checkpoints"):
                    break
                await asyncio.sleep(0.05)
            else:
                raise AssertionError(f"tick 快照未落盘: {cps}")
            snap1 = await _call(session, "snapshot", {"run_id": "m2_ctl"})
            assert "Render" in snap1["outputs"], snap1   # 截断后 phase 停 running，快照照常可读
            print(f"[A2] 截断 @tick{snap1['tick']}: "
                  f"outputs={list(snap1['outputs'])} fired={snap1['fired']}")

            for _ in range(3):   # 收尾竞态窗口（phase done 但线程未注销）重试
                res = await _call(session, "resume",
                                  {"run_id": "m2_ctl", "module": "ppt_writer"})
                if res.get("error") != "already running: m2_ctl":
                    break
                await asyncio.sleep(0.2)
            assert res.get("accepted") is True, res
            st = await _wait_phase(session, "m2_ctl")
            assert st["phase"] == "done", st
            rv = await _call(session, "review", {"run_id": "m2_ctl"})
            pairs = [(e["node"], e["status"]) for e in rv["entries"]]
            assert pairs == [("Render", "ok"), ("Report", "ok")], pairs
            print(f"[A2] resume（存档缺省）done: {pairs}")

            res = await _call(session, "cancel", {"run_id": "m2_render"})
            assert "已结束" in res["error"], res
            res = await _call(session, "cancel", {"run_id": "mod_nope"})
            assert "仅支持本服务器" in res["error"], res
            print("[A2] cancel 契约: 已结束 / 非本服务器启动 ✓")

            # ── 腿 B：template_review 真实 LLM（DeepSeek）腿 ──────────
            res = await _call(session, "run", {
                "module": "ppt_writer", "template": "template_review",
                "spec": {"draft_pptx": str(draft), "template_name": "m2_bad_picture",
                         "layout": 0, "kind": "picture"},
                "run_id": "m2_review",
            })
            assert res["accepted"] is True, res
            st = await _wait_phase(session, "m2_review", timeout_s=240.0)
            assert st["phase"] == "done", st
            assert not st.get("error"), st

            rv = await _call(session, "review", {"run_id": "m2_review"})
            pairs = [(e["node"], e["status"]) for e in rv["entries"]]
            assert pairs == [("Dump", "ok"), ("Verify", "ok"),
                             ("Opinion", "ok"), ("Reject", "ok")], pairs
            opinion = next(e for e in rv["entries"] if e["node"] == "Opinion")
            assert isinstance(opinion["output"], str) and len(opinion["output"]) > 10, \
                opinion
            print(f"[B] review: {pairs}")
            print(f"[B] Opinion（真实 DeepSeek，前 120 字）: "
                  f"{opinion['output'][:120]!r}")

            pk = await _call(session, "peek",
                             {"run_id": "m2_review", "path": "outputs.Reject.action"})
            assert pk["value"] == "rejected", pk
            pk = await _call(session, "peek",
                             {"run_id": "m2_review", "path": "outputs.Reject.issues"})
            assert pk["value"], pk
            print(f"[B] Reject: action=rejected issues={len(pk['value'])} 条 ✓")

    lib_git_after = _git_noise_filtered(LIB_ROOT)
    assert lib_git_after == lib_git_before, (
        f"库仓库工作区被意外修改:\n- {lib_git_before}\n+ {lib_git_after}")
    print("[B] 库仓库零写入（git status 前后一致）✓")

    print(f"\nM2 MCP 验收 PASS（工作目录: {work}）")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(asyncio.run(main()))
    except Exception:
        traceback.print_exc()
        print("\nM2 MCP 验收 FAIL")
        sys.exit(1)
