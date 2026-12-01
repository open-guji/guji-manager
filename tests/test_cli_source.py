"""`guji source` 命令层（拆分 P2 第二批从 open-guji-cv 搬来）。"""

from __future__ import annotations

import argparse


def test_source_actions_survive_commands_table():
    """`guji source pull` 等动作还在（cv 拆分 P1a 曾让插件表 COMMANDS 盖掉同名的动作表，choices 只剩 source）。"""
    from guji_manager import cli_source
    sub = argparse.ArgumentParser().add_subparsers(dest="command")
    cli_source.add_parser(sub)
    acts = next(a for a in sub.choices["source"]._actions if a.dest == "action").choices
    assert {"pull", "show", "list", "check"} <= set(acts)


def test_locate_prefers_config_width(monkeypatch):
    """指针只增不改：全唐文册号迁 3 位后指针仍指 `01`，按册配置取 `001`；书或册序对不上以指针为准。"""
    import types
    from guji_manager import cli_source, _cv
    from open_guji_cv.core.volume_id import VolumeId
    S = types.SimpleNamespace(resolve=lambda src, ws, book: ("995ejelvk0", "01"))
    monkeypatch.setattr(cli_source, "_ws_id", lambda: "995ejelvk0")
    cfg = {"001": VolumeId("001", "995ejelvk0", 1, 3, 3), "vol04": VolumeId("vol04", "96mid1ogzk", 4, 2, 3),
           "x": VolumeId("x", "995ejelvk0", 2, 3, 3)}
    monkeypatch.setattr(_cv, "volume_of", lambda b: cfg[b], raising=False)
    assert cli_source._locate(None, S, "001") == ("995ejelvk0", "001")
    assert cli_source._locate(None, S, "vol04") == ("995ejelvk0", "01")     # 书不同：照指针
    assert cli_source._locate(None, S, "x") == ("995ejelvk0", "01")         # 册序不同：照指针


def test_digit_variants():
    from guji_manager.cli_source import digit_variants
    assert digit_variants("2") == ["02", "002", "vol02", "vol2"]
    assert digit_variants("02")[:2] == ["2", "002"] and "vol02" in digit_variants("02")
    assert "01" in digit_variants("vol01") and digit_variants("bxgb") == []


def test_resolve_falls_back_to_other_width(monkeypatch, capsys):
    """脉经册名改成 `2`，R2 只有 `02` 的指针（12-01 CV2）：按册序数值换位数找，取到 `02`。"""
    import types
    from guji_manager import cli_source
    have = {"02": ("99k3i35yww", "02")}

    def resolve(src, ws, book):
        if book not in have:
            raise FileNotFoundError(book)
        return have[book]
    S = types.SimpleNamespace(resolve=resolve)
    monkeypatch.setattr(cli_source, "_aliases", lambda b: [])
    assert cli_source._resolve_alias(None, S, "99k3i35yww", "2") == ("99k3i35yww", "02")
    import pytest
    with pytest.raises(FileNotFoundError):
        cli_source._resolve_alias(None, S, "99k3i35yww", "7")


def test_locate_keeps_pointer_width_when_label_has_no_table(monkeypatch):
    """配置册名 `2`（1 位）在 R2 没有页表：以指针的 `02` 为准；全唐文 `001` 有页表仍按配置位数。"""
    import types
    from guji_manager import cli_source, _cv
    from guji_manager.datastore import sources as real
    from open_guji_cv.core.volume_id import VolumeId

    class Src:
        def _call(self, method, path, query=None, **kw):
            return {"packs": [{"key": query["prefix"] + "r001.json"}] if query["prefix"].endswith("/001/") else []}
    S = types.SimpleNamespace(resolve=lambda src, ws, book: ("99k3i35yww", "02") if book == "02" else
                              (_ for _ in ()).throw(FileNotFoundError(book)), table_prefix=real.table_prefix)
    monkeypatch.setattr(cli_source, "_ws_id", lambda: "99k3i35yww")
    monkeypatch.setattr(cli_source, "_aliases", lambda b: [])
    monkeypatch.setattr(_cv, "volume_of", lambda b: VolumeId("2", "99k3i35yww", 2, 1, 1), raising=False)
    assert cli_source._locate(Src(), S, "2") == ("99k3i35yww", "02")
