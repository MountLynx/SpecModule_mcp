# Task 4: 本仓库 — 脚手架 + `config.py`

> 来源：docs/superpowers/plans/2026-08-26-specmodule-mcp-mvp.md（Task 4）。
> 这是你的需求单——所有精确值（签名、测试用例、代码）以此为准，逐字使用。
> 注：计划 Files 列表含 tests/conftest.py，但该文件由 Task 6 创建，本任务不创建。

**Files:**
- Create: `pyproject.toml`
- Create: `specmodule_mcp/__init__.py`
- Create: `specmodule_mcp/config.py`
- Create: `tests/test_config.py`

**Interfaces:**
- Consumes: 库安装包 `specmodule`（editable：`pip install -e ../SpecModule`）
- Produces: `ServerConfig(base_dir: Path, modules_dir: Path | None, stale_after_seconds: float)` + `ServerConfig.from_args(argv=None)`（解析 `--base-dir` / `--modules-dir` / `--stale-after-seconds`，base_dir 兜底 `$SPECMODULE_BASE_DIR` 或 cwd）+ `apply_env()`（modules_dir 注入 `SPECMODULE_PATH` 头部）。后续任务统一消费。

## Step 1: 创建项目文件

创建 `pyproject.toml`：

```toml
[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[project]
name = "specmodule-mcp"
version = "0.1.0"
description = "SpecModule MCP 服务器（agent 消费通道，薄层零逻辑）"
requires-python = ">=3.10"
dependencies = ["mcp>=1.0", "specmodule>=0.1.1"]

[project.optional-dependencies]
dev = ["pytest", "pytest-asyncio"]

[project.scripts]
specmodule-mcp = "specmodule_mcp.server:main"

[tool.setuptools.packages.find]
include = ["specmodule_mcp*"]
```

创建 `specmodule_mcp/__init__.py`：

```python
"""SpecModule MCP 服务器——agent 消费通道（薄层零逻辑）。"""

__version__ = "0.1.0"
```

创建 `tests/test_config.py`：

```python
"""ServerConfig：CLI args + 环境变量解析。"""

import os

from specmodule_mcp.config import ServerConfig


def test_defaults_to_cwd(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("SPECMODULE_BASE_DIR", raising=False)
    cfg = ServerConfig.from_args([])
    assert cfg.base_dir == tmp_path
    assert cfg.stale_after_seconds == 600.0
    assert cfg.modules_dir is None


def test_base_dir_env_fallback(tmp_path, monkeypatch):
    monkeypatch.setenv("SPECMODULE_BASE_DIR", str(tmp_path))
    cfg = ServerConfig.from_args([])
    assert cfg.base_dir == tmp_path


def test_base_dir_arg_beats_env(tmp_path, monkeypatch):
    monkeypatch.setenv("SPECMODULE_BASE_DIR", str(tmp_path / "env"))
    cfg = ServerConfig.from_args(["--base-dir", str(tmp_path / "arg")])
    assert cfg.base_dir == tmp_path / "arg"


def test_modules_dir_injects_specmodule_path(tmp_path, monkeypatch):
    monkeypatch.delenv("SPECMODULE_PATH", raising=False)
    mods = tmp_path / "mods"
    cfg = ServerConfig.from_args(["--modules-dir", str(mods)])
    assert cfg.modules_dir == mods
    assert os.environ["SPECMODULE_PATH"] == str(mods)


def test_modules_dir_prepends_existing(tmp_path, monkeypatch):
    monkeypatch.setenv("SPECMODULE_PATH", "/existing")
    mods = tmp_path / "mods"
    ServerConfig.from_args(["--modules-dir", str(mods)])
    parts = os.environ["SPECMODULE_PATH"].split(os.pathsep)
    assert parts[0] == str(mods) and parts[1] == "/existing"


def test_stale_after_seconds_arg():
    cfg = ServerConfig.from_args(["--stale-after-seconds", "30"])
    assert cfg.stale_after_seconds == 30.0
```

## Step 1b: 安装依赖

```bash
pip install -e ../SpecModule
pip install -e .[dev]
```

Expected: 两个 editable 安装成功（`specmodule-mcp` console script 注册）。

## Step 2: 运行测试确认失败

Run（本仓库根 `C:/Users/xingy/Desktop/开发/SpecModule_mcp`）：`python -m pytest tests/test_config.py -q`
Expected: FAIL — `ModuleNotFoundError: No module named 'specmodule_mcp'`（config.py 不存在）。

## Step 3: 实现 config.py

创建 `specmodule_mcp/config.py`：

```python
"""服务器配置：CLI args + 环境变量 → ServerConfig（无配置文件）。"""

from __future__ import annotations

import argparse
import os
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class ServerConfig:
    base_dir: Path = field(default_factory=Path.cwd)      # 运行根目录
    modules_dir: Path | None = None                        # module 搜索目录
    stale_after_seconds: float = 600.0                     # status.stale 阈值

    def apply_env(self) -> None:
        """modules_dir 注入 SPECMODULE_PATH 头部（库 store 搜索链）。"""
        if self.modules_dir is None:
            return
        existing = os.environ.get("SPECMODULE_PATH", "")
        os.environ["SPECMODULE_PATH"] = (
            str(self.modules_dir) + (os.pathsep + existing if existing else "")
        )

    @classmethod
    def from_args(cls, argv: list[str] | None = None) -> "ServerConfig":
        parser = argparse.ArgumentParser(prog="specmodule-mcp")
        parser.add_argument("--base-dir", default=None,
                            help="运行根目录（默认 $SPECMODULE_BASE_DIR 或 cwd）")
        parser.add_argument("--modules-dir", default=None,
                            help="module 搜索目录（追加到库搜索链头部）")
        parser.add_argument("--stale-after-seconds", type=float, default=600.0,
                            help="status.stale 判定阈值（秒，默认 600）")
        args = parser.parse_args(argv)
        base_dir = Path(
            args.base_dir
            or os.environ.get("SPECMODULE_BASE_DIR")
            or Path.cwd()
        )
        cfg = cls(
            base_dir=base_dir,
            modules_dir=Path(args.modules_dir) if args.modules_dir else None,
            stale_after_seconds=args.stale_after_seconds,
        )
        cfg.apply_env()
        return cfg
```

## Step 4: 运行测试确认通过

Run：`python -m pytest tests/test_config.py -q`
Expected: PASS（6 passed）。

## Step 5: 提交

```bash
git add pyproject.toml specmodule_mcp/__init__.py specmodule_mcp/config.py tests/test_config.py
git commit -m "feat: 脚手架 + ServerConfig（--base-dir/--modules-dir/--stale-after-seconds）"
```
