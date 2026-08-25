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
