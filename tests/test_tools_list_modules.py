"""list_modules_tool：模块发现列表（查询展示，完整搜索链）。"""

import json

import pytest

from specmodule_mcp import tools


@pytest.fixture
def mods_dir(tmp_path, monkeypatch):
    """隔离搜索链：SPECMODULE_PATH 唯一来源 + 空 store + cwd 无 modules/。

    search_paths() = cwd/modules + $SPECMODULE_PATH + $SPECMODULE_HOME/modules，
    三处全部指向 tmp（cwd 换到 tmp 根、home 指向空目录）——真实 ~/.specmodule
    与仓库 cwd 不参与。
    """
    mods = tmp_path / "mods"
    mods.mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("SPECMODULE_PATH", str(mods))
    monkeypatch.setenv("SPECMODULE_HOME", str(tmp_path / "home"))
    return mods


def _write_entry(d, name, description):
    """entry 单文件 fixture：模块级 entry 变量（文件名 = entry.name）。"""
    (d / f"{name}.py").write_text(
        "from module_harness import ModuleEntry\n"
        f"entry = ModuleEntry(name='{name}', description='{description}',"
        " templates={})\n",
        encoding="utf-8",
    )


def test_empty_chain(mods_dir):
    assert tools.list_modules_tool() == {"modules": []}


def test_entry_and_packed_rows(mods_dir):
    _write_entry(mods_dir, "goodmod", "entry test module")
    pack = mods_dir / "demo_pack"
    pack.mkdir()
    (pack / "module.json").write_text(
        json.dumps({"name": "demo_pack", "description": "packed demo",
                    "version": "0.1.0"}),
        encoding="utf-8",
    )
    res = tools.list_modules_tool()
    names = [m["name"] for m in res["modules"]]
    assert names == sorted(names) == ["demo_pack", "goodmod"]
    by_name = {m["name"]: m for m in res["modules"]}
    assert by_name["goodmod"]["kind"] == "entry"
    assert by_name["goodmod"]["version"] == ""
    assert by_name["goodmod"]["description"] == "entry test module"
    assert by_name["goodmod"]["path"].replace("\\", "/").endswith("goodmod.py")
    assert by_name["demo_pack"]["kind"] == "packed"
    assert by_name["demo_pack"]["version"] == "0.1.0"


def test_same_name_multi_source(mods_dir):
    """同名 entry + packed：全量展示（不静默改名），entry 行在前。"""
    _write_entry(mods_dir, "dup", "dup entry")
    pack = mods_dir / "dup_pack"
    pack.mkdir()
    (pack / "module.json").write_text(
        json.dumps({"name": "dup", "description": "dup packed"}),
        encoding="utf-8",
    )
    res = tools.list_modules_tool()
    rows = [m for m in res["modules"] if m["name"] == "dup"]
    assert [r["kind"] for r in rows] == ["entry", "packed"]
    assert {r["description"] for r in rows} == {"dup entry", "dup packed"}
