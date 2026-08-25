"""共享 fixtures：cfg（tmp 运行根 + tutorial modules 搜索路径）。"""

from __future__ import annotations

from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
LIB_MODULES = (
    REPO_ROOT.parent / "SpecModule" / "examples" / "tutorial" / "modules"
)


@pytest.fixture
def cfg(tmp_path, monkeypatch):
    from specmodule_mcp.config import ServerConfig

    monkeypatch.delenv("SPECMODULE_PATH", raising=False)
    monkeypatch.setenv("SPECMODULE_HOME", str(tmp_path / "home"))
    c = ServerConfig(base_dir=tmp_path, modules_dir=LIB_MODULES)
    c.apply_env()
    return c


@pytest.fixture
def modules_path():
    """tutorial summarizer 模块所在目录（真实库 fixture，只读）。"""
    assert LIB_MODULES.is_dir(), f"缺少 tutorial 模块: {LIB_MODULES}"
    return LIB_MODULES
