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
